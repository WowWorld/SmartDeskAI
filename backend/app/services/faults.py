"""演示用故障开关，只在离线演示模式可用。触发一次后自动复位，便于演示“失败 → 重试成功”。"""

from __future__ import annotations

import sqlite3
from typing import Any

from ..db import get_setting, set_setting, tx

DEFAULTS: dict[str, Any] = {"ticket_submit": "none", "order_query": False, "report": False}
TICKET_MODES = ("none", "after_write", "before_write")


def current(conn: sqlite3.Connection) -> dict[str, Any]:
    return {**DEFAULTS, **get_setting(conn, "faults", {})}


def update(conn: sqlite3.Connection, changes: dict[str, Any]) -> dict[str, Any]:
    with tx(conn):
        set_setting(conn, "faults", {**current(conn), **changes})
    return current(conn)


def take(conn: sqlite3.Connection, key: str) -> Any:
    """读取并复位。没有开启时不产生写操作。"""
    if current(conn)[key] == DEFAULTS[key]:
        return DEFAULTS[key]
    with tx(conn):
        value = current(conn)[key]
        set_setting(conn, "faults", {**current(conn), key: DEFAULTS[key]})
    return value
