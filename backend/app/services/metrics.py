"""运营指标。会话按开始日期归属，解决率与满意度按结束日期归属。"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from ..db import one
from ..timeutil import day_range


def day_stats(conn: sqlite3.Connection, day: date) -> dict[str, Any]:
    start, end = day_range(day)
    params = {"s": start, "e": end}
    opened = one(
        conn,
        "SELECT COUNT(DISTINCT user_id) AS visitors, COUNT(*) AS conversations, COALESCE(SUM(handed_off), 0) AS handoffs "
        "FROM conversations WHERE created_at >= :s AND created_at < :e",
        params,
    )
    ended = one(
        conn,
        "SELECT COUNT(*) AS ended, COALESCE(SUM(handed_off = 0 AND resolved = 1), 0) AS ai_resolved, "
        "COUNT(rating) AS rating_count, AVG(rating) AS rating_avg "
        "FROM conversations WHERE state = 'closed' AND ended_at >= :s AND ended_at < :e",
        params,
    )
    assert opened and ended
    return {
        "date": day.isoformat(),
        **opened,
        "ended": ended["ended"],
        "ai_resolved": ended["ai_resolved"],
        # 分母为零时返回 null，由页面显示“暂无数据”
        "resolution_rate": round(ended["ai_resolved"] / ended["ended"], 4) if ended["ended"] else None,
        "rating_count": ended["rating_count"],
        "rating_avg": round(ended["rating_avg"], 2) if ended["rating_count"] else None,
    }


def dashboard(conn: sqlite3.Connection, day: date, days: int = 14) -> dict[str, Any]:
    open_tickets = one(conn, "SELECT COUNT(*) AS n FROM tickets WHERE status IN ('pending', 'processing')")
    assert open_tickets
    return {
        "summary": day_stats(conn, day),
        "open_tickets": open_tickets["n"],
        "trend": [day_stats(conn, day - timedelta(days=offset)) for offset in range(days - 1, -1, -1)],
    }
