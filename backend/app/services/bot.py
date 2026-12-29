"""一条顾客消息的完整处理流程。"""

from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from ..db import one, tx
from ..errors import AppError
from ..security import redact
from . import agent_config, conversations, live, offline, toollog
from .llm import ExternalError
from .tools import ToolBox


def handle(conn: sqlite3.Connection, user: dict[str, Any], content: str, client_msg_id: str, action: dict[str, Any] | None = None) -> int:
    """保存消息并按需让机器人回复，返回会话编号。同一 client_msg_id 重发不会重复处理。"""
    with tx(conn):
        conv = conversations.ensure_active(conn, user["id"])
        if one(conn, "SELECT 1 AS x FROM messages WHERE conversation_id = ? AND client_msg_id = ?", (conv["id"], client_msg_id)):
            return conv["id"]
        conversations.add_message(conn, conv["id"], "customer", content, client_msg_id=client_msg_id)
    if conv["state"] != "bot":  # 排队或人工接待中，机器人不插话
        return conv["id"]

    cfg = agent_config.load(conn)
    context = conv["context"]
    box = ToolBox(conn, user, conv["id"], context, cfg["mode"], f"msg-{uuid.uuid4().hex[:12]}")
    reply = _reply(box, cfg, content, action)

    with tx(conn):
        conversations.save_context(conn, conv["id"], context)
        # 思考期间客服可能已接管，这时不再插入机器人回复
        if conversations.get(conn, conv["id"])["state"] == "bot":
            conversations.add_message(conn, conv["id"], "bot", reply.text, cards=reply.cards, intent=reply.intent)
            if reply.handoff:
                conversations.request_handoff(conn, conv["id"], *reply.handoff)
    return conv["id"]


def _reply(box: ToolBox, cfg: dict[str, Any], content: str, action: dict[str, Any] | None) -> offline.Reply:
    try:
        # 点按钮的操作含义明确，直接执行，不经过模型
        if action and action["type"] == "view_order":
            return offline.logistics_reply(box, action["order_id"])
        if action and action["type"] == "start_exchange":
            return offline.exchange_reply(box, action["order_id"], action.get("reason") or "")
        if cfg["mode"] == "live":
            return live.answer(box, cfg)
        return offline.answer(box, content)
    except AppError as exc:
        return offline.Reply(exc.message, [], "error")
    except ExternalError as exc:
        box.fact(f"外部服务异常：{exc}")
        return offline.Reply(
            f"真实 AI 服务暂时不可用：{exc}。您的消息已保存，可以稍后重试，或转人工客服。",
            [offline.handoff_offer("AI 服务不可用", "模型服务异常，请人工答复顾客")],
            "error",
        )
    except Exception as exc:  # 兜底：顾客不应看到空白，原因进日志
        with toollog.trace(box.conn, "bot_error", request_id=box.request_id, mode=box.mode, conversation_id=box.conversation_id) as span:
            span.success, span.detail = False, redact(f"{type(exc).__name__}: {exc}")
        return offline.Reply("系统处理这条消息时出错了，已记录原因。您可以重试，或转人工客服。", [offline.handoff_offer("系统处理出错", "请查看调用日志并人工答复")], "error")
