"""工单查询与流转：待处理 → 处理中 → 已完成；填写原因可关闭。"""

from __future__ import annotations

import sqlite3
from typing import Any

from ..db import many, one, tx
from ..errors import AppError
from ..timeutil import now_iso

STATUS_LABEL = {"pending": "待处理", "processing": "处理中", "done": "已完成", "closed": "已关闭"}
TRANSITIONS = {"pending": {"processing", "closed"}, "processing": {"done", "closed"}, "done": set(), "closed": set()}

_BASE = (
    "SELECT t.*, o.product_name, u.display_name AS customer_name FROM tickets t "
    "JOIN orders o ON o.id = t.order_id JOIN users u ON u.id = t.user_id "
)


def _expand(conn: sqlite3.Connection, row: dict[str, Any]) -> dict[str, Any]:
    events = many(
        conn,
        "SELECT from_status, to_status, operator_name, note, created_at FROM ticket_events WHERE ticket_id = ? ORDER BY id",
        (row["id"],),
    )
    for event in events:
        event["to_label"] = STATUS_LABEL[event["to_status"]]
    return {**row, "status_label": STATUS_LABEL[row["status"]], "next": sorted(TRANSITIONS[row["status"]]), "events": events}


def for_user(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    keys = ("ticket_no", "order_id", "product_name", "reason", "status", "status_label", "close_reason", "created_at", "updated_at", "events")
    rows = many(conn, _BASE + "WHERE t.user_id = ? ORDER BY t.id DESC", (user_id,))
    return [{k: t[k] for k in keys} for t in (_expand(conn, r) for r in rows)]


def by_no(conn: sqlite3.Connection, ticket_no: str) -> dict[str, Any]:
    row = one(conn, _BASE + "WHERE t.ticket_no = ?", (ticket_no,))
    if not row:
        raise AppError(404, "not_found", "没有找到该工单。")
    return _expand(conn, row)


def listing(conn: sqlite3.Connection, status: str = "", keyword: str = "") -> list[dict[str, Any]]:
    where, params = ["1 = 1"], []
    if status == "open":
        where.append("t.status IN ('pending', 'processing')")
    elif status:
        where.append("t.status = ?")
        params.append(status)
    if keyword:
        where.append("(t.ticket_no LIKE ? OR t.order_id LIKE ?)")
        params += [f"%{keyword}%"] * 2
    rows = many(conn, _BASE + f"WHERE {' AND '.join(where)} ORDER BY t.id DESC LIMIT 200", tuple(params))
    return [_expand(conn, r) for r in rows]


def add_event(conn: sqlite3.Connection, ticket_id: int, before: str, after: str, operator: dict[str, Any] | None, note: str = "", ts: str | None = None) -> None:
    conn.execute(
        "INSERT INTO ticket_events(ticket_id, from_status, to_status, operator_id, operator_name, note, created_at) VALUES (?,?,?,?,?,?,?)",
        (ticket_id, before, after, operator["id"] if operator else None, operator["display_name"] if operator else "系统", note, ts or now_iso()),
    )


def transition(conn: sqlite3.Connection, ticket_no: str, to: str, note: str, operator: dict[str, Any]) -> dict[str, Any]:
    from . import conversations

    note = note.strip()
    with tx(conn):
        ticket = by_no(conn, ticket_no)
        if ticket["status"] == to:
            return ticket
        if to not in TRANSITIONS[ticket["status"]]:
            raise AppError(409, "bad_transition", f"工单当前为“{ticket['status_label']}”，不能改为“{STATUS_LABEL.get(to, to)}”。")
        if to == "closed" and not note:
            raise AppError(422, "reason_required", "关闭工单需要填写原因。")
        conn.execute(
            "UPDATE tickets SET status = ?, close_reason = ?, updated_at = ? WHERE id = ?",
            (to, note if to == "closed" else "", now_iso(), ticket["id"]),
        )
        add_event(conn, ticket["id"], ticket["status"], to, operator, note)
        # 顾客在会话里直接看到进展
        active = conversations.active_for(conn, ticket["user_id"])
        if active:
            text = f"工单 {ticket_no} 状态更新为“{STATUS_LABEL[to]}”。" + (f"说明：{note}" if note else "")
            conversations.add_message(conn, active["id"], "system", text, cards=[{"type": "ticket", "ticket_no": ticket_no}])
    return by_no(conn, ticket_no)
