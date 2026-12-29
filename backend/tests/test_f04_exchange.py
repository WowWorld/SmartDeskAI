"""F04 换货工单：取消、双击确认、超时重试、冲突。"""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db import many, one


def apply(client, order="A102", reason="左耳没有声音"):
    message = client.say(f"{order} 申请换货，原因：{reason}", {"type": "start_exchange", "order_id": order, "reason": reason})
    return client.card(message, "exchange_confirm"), message


def tickets_of(conn, order="A102"):
    return many(conn, "SELECT * FROM tickets WHERE order_id = ?", (order,))


def url(card, tail=""):
    return f"/api/customer/exchange-requests/{card['request_id']}{tail}"


def test_f04_cancel_then_reapply_and_double_confirm(jia, admin, conn):
    first, _ = apply(jia)
    assert first["signed_days"] == 6 and first["exchange_days"] == 15 and "V1.2" in first["policy_ref"]
    assert jia.post(url(first, "/cancel")).json()["status"] == "canceled"
    assert tickets_of(conn) == []
    assert jia.post(url(first, "/confirm")).status_code == 409  # 取消后旧卡片不能再确认

    second, _ = apply(jia)
    a, b = jia.post(url(second, "/confirm")).json(), jia.post(url(second, "/confirm")).json()
    assert a["ticket_no"] == b["ticket_no"] and not a["duplicate"] and b["duplicate"]
    rows = admin.get("/api/admin/tickets", params={"q": "A102"}).json()
    assert [t["ticket_no"] for t in rows] == [a["ticket_no"]]


def test_f04_concurrent_confirm_creates_one_ticket(jia, conn):
    card, _ = apply(jia)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: jia.post(url(card, "/confirm")), range(8)))
    assert {r.status_code for r in results} == {200}
    assert len({r.json()["ticket_no"] for r in results}) == 1
    assert len(tickets_of(conn)) == 1
    assert sum(not r.json()["duplicate"] for r in results) == 1


def test_f04_timeout_after_write_is_found_by_lookup(jia, admin, conn):
    admin.http.put("/api/admin/faults", json={"ticket_submit": "after_write"})
    card, _ = apply(jia)
    timeout = jia.post(url(card, "/confirm"))
    assert timeout.status_code == 504 and timeout.json()["request_id"] == card["request_id"]
    found = jia.get(url(card)).json()
    assert found["status"] == "submitted" and found["ticket_no"]
    assert jia.post(url(card, "/confirm")).json()["ticket_no"] == found["ticket_no"]
    assert len(tickets_of(conn)) == 1


def test_f04_timeout_before_write_blocks_duplicates_until_verified(jia, admin, conn):
    admin.http.put("/api/admin/faults", json={"ticket_submit": "before_write"})
    card, _ = apply(jia)
    assert jia.post(url(card, "/confirm")).status_code == 504
    assert jia.get(url(card)).json()["status"] == "processing"
    blocked, message = apply(jia)
    assert blocked is None and "等待核实" in message["content"]
    assert jia.post(url(card, "/cancel")).status_code == 409
    assert tickets_of(conn) == []
    assert jia.post(url(card, "/confirm")).json()["status"] == "submitted"  # 用原编号重试
    assert len(tickets_of(conn)) == 1


def test_f04_open_ticket_returns_original(jia, conn):
    card, _ = apply(jia)
    no = jia.post(url(card, "/confirm")).json()["ticket_no"]
    again, message = apply(jia)
    assert again is None and no in message["content"] and jia.card(message, "ticket")["ticket_no"] == no
    assert len(tickets_of(conn)) == 1


def test_f04_two_cards_only_latest_is_valid(jia, conn):
    old, _ = apply(jia)
    new, _ = apply(jia, reason="右耳有杂音")
    assert jia.post(url(old, "/confirm")).status_code == 409
    assert jia.post(url(new, "/confirm")).status_code == 200
    assert len(tickets_of(conn)) == 1


def test_f04_order_change_before_confirm_goes_to_human(jia, admin, conn):
    card, _ = apply(jia)
    admin.http.patch("/api/admin/orders/A102", json={"status": "shipping"})
    r = jia.post(url(card, "/confirm"))
    assert r.status_code == 409 and r.json()["code"] == "conflict"
    assert tickets_of(conn) == []
    conv = jia.get("/api/customer/conversation").json()["conversation"]
    assert conv["state"] == "waiting" and "状态在确认前发生了变化" in conv["handoff_reason"]


def test_f04_policy_disabled_before_confirm_goes_to_human(jia, admin, conn):
    card, _ = apply(jia)
    policy = next(d for d in admin.get("/api/admin/documents").json() if d["in_effect"] and d["doc_type"] == "after_sales")
    admin.post(f"/api/admin/documents/{policy['id']}/disable")
    assert jia.post(url(card, "/confirm")).json()["code"] == "conflict"
    assert tickets_of(conn) == []


@pytest.mark.parametrize(("order", "expected"), [("A101", "签收后才能申请")])
def test_f04_unsigned_order_is_rejected(jia, order, expected):
    card, message = apply(jia, order)
    assert card is None and expected in message["content"]


def test_f04_overdue_and_human_damage_need_judgement(jia, conn):
    card, message = apply(jia, reason="不小心摔了一下，左耳没声音")
    assert card is None and "人工" in message["content"] and jia.card(message, "handoff_offer")
    conn.execute("UPDATE orders SET signed_at = '2020-01-01T00:00:00Z' WHERE id = 'A102'")
    card, message = apply(jia)
    assert card is None and "超出 15 天" in message["content"] and jia.card(message, "handoff_offer")


def test_f04_expired_card(jia, conn):
    card, _ = apply(jia)
    conn.execute("UPDATE exchange_requests SET expires_at = '2020-01-01T00:00:00Z'")
    assert jia.post(url(card, "/confirm")).json()["code"] == "expired"
    assert tickets_of(conn) == []


def test_f04_request_belongs_to_owner(jia, yi):
    card, _ = apply(jia)
    for tail, method in (("", yi.get), ("/confirm", yi.post), ("/cancel", yi.post)):
        assert method(url(card, tail)).status_code == 404


def test_f04_by_typing_only(jia, conn):
    """不点按钮，全程打字也能走通。"""
    ask = jia.say("我要申请换货")
    assert jia.card(ask, "exchange_form")["order_id"] == "A102"
    card = jia.card(jia.say("左耳没有声音"), "exchange_confirm")
    assert card["reason"] == "左耳没有声音"
    direct = jia.card(jia.say("A102 右耳有杂音，申请换货"), "exchange_confirm")
    assert direct["reason"] == "右耳有杂音"
    assert one(conn, "SELECT COUNT(*) AS n FROM tickets WHERE order_id = 'A102'")["n"] == 0
