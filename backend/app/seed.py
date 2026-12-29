"""数据库初始化与重置。

用法：
  python -m app.seed            数据库为空时写入演示数据，已有数据则不动
  python -m app.seed --reset    清空并恢复基准数据
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from .config import config
from .db import connect, dumps, init_schema, one, tx
from .security import hash_password
from .services import conversations, knowledge, reports, tickets
from .timeutil import BEIJING, iso, now, today

VISITOR_COUNT = 24


def _baseline() -> dict[str, Any]:
    return json.loads((config.demo_data_dir / "baseline.json").read_text(encoding="utf-8"))


def _hours_ago(hours: float) -> str:
    return iso(now() - timedelta(hours=hours))


def _at(days_ago: int, hour: int, minute: int) -> datetime:
    day = today() - timedelta(days=days_ago)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=BEIJING)


def _seed_users(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    password = hash_password(config.demo_password)  # 演示账号共用一个口令
    created = _hours_ago(24 * 30)
    users = [(u["username"], u["display_name"], u["role"], password, u.get("phone", "")) for u in data["users"]]
    users += [(f"visitor{i:02d}", f"访客 {i:02d}", "customer", None, "") for i in range(1, VISITOR_COUNT + 1)]  # 历史样本，不可登录
    conn.executemany(
        "INSERT INTO users(username, display_name, role, password_hash, phone, created_at) VALUES (?,?,?,?,?,?)",
        [(*u, created) for u in users],
    )
    return {r["username"]: dict(r) for r in conn.execute("SELECT id, username, display_name, role FROM users")}


def _seed_catalog(conn: sqlite3.Connection, data: dict[str, Any], users: dict[str, dict[str, Any]]) -> None:
    created = _hours_ago(24 * 30)
    for p in data["products"]:
        conn.execute(
            "INSERT INTO products(sku, name, form, scenes, features, summary, price_cents, stock, on_sale, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (p["sku"], p["name"], p["form"], dumps(p["scenes"]), dumps(p["features"]), p["summary"], p["price"] * 100, p["stock"], int(p["on_sale"]), created, created),
        )
    for o in data["orders"]:
        product = one(conn, "SELECT * FROM products WHERE sku = ?", (o["sku"],))
        user = users[o["username"]]
        phone = next(u["phone"] for u in data["users"] if u["username"] == o["username"])
        assert product
        conn.execute(
            "INSERT INTO orders(id, user_id, product_id, product_name, amount_cents, status, carrier, tracking_no, receiver_phone, created_at, signed_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (o["id"], user["id"], product["id"], product["name"], product["price_cents"], o["status"], o["carrier"], o["tracking_no"], phone,
             _hours_ago(o["created_hours_ago"]), _hours_ago(o["signed_hours_ago"]) if "signed_hours_ago" in o else None, _hours_ago(o["events"][-1]["hours_ago"])),
        )
        conn.executemany(
            "INSERT INTO shipment_events(order_id, happened_at, location, description) VALUES (?,?,?,?)",
            [(o["id"], _hours_ago(e["hours_ago"]), e["location"], e["description"]) for e in o["events"]],
        )


def _seed_knowledge(conn: sqlite3.Connection, data: dict[str, Any]) -> None:
    for d in data["documents"]:
        doc = knowledge.add_document(
            conn, name=d["name"], version=d["version"], doc_type=d["doc_type"], file_name=d["file"],
            data=(config.demo_data_dir / "knowledge" / d["file"]).read_bytes(), created_at=_hours_ago(24 * 20),
        )
        if doc["parse_status"] != "parsed":
            raise RuntimeError(f"演示文档解析失败：{d['file']}：{doc['parse_error']}")
        conn.execute("UPDATE kb_documents SET publish_status = ? WHERE id = ?", (d["state"], doc["id"]))


def _seed_history(conn: sqlite3.Connection, data: dict[str, Any], users: dict[str, dict[str, Any]]) -> None:
    """按脚本回放历史会话，供看板趋势与日报样本使用。"""
    history, agent = data["history"], users["agent"]
    visitor = 0
    for day in sorted(history["days"], key=lambda d: -d["days_ago"]):
        for index, item in enumerate(day["items"]):
            name, rating, resolved = item.split(":")
            script = history["scripts"][name]
            visitor = visitor % VISITOR_COUNT + 1
            user = users[f"visitor{visitor:02d}"]
            clock = _at(day["days_ago"], 10 + index * 2, 5 + index * 7)
            cur = conn.execute(
                "INSERT INTO conversations(user_id, created_at, updated_at, handed_off, handoff_reason, last_agent_id) VALUES (?,?,?,?,?,?)",
                (user["id"], iso(clock), iso(clock), int("handoff" in script), script.get("handoff", ""), agent["id"] if "handoff" in script else None),
            )
            conv_id = int(cur.lastrowid or 0)
            for question, intent, answer in script["turns"]:
                conversations.add_message(conn, conv_id, "customer", question, created_at=iso(clock))
                conversations.add_message(conn, conv_id, "bot", answer, intent=intent, created_at=iso(clock + timedelta(seconds=2)))
                clock += timedelta(minutes=1)
            if "handoff" in script:
                conversations.add_message(conn, conv_id, "system", f"{agent['display_name']}已接入，接下来由人工客服为您服务。", intent="takeover", created_at=iso(clock))
                clock += timedelta(minutes=2)
                conversations.add_message(conn, conv_id, "agent", script["agent"], sender_name=agent["display_name"], created_at=iso(clock))
            clock += timedelta(minutes=3)
            conversations.add_message(conn, conv_id, "system", "会话已结束。", intent="closed", created_at=iso(clock))
            conn.execute(
                "UPDATE conversations SET state = 'closed', resolved = ?, rating = ?, ended_at = ? WHERE id = ?",
                (int(resolved) if resolved else None, int(rating) if rating else None, iso(clock), conv_id),
            )


def _seed_tickets(conn: sqlite3.Connection, data: dict[str, Any], users: dict[str, dict[str, Any]]) -> None:
    """两张已了结的历史工单，用来展示完整流转记录。"""
    agent = users["agent"]
    product = one(conn, "SELECT id, name, price_cents FROM products WHERE sku = 'ES-RUN-LITE'")
    assert product
    for index, t in enumerate(data["history"]["tickets"], start=1):
        user, order_id = users[f"visitor{index:02d}"], f"H{900 + index}"
        created = _at(t["days_ago"], 11, 20)
        conn.execute(
            "INSERT INTO orders(id, user_id, product_id, product_name, amount_cents, status, carrier, tracking_no, created_at, signed_at, updated_at) VALUES (?,?,?,?,?,'signed','模拟快递',?,?,?,?)",
            (order_id, user["id"], product["id"], product["name"], product["price_cents"], f"MN20260009{index:02d}", iso(created - timedelta(days=6)), iso(created - timedelta(days=2)), iso(created)),
        )
        cur = conn.execute(
            "INSERT INTO tickets(ticket_no, request_id, user_id, order_id, reason, policy_ref, status, close_reason, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (f"GD{created:%y%m%d}{index:04d}", f"REQ-SAMPLE-{index:02d}", user["id"], order_id, t["reason"], "《售后服务政策》V1.2",
             t["status"], t["note"] if t["status"] == "closed" else "", iso(created), iso(created + timedelta(hours=26))),
        )
        ticket_id = int(cur.lastrowid or 0)
        tickets.add_event(conn, ticket_id, "", "pending", user, "顾客确认提交换货申请", iso(created))
        tickets.add_event(conn, ticket_id, "pending", "processing", agent, "已联系顾客", iso(created + timedelta(hours=2)))
        tickets.add_event(conn, ticket_id, "processing", t["status"], agent, t["note"], iso(created + timedelta(hours=26)))


def _seed_reports(conn: sqlite3.Connection, data: dict[str, Any]) -> None:
    for days_ago in data["history"]["report_days_ago"]:
        day = today() - timedelta(days=days_ago)
        generated = iso(_at(days_ago - 1, 9, 0))
        reports.save(conn, day, reports.summarize(reports.daily_data(conn, day)), "seed", generated_at=generated)
        conn.execute(
            "INSERT INTO report_runs(report_date, source, success, started_at, duration_ms) VALUES (?, 'seed', 1, ?, 0)", (day.isoformat(), generated)
        )


def is_empty(conn: sqlite3.Connection) -> bool:
    return one(conn, "SELECT 1 AS x FROM users LIMIT 1") is None


def seed(conn: sqlite3.Connection) -> None:
    data = _baseline()
    with tx(conn):
        users = _seed_users(conn, data)
        _seed_catalog(conn, data, users)
        _seed_knowledge(conn, data)
        _seed_history(conn, data, users)
        _seed_tickets(conn, data, users)
        _seed_reports(conn, data)


def reset(conn: sqlite3.Connection) -> None:
    """清空业务数据并恢复基准。整个过程在一个事务内，失败则原数据不变。"""
    tables = [r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    conn.execute("PRAGMA foreign_keys = OFF")  # 该开关只能在事务外切换
    try:
        with tx(conn):
            for table in tables:
                conn.execute(f'DELETE FROM "{table}"')
            seed(conn)
            broken = conn.execute("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise RuntimeError(f"演示数据存在 {len(broken)} 处无效关联")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def ensure_ready() -> None:
    """服务启动时调用。已有数据则保留，重启不丢数据。"""
    conn = connect()
    try:
        init_schema(conn)
        if is_empty(conn):
            seed(conn)
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化或重置演示数据")
    parser.add_argument("--reset", action="store_true", help="清空现有数据并恢复基准")
    args = parser.parse_args()
    conn = connect()
    try:
        init_schema(conn)
        if args.reset:
            reset(conn)
            print("已恢复基准演示数据。")
        elif is_empty(conn):
            seed(conn)
            print("已写入演示数据。")
        else:
            print("数据库已有数据，未做改动。需要恢复基准请加 --reset。")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
