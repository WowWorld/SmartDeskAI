"""换货申请：资格核对 → 确认卡 → 幂等写入工单。"""

from __future__ import annotations

import re
import sqlite3
import time
import uuid
from datetime import timedelta
from typing import Any

from ..config import config
from ..db import one, tx
from ..errors import AppError
from ..timeutil import cn_date, iso, local_date, now, now_iso, parse, today
from . import conversations, faults, knowledge, orders, tickets

CONFIRM_MINUTES = 30
HUMAN_DAMAGE = re.compile(r"摔|进水|泡水|压坏|踩|自己拆|拆开|人为|狗咬|猫咬|洗衣机")


def signed_days(order: dict[str, Any]) -> int:
    return (today() - local_date(order["signed_at"])).days


def _fail(code: str, message: str, *, needs: str = "", **extra: Any) -> dict[str, Any]:
    """needs 非空表示这一步需要人工判断。"""
    return {"ok": False, "code": code, "message": message, "needs": needs, **extra}


def check(conn: sqlite3.Connection, user_id: int, order_id: str, reason: str = "") -> dict[str, Any]:
    """只读核对资格。订单归属校验在 orders.owned 内完成。"""
    order = orders.owned(conn, user_id, order_id)
    oid = order["id"]
    open_ticket = one(
        conn, "SELECT ticket_no FROM tickets WHERE order_id = ? AND status IN ('pending', 'processing')", (oid,)
    )
    if open_ticket:
        no = open_ticket["ticket_no"]
        return _fail("ticket_exists", f"订单 {oid} 已有处理中的换货工单 {no}，不会重复创建。", ticket_no=no)
    verifying = one(conn, "SELECT request_id FROM exchange_requests WHERE order_id = ? AND status = 'processing'", (oid,))
    if verifying:
        return _fail("verifying", f"订单 {oid} 有一笔申请正在等待核实，核实完成前不能重新提交。", request_id=verifying["request_id"])
    if one(conn, "SELECT 1 AS x FROM tickets WHERE order_id = ? AND status = 'done'", (oid,)):
        return _fail("already_exchanged", f"订单 {oid} 已经办理过一次换货，再次申请需要人工核实。", needs="同一订单第二次申请换货，请核实是否受理")
    if order["status"] != "signed":
        return _fail("not_signed", f"订单 {oid} 目前是“{orders.STATUS_LABEL[order['status']]}”，签收后才能申请换货。")
    policy = knowledge.exchange_policy(conn)
    if not policy:
        return _fail("policy_missing", "当前没有可用于核对换货期限的生效政策，系统不能自动受理。", needs=f"没有生效的换货条款，请判断订单 {oid} 能否换货")
    days = signed_days(order)
    if days > policy["days"]:
        return _fail(
            "overdue",
            f"订单 {oid} 于 {cn_date(order['signed_at'])}签收，已过 {days} 天，超出 {policy['days']} 天换货期限，不能自动受理。",
            needs=f"订单 {oid} 超出换货期限，请判断是否特殊处理",
            policy=policy,
        )
    if reason and HUMAN_DAMAGE.search(reason):
        return _fail("need_judgement", "您描述的情况可能涉及人为损坏，需要人工客服判断是否属于换货范围。", needs=f"订单 {oid} 疑似人为损坏，请判断责任", policy=policy)
    return {"ok": True, "order": order, "policy": policy, "days": days}


def prepare(conn: sqlite3.Connection, user_id: int, conversation_id: int, order_id: str, reason: str) -> dict[str, Any]:
    """生成请求编号与确认卡。此时不写工单。"""
    reason = reason.strip()[:300]
    if len(reason) < 2:
        return _fail("reason_required", "请简单描述一下故障情况。")
    with tx(conn):
        result = check(conn, user_id, order_id, reason)
        if not result["ok"]:
            return result
        order, policy = result["order"], result["policy"]
        ts = now_iso()
        conn.execute(
            "UPDATE exchange_requests SET status = 'canceled', status_note = '已被新的申请替代', updated_at = ? "
            "WHERE order_id = ? AND status = 'awaiting_confirm'",
            (ts, order["id"]),
        )
        request_id = f"REQ-{uuid.uuid4().hex[:12].upper()}"
        conn.execute(
            "INSERT INTO exchange_requests(request_id, user_id, conversation_id, order_id, order_version, policy_doc_id, reason, status, created_at, updated_at, expires_at) "
            "VALUES (?,?,?,?,?,?,?,'awaiting_confirm',?,?,?)",
            (request_id, user_id, conversation_id, order["id"], order["version"], policy["doc_id"], reason, ts, ts,
             iso(now() + timedelta(minutes=CONFIRM_MINUTES))),
        )
    card = {
        "type": "exchange_confirm",
        "request_id": request_id,
        "order_id": order["id"],
        "product_name": order["product_name"],
        "reason": reason,
        "signed_at": order["signed_at"],
        "signed_days": result["days"],
        "exchange_days": policy["days"],
        "policy_ref": knowledge.cite_text(policy),
    }
    return {"ok": True, "request_id": request_id, "card": card, "policy": policy}


def _owned_request(conn: sqlite3.Connection, user_id: int, request_id: str) -> dict[str, Any]:
    row = one(
        conn,
        "SELECT r.*, t.ticket_no FROM exchange_requests r LEFT JOIN tickets t ON t.request_id = r.request_id "
        "WHERE r.request_id = ? AND r.user_id = ?",
        (request_id, user_id),
    )
    if not row:
        raise AppError(404, "request_not_found", "没有找到这笔申请。")
    return row


def lookup(conn: sqlite3.Connection, user_id: int, request_id: str) -> dict[str, Any]:
    """超时后按请求编号回查。processing 表示写入结果尚未确定，前端显示“等待核实”。"""
    row = _owned_request(conn, user_id, request_id)
    return {k: row[k] for k in ("request_id", "order_id", "status", "status_note", "ticket_no", "expires_at")}


def cancel(conn: sqlite3.Connection, user_id: int, request_id: str) -> dict[str, Any]:
    with tx(conn):
        row = _owned_request(conn, user_id, request_id)
        if row["status"] == "canceled":
            return lookup(conn, user_id, request_id)
        if row["status"] != "awaiting_confirm":
            raise AppError(409, "bad_state", "这笔申请已经提交，不能取消。如需撤销请联系人工客服。", ticket_no=row["ticket_no"])
        conn.execute(
            "UPDATE exchange_requests SET status = 'canceled', status_note = '顾客取消', updated_at = ? WHERE request_id = ?",
            (now_iso(), request_id),
        )
        if row["conversation_id"]:
            conversations.add_message(conn, row["conversation_id"], "system", f"已取消订单 {row['order_id']} 的换货申请，没有创建工单。")
    return lookup(conn, user_id, request_id)


def _conflict(conn: sqlite3.Connection, row: dict[str, Any], note: str, needs: str) -> AppError:
    conn.execute(
        "UPDATE exchange_requests SET status = 'conflict', status_note = ?, updated_at = ? WHERE request_id = ?",
        (note, now_iso(), row["request_id"]),
    )
    if row["conversation_id"]:
        conversations.request_handoff(conn, row["conversation_id"], note, needs)
    return AppError(409, "conflict", f"{note}，已停止自动提交并转给人工客服。")


def _write_ticket(conn: sqlite3.Connection, row: dict[str, Any]) -> str:
    """在写事务内调用。request_id 唯一约束与“未结工单唯一索引”是最后一道防线。"""
    ts = now_iso()
    policy = one(conn, "SELECT name, version FROM kb_documents WHERE id = ?", (row["policy_doc_id"],)) or {"name": "", "version": ""}
    cur = conn.execute(
        "INSERT INTO tickets(ticket_no, request_id, user_id, order_id, conversation_id, reason, policy_ref, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (row["request_id"], row["request_id"], row["user_id"], row["order_id"], row["conversation_id"], row["reason"],
         f"《{policy['name']}》{policy['version']}", ts, ts),
    )
    ticket_id = int(cur.lastrowid or 0)
    ticket_no = f"GD{today():%y%m%d}{ticket_id:04d}"
    conn.execute("UPDATE tickets SET ticket_no = ? WHERE id = ?", (ticket_no, ticket_id))
    customer = one(conn, "SELECT id, display_name FROM users WHERE id = ?", (row["user_id"],))
    tickets.add_event(conn, ticket_id, "", "pending", customer, "顾客确认提交换货申请")
    conn.execute(
        "UPDATE exchange_requests SET status = 'submitted', status_note = '', updated_at = ? WHERE request_id = ?", (ts, row["request_id"])
    )
    if row["conversation_id"]:
        conversations.add_message(
            conn, row["conversation_id"], "bot", f"换货申请已提交，工单号 {ticket_no}。客服处理后，进展会显示在这里。",
            cards=[{"type": "ticket", "ticket_no": ticket_no}], intent="exchange",
        )
    return ticket_no


def confirm(conn: sqlite3.Connection, user_id: int, request_id: str) -> dict[str, Any]:
    """确认提交。同一请求编号无论调用几次，都只会有一张工单。"""
    fault = faults.take(conn, "ticket_submit")
    error: AppError | None = None
    with tx(conn):
        row = _owned_request(conn, user_id, request_id)
        if row["status"] == "submitted":
            return {**lookup(conn, user_id, request_id), "duplicate": True}
        if row["status"] in ("canceled", "conflict", "expired"):
            raise AppError(409, "bad_state", {"canceled": "这笔申请已取消，请重新申请。", "conflict": "这笔申请已转人工处理。", "expired": "确认已超时，请重新申请。"}[row["status"]])
        if row["status"] == "awaiting_confirm" and parse(row["expires_at"]) < now():
            conn.execute("UPDATE exchange_requests SET status = 'expired', updated_at = ? WHERE request_id = ?", (now_iso(), request_id))
            error = AppError(409, "expired", "确认已超时，请重新申请。")
        else:
            conn.execute("UPDATE exchange_requests SET status = 'processing', updated_at = ? WHERE request_id = ?", (now_iso(), request_id))
    if error:
        raise error

    if fault == "before_write":
        time.sleep(config.fault_delay)
        raise AppError(504, "submit_unknown", "提交超时，结果等待核实。", request_id=request_id)

    duplicate = False
    with tx(conn):
        row = _owned_request(conn, user_id, request_id)
        if row["status"] == "submitted":  # 双击时另一次请求已先写入
            duplicate = True
        elif row["status"] == "conflict":
            error = AppError(409, "bad_state", "这笔申请已转人工处理。")
        else:
            order = orders.owned(conn, user_id, row["order_id"])
            policy = knowledge.exchange_policy(conn)
            oid = order["id"]
            existing = one(conn, "SELECT ticket_no FROM tickets WHERE order_id = ? AND status IN ('pending', 'processing')", (oid,))
            if existing:
                error = _conflict(conn, row, f"订单 {oid} 已有工单 {existing['ticket_no']}", f"订单 {oid} 出现第二笔换货申请，请核对")
            elif order["version"] != row["order_version"] or order["status"] != "signed":
                error = _conflict(conn, row, f"订单 {oid} 的状态在确认前发生了变化", f"订单 {oid} 现为“{orders.STATUS_LABEL[order['status']]}”，请核对后决定是否换货")
            elif not policy or policy["doc_id"] != row["policy_doc_id"]:
                error = _conflict(conn, row, "售后政策在确认前已变更或失效", f"请按最新政策判断订单 {oid} 能否换货")
            else:
                _write_ticket(conn, row)
    if error:
        raise error

    if fault == "after_write":
        time.sleep(config.fault_delay)
        raise AppError(504, "submit_unknown", "提交超时，结果等待核实。", request_id=request_id)
    return {**lookup(conn, user_id, request_id), "duplicate": duplicate}
