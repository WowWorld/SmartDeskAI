"""真实 AI 模式：模型选择工具，后端执行。鉴权、写入与政策依据都不交给模型决定。"""

from __future__ import annotations

import json
import re
from typing import Any

from ..db import many
from ..errors import AppError
from ..security import redact
from . import dify, knowledge, llm, orders, products
from .offline import Reply, exchange_reply, handoff_offer, logistics_reply, no_basis_reply
from .tools import ToolBox

MAX_ROUNDS = 4

_STR = {"type": "string"}
SPECS: dict[str, dict[str, Any]] = {
    "search_products": {
        "description": "查询在售且有货的耳机，按价格从低到高返回。",
        "properties": {
            "budget_max": {"type": "number", "description": "预算上限，单位元"},
            "budget_min": {"type": "number", "description": "预算下限，单位元"},
            "scene": {"type": "string", "enum": list(products.SCENE_WORDS)},
            "feature": {"type": "string", "enum": list(products.FEATURE_WORDS)},
        },
    },
    "list_orders": {"description": "列出当前顾客本人的全部订单。顾客问物流但没说订单号时使用。", "properties": {}},
    "get_logistics": {"description": "查询当前顾客本人某笔订单的物流。", "properties": {"order_id": _STR}, "required": ["order_id"]},
    "search_policy": {"description": "检索店铺已发布的售后、保修、配送政策。", "properties": {"query": _STR}, "required": ["query"]},
    "start_exchange": {
        "description": "核对换货资格并生成确认卡。不会提交，需要顾客自己确认。没有故障描述时先询问顾客。",
        "properties": {"order_id": _STR, "reason": {"type": "string", "description": "顾客描述的故障"}},
        "required": ["order_id", "reason"],
    },
    "list_tickets": {"description": "查询当前顾客本人的售后工单进度。", "properties": {}},
}
# 始终可用，不受管理员开关影响：保证人工入口
HANDOFF_SPEC = {"description": "顾客要求人工、投诉，或问题超出能力范围时，转接人工客服。", "properties": {"reason": _STR}, "required": ["reason"]}


def _schema(name: str, spec: dict[str, Any]) -> dict[str, Any]:
    params = {"type": "object", "properties": spec["properties"], "required": spec.get("required", [])}
    return {"type": "function", "function": {"name": name, "description": spec["description"], "parameters": params}}


def _history(box: ToolBox) -> list[dict[str, str]]:
    rows = many(
        box.conn,
        "SELECT sender, content FROM messages WHERE conversation_id = ? AND sender <> 'system' ORDER BY id DESC LIMIT 12",
        (box.conversation_id,),
    )
    role = {"customer": "user", "bot": "assistant", "agent": "assistant"}
    # 联系方式不发给第三方模型
    return [{"role": role[r["sender"]], "content": redact(r["content"])} for r in reversed(rows)]


class _Turn:
    def __init__(self, box: ToolBox, cfg: dict[str, Any]) -> None:
        self.box, self.cfg = box, cfg
        self.intent = ""
        self.handoff: tuple[str, str] | None = None
        self.no_basis_query: str | None = None
        self.has_basis = False
        self.direct_answer: str | None = None

    def run(self, name: str, args: dict[str, Any]) -> Any:
        if name == "request_human":
            self.handoff = (str(args.get("reason") or "顾客要求人工服务")[:80], "")
            return {"status": "已转接人工"}
        if name not in self.cfg["tools"] or name not in SPECS:
            return {"error": "该工具未启用"}
        try:
            return getattr(self, f"_{name}")(args)
        except AppError as exc:
            return {"error": exc.message}

    def _search_products(self, args: dict[str, Any]) -> Any:
        self.intent = self.intent or "recommend"
        cond: dict[str, Any] = {k: args[k] for k in ("scene", "feature") if args.get(k)}
        for key, target in (("budget_max", "max"), ("budget_min", "min")):
            if isinstance(args.get(key), (int, float)) and args[key] > 0:
                cond[target] = int(round(args[key] * 100))
        self.box.context["rec"] = cond
        found = self.box.search_products(cond)
        if found:
            self.box.add_card({"type": "products", "items": [products.card(p) for p in found]})
        return [{"name": p["name"], "price_yuan": p["price_cents"] / 100, "features": p["features"], "summary": p["summary"]} for p in found]

    def _list_orders(self, _: dict[str, Any]) -> Any:
        self.intent = self.intent or "logistics"
        mine = self.box.list_orders()
        if len(mine) > 1:
            self.box.add_card({"type": "order_picker", "purpose": "logistics", "orders": mine})
        return [{"order_id": o["id"], "product": o["product_name"], "status": o["status_label"]} for o in mine]

    def _get_logistics(self, args: dict[str, Any]) -> Any:
        self.intent = "logistics"
        reply = logistics_reply(self.box, str(args.get("order_id", "")))
        for card in reply.cards:
            self.box.add_card(card)
        return {"result": reply.text}

    def _search_policy(self, args: dict[str, Any]) -> Any:
        self.intent = "policy"
        query = str(args.get("query", ""))[:200]
        if self.cfg["policy_provider"] == "dify":
            return self._ask_dify(query)
        hits = self.box.search_policy(query)
        if not hits:
            self.no_basis_query = query
            return {"found": False}
        self.has_basis = True
        self.box.add_card({"type": "citations", "items": [knowledge.citation(h) for h in hits[:2]]})
        return [{"source": knowledge.cite_text(h), "content": h["content"]} for h in hits]

    def _ask_dify(self, query: str) -> Any:
        summary = "；".join(f"{o['id']} {o['status_label']}" for o in orders.list_for(self.box.conn, self.box.user["id"]))
        with self.box.trace("dify_answer") as span:
            result = dify.ask(redact(query), self.box.user["id"], summary)
            by_file = {c["file_name"]: c for c in knowledge.published_chunks(self.box.conn)}
            cited = []
            for source in result["sources"]:
                doc = by_file.get(source["document"])
                if doc:
                    cited.append({"doc_id": doc["doc_id"], "name": doc["name"], "version": doc["version"], "seq": self._locate(doc["doc_id"], source["content"]), "heading": "", "content": source["content"][:400]})
            span.usage = result["usage"]
            if not cited or result["answer"].startswith(dify.NO_BASIS):
                span.detail = "Dify 未给出引用自已发布文档的答案"
                self.no_basis_query = query
                return {"found": False}
            span.detail = f"引用 {len(cited)} 处：" + "；".join(f"《{c['name']}》" for c in cited[:3])
        self.has_basis = True
        self.direct_answer = result["answer"]
        self.box.fact(f"政策依据（Dify）：《{cited[0]['name']}》{cited[0]['version']}")
        self.box.add_card({"type": "citations", "items": cited[:3]})
        return {"answer": result["answer"]}

    def _locate(self, doc_id: int, content: str) -> int:
        """把 Dify 的分段对应回本地段落号；对不上时返回 0，页面只显示文档与版本。"""
        squash = lambda s: re.sub(r"\s+", "", s)  # noqa: E731
        target = squash(content)
        for row in many(self.box.conn, "SELECT seq, content FROM kb_chunks WHERE doc_id = ? ORDER BY seq", (doc_id,)):
            if squash(row["content"]) in target or target in squash(row["content"]):
                return row["seq"]
        return 0

    def _start_exchange(self, args: dict[str, Any]) -> Any:
        reply = exchange_reply(self.box, str(args.get("order_id", "")), str(args.get("reason", "")))
        self.intent = "exchange"
        for card in reply.cards:
            self.box.add_card(card)
        return {"result": reply.text}

    def _list_tickets(self, _: dict[str, Any]) -> Any:
        self.intent = "ticket"
        rows = self.box.list_tickets()
        for t in rows[:3]:
            self.box.add_card({"type": "ticket", "ticket_no": t["ticket_no"]})
        return [{"ticket_no": t["ticket_no"], "order_id": t["order_id"], "status": t["status_label"]} for t in rows]


def answer(box: ToolBox, cfg: dict[str, Any]) -> Reply:
    """外部依赖失败时抛 llm.ExternalError，由上层提示并保留人工入口，不会悄悄换成离线答案。"""
    turn = _Turn(box, cfg)
    schemas = [_schema(n, SPECS[n]) for n in cfg["tools"] if n in SPECS] + [_schema("request_human", HANDOFF_SPEC)]
    messages: list[dict[str, Any]] = [{"role": "system", "content": cfg["system_prompt"]}, *_history(box)]
    text = ""
    for _ in range(MAX_ROUNDS):
        with box.trace("llm_chat") as span:
            result = llm.chat(cfg["base_url"], cfg["model"], messages, schemas)
            span.usage = result["usage"]
            calls = result["message"].get("tool_calls") or []
            span.detail = "模型选择工具：" + "、".join(c["function"]["name"] for c in calls) if calls else "模型直接回复"
        if not calls:
            text = (result["message"].get("content") or "").strip()
            break
        messages.append({"role": "assistant", "content": result["message"].get("content") or "", "tool_calls": calls})
        for call in calls:
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            output = turn.run(call["function"]["name"], args if isinstance(args, dict) else {})
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": json.dumps(output, ensure_ascii=False)})
        if turn.handoff:
            return Reply("好的，为您转接人工客服。", box.cards, "handoff", handoff=turn.handoff)
        if turn.direct_answer and len(calls) == 1:
            text = turn.direct_answer  # Dify 已生成带出处的答案，不再让模型转述
            break
    # 政策问题没查到依据时，不采用模型自己的说法
    if turn.no_basis_query is not None and not turn.has_basis:
        return no_basis_reply(turn.no_basis_query)
    if not text:
        return Reply("这个问题我没能处理好，可以换个说法，或转人工客服。", [*box.cards, handoff_offer("模型未能给出答复")], turn.intent or "unknown")
    return Reply(text, box.cards, turn.intent or "chat")
