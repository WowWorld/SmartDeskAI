"""经营日报。n8n 与本地手动生成共用同一份脱敏源数据，同一日期只保留一份。"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import date
from typing import Any

from ..db import dumps, many, one, tx
from ..errors import AppError
from ..security import redact, redact_deep
from ..timeutil import day_range, now_iso
from . import faults, metrics
from .tickets import STATUS_LABEL

TOPICS = {
    "recommend": "商品选购",
    "logistics": "订单物流",
    "policy": "售后政策",
    "exchange": "换货申请",
    "ticket": "工单进度",
    "complaint": "投诉",
    "handoff": "要求人工",
    "unknown": "未识别问题",
}
NEGATIVE = re.compile(r"投诉|差评|差劲|骗|太慢|生气|失望|忍|没人管|退钱")
STAT_KEYS = ("visitors", "conversations", "handoffs", "ended", "ai_resolved", "resolution_rate")


def daily_data(conn: sqlite3.Connection, day: date) -> dict[str, Any]:
    """某自然日的脱敏记录。不含姓名、联系方式，顾客只有内部编号。"""
    start, end = day_range(day)
    convs = many(
        conn,
        "SELECT id, user_id, state, handed_off, handoff_reason, resolved, rating FROM conversations "
        "WHERE created_at >= ? AND created_at < ? ORDER BY id",
        (start, end),
    )
    records = []
    for conv in convs:
        rows = many(conn, "SELECT sender, content, intent FROM messages WHERE conversation_id = ? ORDER BY id", (conv["id"],))
        questions, current = [], None
        for row in rows:  # 顾客的每句话对应随后机器人回复的意图
            if row["sender"] == "customer":
                current = {"text": redact(row["content"])[:120], "topic": ""}
                questions.append(current)
            elif row["sender"] == "bot" and current and not current["topic"]:
                current["topic"] = row["intent"]
        records.append(
            {
                "conversation_id": conv["id"],
                "customer": f"C{conv['user_id']}",
                "handed_off": bool(conv["handed_off"]),
                "handoff_reason": redact(conv["handoff_reason"]),
                "resolved": None if conv["resolved"] is None else bool(conv["resolved"]),
                "rating": conv["rating"],
                "questions": questions,
            }
        )
    open_tickets = many(
        conn,
        "SELECT ticket_no, order_id, status, reason, conversation_id, created_at FROM tickets "
        "WHERE status IN ('pending', 'processing') AND created_at < ? ORDER BY created_at, id",
        (end,),
    )
    for ticket in open_tickets:
        ticket["status_label"] = STATUS_LABEL[ticket["status"]]
        ticket["reason"] = redact(ticket["reason"])[:120]
    stats = metrics.day_stats(conn, day)
    return {"date": day.isoformat(), "topics": TOPICS, "stats": {k: stats[k] for k in STAT_KEYS}, "records": records, "open_tickets": open_tickets}


def summarize(data: dict[str, Any]) -> dict[str, Any]:
    """与 workflows/n8n/aggregate.js 逻辑一致，测试会比对两者输出。"""
    topics: dict[str, dict[str, Any]] = {}
    for record in data["records"]:
        for q in record["questions"]:
            label = data["topics"].get(q["topic"])
            if not label:
                continue
            entry = topics.setdefault(label, {"topic": label, "count": 0, "examples": [], "conversation_ids": []})
            entry["count"] += 1
            if len(entry["examples"]) < 3 and q["text"] not in entry["examples"]:
                entry["examples"].append(q["text"])
            if record["conversation_id"] not in entry["conversation_ids"]:
                entry["conversation_ids"].append(record["conversation_id"])
    complaints = []
    for record in data["records"]:
        negative = next((q["text"] for q in record["questions"] if NEGATIVE.search(q["text"])), None)
        reasons = []
        if negative:
            reasons.append("出现不满表述")
        if record["rating"] is not None and record["rating"] <= 2:
            reasons.append(f"评分 {record['rating']} 分")
        if record["resolved"] is False:
            reasons.append("顾客反馈未解决")
        if reasons:
            last = record["questions"][-1]["text"] if record["questions"] else ""
            complaints.append({"conversation_id": record["conversation_id"], "reason": "、".join(reasons), "excerpt": negative or last})
    return {
        "date": data["date"],
        "stats": data["stats"],
        "top_questions": sorted(topics.values(), key=lambda t: (-t["count"], t["topic"]))[:5],
        "complaints": complaints,
        "open_tickets": data["open_tickets"],
    }


def _record_run(conn: sqlite3.Connection, day: str, source: str, success: bool, error: str, started: str, ms: int) -> None:
    conn.execute(
        "INSERT INTO report_runs(report_date, source, success, error, started_at, duration_ms) VALUES (?,?,?,?,?,?)",
        (day, source, int(success), redact(error)[:300], started, ms),
    )


def save(conn: sqlite3.Connection, day: date, content: dict[str, Any], source: str, *, generated_at: str | None = None) -> dict[str, Any]:
    """按日期覆盖保存。外部提交的统计必须与本库重新计算的一致，否则拒收。"""
    expected = {k: v for k, v in metrics.day_stats(conn, day).items() if k in STAT_KEYS}
    submitted = content.get("stats") or {}
    diff = [k for k in STAT_KEYS if submitted.get(k) != expected[k]]
    if diff:
        raise AppError(409, "stats_mismatch", f"日报统计与系统数据不一致：{'、'.join(diff)}。请重新运行流程。")
    with tx(conn):
        conn.execute(
            "INSERT INTO daily_reports(report_date, content, source, generated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(report_date) DO UPDATE SET content = excluded.content, source = excluded.source, "
            "generated_at = excluded.generated_at, revision = daily_reports.revision + 1",
            (day.isoformat(), dumps(redact_deep(content)), source, generated_at or now_iso()),
        )
    return get(conn, day.isoformat())


def generate(conn: sqlite3.Connection, day: date, source: str = "manual") -> dict[str, Any]:
    started, clock = now_iso(), time.perf_counter()
    try:
        if faults.take(conn, "report"):
            raise AppError(503, "report_failed", "模拟故障：读取会话记录超时")
        report = save(conn, day, summarize(daily_data(conn, day)), source)
    except AppError as exc:
        _record_run(conn, day.isoformat(), source, False, exc.message, started, round((time.perf_counter() - clock) * 1000))
        raise
    _record_run(conn, day.isoformat(), source, True, "", started, round((time.perf_counter() - clock) * 1000))
    return report


def receive(conn: sqlite3.Connection, day: date, content: dict[str, Any], source: str = "n8n") -> dict[str, Any]:
    """接收 n8n 提交的日报。"""
    started, clock = now_iso(), time.perf_counter()
    try:
        report = save(conn, day, {**content, "date": day.isoformat()}, source)
    except AppError as exc:
        _record_run(conn, day.isoformat(), source, False, exc.message, started, 0)
        raise
    _record_run(conn, day.isoformat(), source, True, "", started, round((time.perf_counter() - clock) * 1000))
    return report


def record_failure(conn: sqlite3.Connection, day: str, error: str, source: str = "n8n") -> None:
    _record_run(conn, day, source, False, error or "工作流执行失败，未返回原因", now_iso(), 0)


def get(conn: sqlite3.Connection, day: str) -> dict[str, Any]:
    row = one(conn, "SELECT * FROM daily_reports WHERE report_date = ?", (day,))
    if not row:
        raise AppError(404, "not_found", f"{day} 还没有日报。")
    return {**row, "content": json.loads(row["content"])}


def listing(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = many(conn, "SELECT * FROM daily_reports ORDER BY report_date DESC LIMIT 60")
    return {
        "reports": [
            {k: r[k] for k in ("report_date", "source", "revision", "generated_at")} | {"stats": json.loads(r["content"])["stats"]} for r in rows
        ],
        "runs": many(conn, "SELECT * FROM report_runs ORDER BY id DESC LIMIT 30"),
    }
