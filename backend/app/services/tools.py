"""机器人可用的工具。离线规则与真实模型共用同一套实现。

顾客身份来自服务端会话，工具参数里没有 user_id，模型无法指定“查谁的订单”。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Any

from ..errors import AppError
from ..security import redact
from . import aftersales, faults, knowledge, orders, products, tickets, toollog


@dataclass
class ToolBox:
    conn: sqlite3.Connection
    user: dict[str, Any]
    conversation_id: int
    context: dict[str, Any]
    mode: str
    request_id: str
    cards: list[dict[str, Any]] = field(default_factory=list)

    def trace(self, tool: str):
        return toollog.trace(self.conn, tool, request_id=self.request_id, mode=self.mode, conversation_id=self.conversation_id)

    def fact(self, text: str) -> None:
        """记下系统查到的事实，转人工时交给客服。"""
        facts = [f for f in self.context.get("facts", []) if f != text]
        self.context["facts"] = [*facts, redact(text)][-8:]

    def add_card(self, card: dict[str, Any]) -> None:
        if card not in self.cards:
            self.cards.append(card)

    # ---------- 商品 ----------

    def search_products(self, cond: dict[str, Any], limit: int = 4) -> list[dict[str, Any]]:
        with self.trace("search_products") as span:
            found = products.search(self.conn, cond, limit)
            span.detail = f"条件：{products.describe(cond)}；命中 {len(found)} 款"
            self.fact(f"按“{products.describe(cond)}”查到 {len(found)} 款在售商品")
            return found

    # ---------- 订单 ----------

    def list_orders(self) -> list[dict[str, Any]]:
        with self.trace("list_orders") as span:
            rows = orders.list_for(self.conn, self.user["id"])
            span.detail = f"本人订单 {len(rows)} 笔"
            return rows

    def get_logistics(self, order_id: str) -> dict[str, Any]:
        with self.trace("get_logistics") as span:
            if faults.take(self.conn, "order_query"):
                raise AppError(503, "tool_failed", "物流服务暂时没有响应")
            order = orders.detail_for(self.conn, self.user["id"], order_id)
            latest = order["events"][0]["description"] if order["events"] else "暂无物流记录"
            span.detail = f"订单 {order['id']}：{order['status_label']}"
            self.fact(f"订单 {order['id']}（{order['product_name']}）{order['status_label']}，最近物流：{latest}")
            return order

    # ---------- 政策 ----------

    def search_policy(self, query: str) -> list[dict[str, Any]]:
        with self.trace("search_policy") as span:
            hits = knowledge.search(self.conn, query)
            span.detail = "命中：" + "；".join(knowledge.cite_text(h) for h in hits) if hits else "没有足够依据"
            self.fact(f"政策依据：{knowledge.cite_text(hits[0])}" if hits else f"政策资料中没有“{query[:30]}”的依据")
            return hits

    # ---------- 售后 ----------

    def check_exchange(self, order_id: str) -> dict[str, Any]:
        with self.trace("check_exchange") as span:
            result = aftersales.check(self.conn, self.user["id"], order_id)
            span.detail = f"订单 {order_id}：" + ("符合换货条件" if result["ok"] else result["message"])
            return result

    def start_exchange(self, order_id: str, reason: str) -> dict[str, Any]:
        with self.trace("start_exchange") as span:
            result = aftersales.prepare(self.conn, self.user["id"], self.conversation_id, order_id, reason)
            span.success = result["ok"] or not result["needs"]
            span.detail = f"已生成确认卡 {result['request_id']}" if result["ok"] else result["message"]
            self.fact(f"订单 {order_id} 换货资格：" + ("符合，已生成确认卡" if result["ok"] else result["message"]))
            return result

    def list_tickets(self) -> list[dict[str, Any]]:
        with self.trace("list_tickets") as span:
            rows = tickets.for_user(self.conn, self.user["id"])
            span.detail = f"本人工单 {len(rows)} 张"
            return rows
