"""离线演示引擎：规则识别意图，数据全部来自本地库，不访问网络。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..errors import AppError
from ..timeutil import cn_date, cn_time
from . import knowledge, orders, products
from .tools import ToolBox

HANDOFF = re.compile(r"人工|真人|客服介入")
NOT_HANDOFF = re.compile(r"(?:不用|不要|不需要|不必|别)(?:转|找)?(?:人工|真人)")
COMPLAINT = re.compile(r"投诉|差评|差劲|骗人|欺骗|举报|12315|太气人|忍无可忍")
ORDER_ID = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]\d{3,6})(?![A-Za-z0-9])")
CANCEL = re.compile(r"^(?:取消|算了|不换了|不用了|先不换)")
QUESTION = re.compile(r"吗|么|能不能|可不可以|是否|怎么|如何|多久|几天|多少|条件|政策|规定|标准|[?？]")
APPLY = re.compile(r"(?:申请|帮我|我要|想|需要|给我|办理|麻烦)[^，。？?]{0,8}(?:换货|退换|换一|换新|换个|售后)|^换货$|^申请售后$")
TICKET = re.compile(r"工单|(?:换货|售后|申请)[^，。]{0,6}(?:进度|处理到|怎么样了|结果|好了没)")
LOGISTICS = re.compile(r"到哪|到哪儿|物流|查[^，。]{0,4}(?:订单|快递|单)|订单(?:状态|进度|到)|快递(?:到|在|单|呢)|我的[^，。？?]{0,8}(?:发货|快递|什么时候到|多久到|还没到)|什么时候能?到|怎么还没到|^(?:我的)?订单$")
POLICY = re.compile(r"退|换|保修|质保|维修|能修|运费|邮费|包邮|发票|签收|坏|故障|没声音|没有声音|无声|不响|杂音|配对|蓝牙|怎么连|充电|充不|发货|几天|多久|破损|少发|漏发|摔|进水|赠品|政策|规定")
RECOMMEND = re.compile(r"推荐|预算|哪款|哪个|哪种|便宜|贵|选购|想买|买个|买一|有没有|还有别的|别的款|其他款|有什么耳机|耳机推荐|价格|多少钱")
CHEAP = re.compile(r"便宜|最低价|价格低|划算")
THANKS = re.compile(r"谢谢|多谢|感谢|解决了|没问题了|好的|知道了|明白了")
GREETING = re.compile(r"^(?:你好|您好|在吗|hi|hello|哈喽|嗨)", re.I)
FAULT_WORD = re.compile(r"声音|响|坏|杂音|断连|连不上|充不|开不|失灵|故障|电流|卡顿|听不|按键|破损|掉漆|异响|问题")


@dataclass
class Reply:
    text: str
    cards: list[dict[str, Any]] = field(default_factory=list)
    intent: str = ""
    handoff: tuple[str, str] | None = None  # (原因, 需要人工判断的事)


def handoff_offer(reason: str, needs: str = "") -> dict[str, Any]:
    return {"type": "handoff_offer", "reason": reason, "needs": needs}


def quick(*items: str) -> dict[str, Any]:
    return {"type": "quick_replies", "items": list(items)}


# ---------- 换货 ----------


def exchange_reply(box: ToolBox, order_id: str, reason: str) -> Reply:
    """顾客点按钮与打字申请都走这里，两种模式一致。"""
    order_id = order_id.upper()
    box.context.pop("pending", None)
    if len(reason.strip()) < 2:
        check = box.check_exchange(order_id)
        if check["ok"]:
            box.context["pending"] = {"type": "exchange_reason", "order_id": check["order"]["id"]}
            return Reply(
                f"订单 {check['order']['id']} 符合换货条件。请描述一下故障，我来生成确认信息。",
                [{"type": "exchange_form", "order_id": check["order"]["id"], "product_name": check["order"]["product_name"]}],
                "exchange",
            )
        return _exchange_failure(check)
    result = box.start_exchange(order_id, reason)
    if result["ok"]:
        return Reply("请核对下面的信息。确认后才会提交，取消则不会创建工单。", [result["card"]], "exchange")
    return _exchange_failure(result)


def _exchange_failure(result: dict[str, Any]) -> Reply:
    cards: list[dict[str, Any]] = []
    if policy := result.get("policy"):
        cards.append({"type": "citations", "items": [knowledge.citation(policy)]})
    if result.get("ticket_no"):
        cards.append({"type": "ticket", "ticket_no": result["ticket_no"]})
    if result["needs"]:
        cards.append(handoff_offer(result["message"], result["needs"]))
    return Reply(result["message"], cards, "exchange")


def _start_exchange(box: ToolBox, text: str) -> Reply:
    """从一句话里取订单号与故障描述，缺什么问什么。"""
    match = ORDER_ID.search(text)
    reason = _extract_reason(text)
    if match:
        return exchange_reply(box, match[1], reason)
    signed = [o for o in box.list_orders() if o["status"] == "signed"]
    if not signed:
        return Reply("您目前没有已签收的订单。换货需要在签收后申请。", [], "exchange")
    if len(signed) == 1:
        return exchange_reply(box, signed[0]["id"], reason)
    box.context["pending"] = {"type": "pick_order", "purpose": "exchange", "reason": reason}
    return Reply("您要为哪一笔订单申请换货？", [{"type": "order_picker", "purpose": "exchange", "orders": signed}], "exchange")


def _extract_reason(text: str) -> str:
    if m := re.search(r"(?:原因|故障|问题)(?:是)?[:：]\s*(.+)", text):
        return m[1].strip()
    rest = ORDER_ID.sub(" ", text)
    parts = [p.strip() for p in re.split(r"[，。,;；!！\s]+", rest) if p.strip()]
    return "，".join(p for p in parts if FAULT_WORD.search(p) and not APPLY.search(p))


# ---------- 物流 ----------


def logistics_reply(box: ToolBox, order_id: str) -> Reply:
    box.context.pop("pending", None)
    try:
        order = box.get_logistics(order_id)
    except AppError as exc:
        if exc.code == "tool_failed":
            return Reply(
                f"{exc.message}，暂时查不到订单 {order_id.upper()} 的最新进展。您可以稍后重试，或转人工客服核实。",
                [quick(f"查询订单 {order_id.upper()}"), handoff_offer(exc.message, f"请人工核实订单 {order_id.upper()} 的物流")],
                "logistics",
            )
        return Reply(exc.message, [], "logistics")
    if order["events"]:
        latest = order["events"][0]
        text = f"订单 {order['id']} {order['status_label']}。{cn_time(latest['happened_at'])}，{latest['description']}"
    else:
        text = f"订单 {order['id']} {order['status_label']}，还没有物流记录。"
    return Reply(text.rstrip("。") + "。", [{"type": "logistics", "order": order}], "logistics")


def _logistics(box: ToolBox) -> Reply:
    mine = box.list_orders()
    if not mine:
        return Reply("您的账号下还没有订单。", [], "logistics")
    if len(mine) == 1:
        return logistics_reply(box, mine[0]["id"])
    box.context["pending"] = {"type": "pick_order", "purpose": "logistics"}
    return Reply(f"您有 {len(mine)} 笔订单，想查哪一笔？", [{"type": "order_picker", "purpose": "logistics", "orders": mine}], "logistics")


# ---------- 选购 ----------


def _recommend(box: ToolBox, text: str) -> Reply:
    budget, scene, feature = products.parse_budget(text), products.parse_scene(text), products.parse_feature(text)
    previous = box.context.get("rec", {})
    # 只补充新说的条件，预算与用途沿用
    cond = {**previous}
    if budget:
        cond = {k: v for k, v in cond.items() if k not in ("min", "max")} | budget
    if scene:
        cond["scene"] = scene
    if feature:
        cond["feature"] = feature
    box.context["rec"] = cond

    named = None if budget or scene else products.find_by_name(box.conn, text)
    if named:
        return _one_product(box, named)

    found = box.search_products(cond)
    label = products.describe(cond)
    if not found:
        return Reply(_no_match(box, cond, label), [quick("转人工客服")], "recommend")
    if CHEAP.search(text):
        first = found[0]
        text_out = f"{label}里，{first['name']}最便宜，{products.yuan(first['price_cents'])} 元。"
        if len(found) > 1:
            gap = found[1]["price_cents"] - first["price_cents"]
            text_out = text_out[:-1] + (f"，比{found[1]['name']}低 {products.yuan(gap)} 元。" if gap else f"，与{found[1]['name']}同价。")
        return Reply(text_out, [{"type": "products", "items": [products.card(first)]}], "recommend")
    names = "、".join(f"{p['name']} {products.yuan(p['price_cents'])} 元" for p in found)
    return Reply(f"符合“{label}”且有货的有 {len(found)} 款：{names}。", [{"type": "products", "items": [products.card(p) for p in found]}], "recommend")


def _one_product(box: ToolBox, product: dict[str, Any]) -> Reply:
    with box.trace("search_products") as span:
        span.detail = f"按型号查询：{product['name']}"
    if not product["on_sale"] or product["stock"] <= 0:
        state = "已下架" if not product["on_sale"] else "暂时缺货"
        return Reply(f"{product['name']}{state}。可以告诉我用途和预算，我帮您找替代款。", [], "recommend")
    return Reply(f"{product['name']}，{products.yuan(product['price_cents'])} 元，有货。{product['summary']}", [{"type": "products", "items": [products.card(product)]}], "recommend")


def _no_match(box: ToolBox, cond: dict[str, Any], label: str) -> str:
    text = f"没有找到{label}的在售商品。"
    if cond.get("max") is not None:
        relaxed = products.search(box.conn, {k: v for k, v in cond.items() if k not in ("max", "min")})
        if relaxed:
            kind = products.describe({k: v for k, v in cond.items() if k not in ("max", "min")})
            return text + f"可以放宽预算，{kind}最低 {products.yuan(relaxed[0]['price_cents'])} 元起。"
    return text + "可以放宽预算，或减少一个条件再试。"


# ---------- 政策 ----------


def no_basis_reply(query: str) -> Reply:
    topic = query.strip("？?。！! ")[:30]
    return Reply(
        f"店铺目前生效的资料里没有能回答“{topic}”的条款，我不能凭猜测答复。这个问题需要人工客服确认。",
        [handoff_offer("政策资料不足", f"资料中缺少“{topic}”的依据，请人工答复")],
        "policy",
    )


def _policy(box: ToolBox, text: str) -> Reply:
    hits = box.search_policy(text)
    if not hits:
        return no_basis_reply(text)
    cards: list[dict[str, Any]] = [{"type": "citations", "items": [knowledge.citation(h) for h in hits[:2]]}]
    asks_exchange = re.search(r"换", text) and not re.search(r"摔|进水|人为|泡水", text)
    if asks_exchange and hits[0]["doc_type"] == "after_sales":
        return _exchange_policy(box, hits)
    if re.search(r"退款|退钱|我要退|帮我退", text):
        cards.append(handoff_offer("顾客申请退货或退款", "机器人不能执行退款，请人工核实并处理"))
        return Reply(f"{hits[0]['content']} 退货与退款需要人工客服办理。", cards, "policy")
    return Reply(hits[0]["content"], cards, "policy")


def _exchange_policy(box: ToolBox, hits: list[dict[str, Any]]) -> Reply:
    """结合本人已签收订单给出结论，期限取自当前生效的政策。"""
    policy = knowledge.exchange_policy(box.conn)
    if not policy:
        return Reply(
            f"{hits[0]['content']} 系统没能从现行政策里确认换货期限，能否受理请以人工客服答复为准。",
            [{"type": "citations", "items": [knowledge.citation(hits[0])]}, handoff_offer("无法确认换货期限", "政策里没有明确的换货期限，请人工判断")],
            "policy",
        )
    items = [knowledge.citation(policy)] + [knowledge.citation(h) for h in hits if (h["doc_id"], h["seq"]) != (policy["doc_id"], policy["seq"])]
    cards: list[dict[str, Any]] = [{"type": "citations", "items": items[:2]}]
    rule = f"店铺支持签收后 {policy['days']} 天内因质量问题换货。"
    signed = [o for o in box.list_orders() if o["status"] == "signed"]
    if not signed:
        return Reply(rule + "您目前没有已签收的订单。", cards, "policy")
    lines, eligible = [], None
    for order in signed[:3]:
        result = box.check_exchange(order["id"])
        if result["ok"]:
            lines.append(f"您的订单 {order['id']} 于 {cn_date(order['signed_at'])}签收，还在期限内，可以申请换货。")
            eligible = eligible or order
        else:
            lines.append(result["message"])
    if eligible:
        cards.append({"type": "exchange_form", "order_id": eligible["id"], "product_name": eligible["product_name"]})
    else:
        cards.append(handoff_offer("顾客希望换货但不符合自动受理条件", "请核对订单与政策后答复"))
    return Reply(rule + "".join(lines), cards, "policy")


# ---------- 工单 ----------


def _tickets(box: ToolBox) -> Reply:
    rows = box.list_tickets()
    if not rows:
        return Reply("您目前没有工单。", [], "ticket")
    latest = rows[0]
    return Reply(
        f"工单 {latest['ticket_no']}（订单 {latest['order_id']}）当前是“{latest['status_label']}”，{cn_time(latest['updated_at'])}更新。",
        [{"type": "ticket", "ticket_no": t["ticket_no"]} for t in rows[:3]],
        "ticket",
    )


# ---------- 总入口 ----------


def answer(box: ToolBox, text: str) -> Reply:
    text = text.strip()
    pending = box.context.get("pending") or {}

    if COMPLAINT.search(text):
        box.context.pop("pending", None)
        return Reply("很抱歉这次体验不好。我马上为您转接人工客服。", [], "complaint", handoff=("顾客投诉", "请安抚顾客并核实投诉内容"))
    if HANDOFF.search(text) and not NOT_HANDOFF.search(text):
        box.context.pop("pending", None)
        return Reply("好的，为您转接人工客服。", [], "handoff", handoff=("顾客要求人工服务", ""))
    if pending and CANCEL.search(text):
        box.context.pop("pending", None)
        return Reply("好的，已停止。没有提交任何申请。", [], "exchange")

    order_id = ORDER_ID.search(text)
    if order_id:
        wants_exchange = pending.get("purpose") == "exchange" or APPLY.search(text) or (FAULT_WORD.search(text) and "换" in text)
        if wants_exchange and not LOGISTICS.search(text):
            reason = _extract_reason(text) or (pending.get("reason") or "")
            return exchange_reply(box, order_id[1], reason)
        return logistics_reply(box, order_id[1])

    if TICKET.search(text):
        return _tickets(box)
    if LOGISTICS.search(text):
        return _logistics(box)
    if pending.get("type") == "exchange_reason" and not (QUESTION.search(text) or RECOMMEND.search(text)):
        return exchange_reply(box, pending["order_id"], text)
    if APPLY.search(text) and not QUESTION.search(text):
        return _start_exchange(box, text)
    if POLICY.search(text):
        return _policy(box, text)
    if (
        RECOMMEND.search(text)
        or products.parse_budget(text)
        or products.parse_scene(text)
        or products.parse_feature(text)
        or products.find_by_name(box.conn, text)
    ):
        return _recommend(box, text)
    if GREETING.search(text):
        return Reply("您好，我可以帮您选耳机、查订单物流、解答售后政策，或申请换货。", [quick("跑步用，预算 300 元以内", "我的耳机到哪了？", "签收后还能换货吗？")], "greeting")
    if THANKS.search(text):
        return Reply("不客气。如果问题已经解决，可以结束会话并给这次服务打个分。", [{"type": "close_offer"}], "thanks")

    hits = box.search_policy(text)
    if hits:
        return Reply(hits[0]["content"], [{"type": "citations", "items": [knowledge.citation(h) for h in hits[:2]]}], "policy")
    if QUESTION.search(text):
        return no_basis_reply(text)
    return Reply(
        "这句话我没有理解。您可以换个说法，或选择下面的常见问题。",
        [quick("跑步用，预算 300 元以内", "我的耳机到哪了？", "签收后还能换货吗？"), handoff_offer("机器人未能理解问题")],
        "unknown",
    )


__all__ = ["Reply", "answer", "exchange_reply", "logistics_reply", "no_basis_reply", "handoff_offer", "quick", "orders"]
