"""会话、消息与人工接管。

状态：bot（AI 接待）→ waiting（排队等人工）→ human（客服接待）→ bot（归还）；closed 为已结束。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db import dumps, many, one, tx
from ..errors import AppError
from ..security import redact_deep
from ..timeutil import now_iso
from . import orders, tickets

STATE_LABEL = {"bot": "AI 接待中", "waiting": "等待人工", "human": "人工接待中", "closed": "已结束"}


def _load(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "context": json.loads(row["context"]), "handoff_brief": json.loads(row["handoff_brief"])}


def get(conn: sqlite3.Connection, conv_id: int) -> dict[str, Any]:
    row = one(conn, "SELECT * FROM conversations WHERE id = ?", (conv_id,))
    if not row:
        raise AppError(404, "not_found", "没有找到该会话。")
    return _load(row)


def active_for(conn: sqlite3.Connection, user_id: int) -> dict[str, Any] | None:
    row = one(conn, "SELECT * FROM conversations WHERE user_id = ? AND state <> 'closed'", (user_id,))
    return _load(row) if row else None


def ensure_active(conn: sqlite3.Connection, user_id: int) -> dict[str, Any]:
    with tx(conn):
        conv = active_for(conn, user_id)
        if conv:
            return conv
        ts = now_iso()
        cur = conn.execute("INSERT INTO conversations(user_id, created_at, updated_at) VALUES (?, ?, ?)", (user_id, ts, ts))
        return get(conn, int(cur.lastrowid or 0))


def add_message(
    conn: sqlite3.Connection,
    conv_id: int,
    sender: str,
    content: str,
    *,
    sender_name: str = "",
    cards: list[dict[str, Any]] | None = None,
    intent: str = "",
    client_msg_id: str | None = None,
    created_at: str | None = None,
) -> int:
    ts = created_at or now_iso()
    cur = conn.execute(
        "INSERT INTO messages(conversation_id, sender, sender_name, content, cards, intent, client_msg_id, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (conv_id, sender, sender_name, content, dumps(cards or []), intent, client_msg_id, ts),
    )
    conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (ts, conv_id))
    return int(cur.lastrowid or 0)


def messages(conn: sqlite3.Connection, conv_id: int, after: int = 0) -> list[dict[str, Any]]:
    rows = many(
        conn,
        "SELECT id, sender, sender_name, content, cards, intent, created_at FROM messages WHERE conversation_id = ? AND id > ? ORDER BY id",
        (conv_id, after),
    )
    return [{**r, "cards": json.loads(r["cards"])} for r in rows]


def save_context(conn: sqlite3.Connection, conv_id: int, context: dict[str, Any]) -> None:
    conn.execute("UPDATE conversations SET context = ? WHERE id = ?", (dumps(context), conv_id))


def public(conn: sqlite3.Connection, conv: dict[str, Any]) -> dict[str, Any]:
    """两端共用的会话概要。不含内部上下文。"""
    agent = one(conn, "SELECT display_name FROM users WHERE id = ?", (conv["assigned_agent_id"],)) if conv["assigned_agent_id"] else None
    keys = ("id", "state", "handed_off", "handoff_reason", "resolved", "rating", "created_at", "updated_at", "ended_at")
    return {**{k: conv[k] for k in keys}, "state_label": STATE_LABEL[conv["state"]], "agent_name": agent["display_name"] if agent else ""}


def live_cards(conn: sqlite3.Connection, conv: dict[str, Any]) -> dict[str, Any]:
    """卡片里的工单与申请状态会变，随每次轮询返回最新值，两端看到的始终一致。"""
    requests = many(
        conn,
        "SELECT r.request_id, r.status, r.status_note, r.expires_at, t.ticket_no FROM exchange_requests r "
        "LEFT JOIN tickets t ON t.request_id = r.request_id WHERE r.conversation_id = ?",
        (conv["id"],),
    )
    return {
        "tickets": {t["ticket_no"]: t for t in tickets.for_user(conn, conv["user_id"])},
        "requests": {r["request_id"]: r for r in requests},
    }


# ---------- 人工接管 ----------


def request_handoff(conn: sqlite3.Connection, conv_id: int, reason: str, needs: str = "") -> dict[str, Any]:
    """进入人工排队，并把“问了什么、查到什么、要判断什么”整理给客服。重复请求不重复排队。"""
    with tx(conn):
        conv = get(conn, conv_id)
        if conv["state"] != "bot":
            return conv
        last = one(
            conn,
            "SELECT content FROM messages WHERE conversation_id = ? AND sender = 'customer' ORDER BY id DESC LIMIT 1",
            (conv_id,),
        )
        brief = {
            "question": last["content"] if last else "",
            "facts": conv["context"].get("facts", [])[-6:],
            "needs": needs or "请与顾客确认诉求后处理",
        }
        conn.execute(
            "UPDATE conversations SET state = 'waiting', handed_off = 1, handoff_reason = ?, handoff_brief = ?, updated_at = ? WHERE id = ?",
            (reason, dumps(brief), now_iso(), conv_id),
        )
        add_message(conn, conv_id, "system", "已为您转接人工客服，正在排队。等待期间可以继续补充情况，客服接入后都能看到。", intent="queue")
    return get(conn, conv_id)


def cancel_handoff(conn: sqlite3.Connection, conv_id: int) -> dict[str, Any]:
    with tx(conn):
        conv = get(conn, conv_id)
        if conv["state"] != "waiting":
            raise AppError(409, "bad_state", "客服已接入，或当前没有在排队。")
        conn.execute("UPDATE conversations SET state = 'bot', updated_at = ? WHERE id = ?", (now_iso(), conv_id))
        add_message(conn, conv_id, "system", "已取消排队，由 AI 继续为您服务。", intent="return")
    return get(conn, conv_id)


def visible_to_agent(conn: sqlite3.Connection, conv_id: int, agent_id: int) -> dict[str, Any]:
    """客服能看到：排队中的、分配给自己的、自己接待过的，以及工单关联的会话。"""
    conv = get(conn, conv_id)
    if conv["state"] == "waiting" or agent_id in (conv["assigned_agent_id"], conv["last_agent_id"]):
        return conv
    if conv["assigned_agent_id"] is None and one(conn, "SELECT 1 AS x FROM tickets WHERE conversation_id = ?", (conv_id,)):
        return conv
    raise AppError(403, "not_assigned", "该会话未分配给您。")


def takeover(conn: sqlite3.Connection, conv_id: int, agent: dict[str, Any]) -> dict[str, Any]:
    with tx(conn):
        conv = visible_to_agent(conn, conv_id, agent["id"])
        if conv["state"] == "human":
            if conv["assigned_agent_id"] == agent["id"]:
                return conv
            raise AppError(409, "taken", "该会话已由其他客服接管。")
        if conv["state"] == "closed":
            raise AppError(409, "closed", "会话已结束，无法接管。")
        conn.execute(
            "UPDATE conversations SET state = 'human', assigned_agent_id = ?, last_agent_id = ?, handed_off = 1, "
            "handoff_reason = CASE WHEN handoff_reason = '' THEN '客服主动接管' ELSE handoff_reason END, updated_at = ? WHERE id = ?",
            (agent["id"], agent["id"], now_iso(), conv_id),
        )
        add_message(conn, conv_id, "system", f"{agent['display_name']}已接入，接下来由人工客服为您服务。", intent="takeover")
    return get(conn, conv_id)


def _assigned(conn: sqlite3.Connection, conv_id: int, agent_id: int) -> dict[str, Any]:
    conv = get(conn, conv_id)
    if conv["assigned_agent_id"] != agent_id:
        raise AppError(403, "not_assigned", "该会话未分配给您。")
    if conv["state"] != "human":
        raise AppError(409, "bad_state", "请先接管会话。")
    return conv


def agent_reply(conn: sqlite3.Connection, conv_id: int, agent: dict[str, Any], content: str) -> None:
    with tx(conn):
        _assigned(conn, conv_id, agent["id"])
        add_message(conn, conv_id, "agent", content, sender_name=agent["display_name"])


def return_to_bot(conn: sqlite3.Connection, conv_id: int, agent: dict[str, Any]) -> dict[str, Any]:
    with tx(conn):
        conv = _assigned(conn, conv_id, agent["id"])
        context = {k: v for k, v in conv["context"].items() if k != "pending"}
        conn.execute(
            "UPDATE conversations SET state = 'bot', assigned_agent_id = NULL, context = ?, updated_at = ? WHERE id = ?",
            (dumps(context), now_iso(), conv_id),
        )
        add_message(conn, conv_id, "system", "人工服务已结束，由 AI 继续为您服务。需要时可以再次转人工。", intent="return")
    return get(conn, conv_id)


def close(conn: sqlite3.Connection, conv_id: int, resolved: bool | None, rating: int | None) -> dict[str, Any]:
    with tx(conn):
        conv = get(conn, conv_id)
        if conv["state"] == "closed":
            return conv
        ts = now_iso()
        add_message(conn, conv_id, "system", "会话已结束。", intent="closed")
        conn.execute(
            "UPDATE conversations SET state = 'closed', assigned_agent_id = NULL, resolved = ?, rating = ?, ended_at = ?, updated_at = ? WHERE id = ?",
            (None if resolved is None else int(resolved), rating, ts, ts, conv_id),
        )
    return get(conn, conv_id)


def desk_list(conn: sqlite3.Connection, agent_id: int, tab: str) -> list[dict[str, Any]]:
    where = {
        "waiting": "c.state = 'waiting'",
        "mine": "c.state = 'human' AND c.assigned_agent_id = :agent",
        "history": "c.last_agent_id = :agent AND c.state IN ('bot', 'closed')",
    }[tab]
    order = "c.updated_at ASC" if tab == "waiting" else "c.updated_at DESC"
    rows = many(
        conn,
        "SELECT c.*, u.display_name AS customer_name, "
        "(SELECT m.content FROM messages m WHERE m.conversation_id = c.id AND m.sender <> 'system' ORDER BY m.id DESC LIMIT 1) AS last_message, "
        "(SELECT m.sender FROM messages m WHERE m.conversation_id = c.id AND m.sender <> 'system' ORDER BY m.id DESC LIMIT 1) AS last_sender "
        f"FROM conversations c JOIN users u ON u.id = c.user_id WHERE {where} ORDER BY {order} LIMIT 50",
        {"agent": agent_id},
    )
    extra = ("customer_name", "last_message", "last_sender")
    return [{**public(conn, _load(r)), **{k: r[k] for k in extra}} for r in rows]


def desk_detail(conn: sqlite3.Connection, conv: dict[str, Any], after: int = 0) -> dict[str, Any]:
    customer = one(conn, "SELECT display_name FROM users WHERE id = ?", (conv["user_id"],)) or {}
    return {
        "conversation": {**public(conn, conv), "customer_name": customer.get("display_name", ""), "brief": conv["handoff_brief"]},
        "messages": messages(conn, conv["id"], after),
        "orders": orders.list_for(conn, conv["user_id"]),
        **live_cards(conn, conv),
    }


def masked_detail(conn: sqlite3.Connection, conv_id: int) -> dict[str, Any]:
    """给管理员从日报追查用。联系方式与凭据已抹去，顾客以编号代称。"""
    conv = get(conn, conv_id)
    detail = desk_detail(conn, conv)
    detail["conversation"]["customer_name"] = f"顾客 #{conv['user_id']}"
    detail.pop("orders")
    return redact_deep(detail)
