"""订单与物流。所有顾客侧查询都带 user_id 条件，归属校验在 SQL 层完成。"""

from __future__ import annotations

import sqlite3
from typing import Any

from ..db import many, one
from ..errors import order_unavailable

STATUS_LABEL = {"pending": "待发货", "shipping": "运输中", "signed": "已签收", "canceled": "已取消"}


def _public(order: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "product_name", "quantity", "amount_cents", "status", "carrier", "created_at", "signed_at", "updated_at")
    data = {k: order[k] for k in keys}
    data["status_label"] = STATUS_LABEL[order["status"]]
    data["tracking_tail"] = order["tracking_no"][-4:]
    return data


def list_for(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    return [_public(o) for o in many(conn, "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, id", (user_id,))]


def owned(conn: sqlite3.Connection, user_id: int, order_id: str) -> dict[str, Any]:
    order = one(conn, "SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id.strip().upper(), user_id))
    if not order:
        raise order_unavailable()
    return order


def logistics(conn: sqlite3.Connection, order_id: str) -> list[dict[str, Any]]:
    return many(
        conn,
        "SELECT happened_at, location, description FROM shipment_events WHERE order_id = ? ORDER BY happened_at DESC, id DESC",
        (order_id,),
    )


def detail_for(conn: sqlite3.Connection, user_id: int, order_id: str) -> dict[str, Any]:
    order = owned(conn, user_id, order_id)
    return {**_public(order), "events": logistics(conn, order["id"])}
