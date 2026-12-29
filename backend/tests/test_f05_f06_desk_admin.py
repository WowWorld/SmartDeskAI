"""F05 人工接管，F06 业务管理，工单流转，角色权限。"""

import pytest

from .test_f04_exchange import apply, url


def waiting(agent):
    return agent.get("/api/desk/conversations").json()["items"]


def test_f05_takeover_pauses_bot_and_return_resumes(jia, agent):
    jia.say("我的耳机到哪了？")
    jia.say("A101")
    jia.say("帮我转人工")
    item = waiting(agent)[0]
    assert item["customer_name"] == "顾客甲" and item["handoff_reason"] == "顾客要求人工服务"
    assert jia.say("在吗") == {}  # 排队中机器人不插话

    detail = agent.post(f"/api/desk/conversations/{item['id']}/takeover").json()
    assert detail["conversation"]["state"] == "human" and {o["id"] for o in detail["orders"]} == {"A101", "A102"}
    assert detail["conversation"]["brief"]["question"] == "帮我转人工"
    assert any("A101" in f for f in detail["conversation"]["brief"]["facts"])
    assert [m["content"] for m in detail["messages"] if m["sender"] == "customer"][:2] == ["我的耳机到哪了？", "A101"]

    assert jia.say("跑步用，预算 300 元以内") == {}  # 接管后机器人停止回复
    agent.post(f"/api/desk/conversations/{item['id']}/reply", {"content": "您好，我来帮您。"})
    last = jia.get("/api/customer/conversation").json()["messages"][-1]
    assert (last["sender"], last["sender_name"], last["content"]) == ("agent", "客服小林", "您好，我来帮您。")

    agent.post(f"/api/desk/conversations/{item['id']}/return")
    assert jia.card(jia.say("跑步用，预算 300 元以内"), "products")  # 归还后恢复


def test_f05_only_one_agent_can_take_over(jia, agent, agent2):
    jia.say("转人工")
    conv = waiting(agent)[0]["id"]
    assert agent.post(f"/api/desk/conversations/{conv}/takeover").status_code == 200
    assert agent2.post(f"/api/desk/conversations/{conv}/takeover").status_code == 403
    assert agent2.get(f"/api/desk/conversations/{conv}").status_code == 403
    assert agent2.post(f"/api/desk/conversations/{conv}/reply", {"content": "插话"}).status_code == 403
    assert waiting(agent2) == []


def test_f05_agent_cannot_open_ordinary_conversation(jia, agent):
    jia.say("你好")
    conv = jia.get("/api/customer/conversation").json()["conversation"]["id"]
    assert agent.get(f"/api/desk/conversations/{conv}").status_code == 403


def test_f05_cancel_queue(jia):
    jia.say("转人工")
    assert jia.post("/api/customer/conversation/cancel-handoff").json()["conversation"]["state"] == "bot"
    assert jia.say("不用转人工了，我的耳机到哪了？")["intent"] == "logistics"


def test_f05_complaint_goes_to_human(jia, agent):
    jia.say("太慢了我要投诉")
    assert waiting(agent)[0]["handoff_reason"] == "顾客投诉"


def test_f05_handoff_button_without_any_message(jia, agent):
    assert jia.post("/api/customer/conversation/handoff").json()["conversation"]["state"] == "waiting"
    assert len(waiting(agent)) == 1


def test_f05_repeated_message_is_processed_once(jia):
    body = {"content": "你好", "client_msg_id": "same-id-0001"}
    jia.post("/api/customer/messages", body)
    assert len(jia.post("/api/customer/messages", body).json()["messages"]) == 2


def test_ticket_flow_syncs_to_customer(jia, agent):
    card, _ = apply(jia)
    no = jia.post(url(card, "/confirm")).json()["ticket_no"]
    path = f"/api/desk/tickets/{no}/transition"
    assert agent.post(path, {"to": "done"}).status_code == 409  # 不能跳过处理中
    assert agent.post(path, {"to": "processing", "note": "已联系顾客"}).json()["status"] == "processing"
    state = jia.get("/api/customer/conversation").json()
    assert state["tickets"][no]["status_label"] == "处理中" and "处理中" in state["messages"][-1]["content"]
    done = agent.post(path, {"to": "done", "note": "新品已寄出"}).json()
    assert [(e["to_status"], e["operator_name"]) for e in done["events"]] == [("pending", "顾客甲"), ("processing", "客服小林"), ("done", "客服小林")]
    assert all(e["created_at"] for e in done["events"])
    assert "已完成" in jia.say("我的工单进度怎么样了")["content"]
    again, message = apply(jia)  # 政策写明可换货一次
    assert again is None and "人工核实" in message["content"]


def test_ticket_close_requires_reason(jia, agent):
    card, _ = apply(jia)
    no = jia.post(url(card, "/confirm")).json()["ticket_no"]
    path = f"/api/desk/tickets/{no}/transition"
    assert agent.post(path, {"to": "closed"}).status_code == 422
    assert agent.post(path, {"to": "closed", "note": "顾客自行解决"}).json()["close_reason"] == "顾客自行解决"
    assert apply(jia)[0]  # 关闭后可以重新申请


def test_f06_product_crud_and_validation(admin):
    body = {"sku": "es-new", "name": "回声 New", "form": "入耳", "scenes": ["运动"], "price_cents": 15900, "stock": 3}
    created = admin.post("/api/admin/products", body)
    assert created.status_code == 201 and created.json()["sku"] == "ES-NEW"
    assert admin.post("/api/admin/products", body).status_code == 409
    path = f"/api/admin/products/{created.json()['id']}"
    assert admin.http.patch(path, json={"price_cents": 0}).status_code == 422
    assert admin.http.patch(path, json={"stock": -1}).status_code == 422
    updated = admin.http.patch(path, json={"price_cents": 16900, "stock": 0, "on_sale": False}).json()
    assert (updated["price_cents"], updated["stock"], updated["on_sale"]) == (16900, 0, False)


def test_f06_order_search(admin):
    ids = lambda **p: {o["id"] for o in admin.get("/api/admin/orders", params=p).json()}  # noqa: E731
    assert ids(q="a10") == {"A101", "A102"}
    assert ids(status="shipping") == {"A101", "B201"}
    assert ids(q="A", status="signed") == {"A102"}
    assert ids(q="' OR 1=1 --") == set()


@pytest.mark.parametrize(
    ("who", "method", "path", "expected"),
    [
        ("jia", "GET", "/api/desk/conversations", 401),
        ("jia", "GET", "/api/admin/agent-config", 401),
        ("jia", "POST", "/api/admin/reset", 401),
        ("agent", "GET", "/api/admin/agent-config", 403),
        ("agent", "PUT", "/api/admin/agent-config", 403),
        ("agent", "GET", "/api/admin/logs", 403),
        ("agent", "GET", "/api/customer/orders", 401),
        ("admin", "GET", "/api/desk/conversations", 403),
        ("admin", "GET", "/api/integrations/daily-data", 401),
    ],
)
def test_role_boundaries(who, method, path, expected, request):
    assert request.getfixturevalue(who).http.request(method, path, json={}).status_code == expected


def test_every_protected_route_rejects_anonymous():
    """逐条检查路由，防止新增接口时漏加鉴权。"""
    from fastapi.testclient import TestClient

    from app.main import app

    http = TestClient(app)
    paths = app.openapi()["paths"]
    checked = 0
    for path, methods in paths.items():
        if not path.startswith(("/api/customer", "/api/desk", "/api/admin", "/api/integrations")):
            continue
        for method in methods:
            r = http.request(method.upper(), path.replace("{", "").replace("}", ""), json={})
            assert r.status_code == 401, f"{method} {path} → {r.status_code}"
            checked += 1
    assert checked > 35


def test_reset_needs_confirmation_and_restores_baseline(admin, jia, conn):
    card, _ = apply(jia)
    jia.post(url(card, "/confirm"))
    assert admin.post("/api/admin/reset", {"confirm": "确定"}).status_code == 422
    assert admin.post("/api/admin/reset", {"confirm": "重置"}).status_code == 200
    assert conn.execute("SELECT COUNT(*) FROM tickets WHERE order_id = 'A102'").fetchone()[0] == 0
    assert jia.get("/api/customer/orders").status_code == 401  # 旧登录全部失效


def test_restart_keeps_data(jia, conn):
    from app.seed import ensure_ready

    card, _ = apply(jia)
    no = jia.post(url(card, "/confirm")).json()["ticket_no"]
    ensure_ready()
    assert conn.execute("SELECT COUNT(*) FROM tickets WHERE ticket_no = ?", (no,)).fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM users WHERE username = 'jia'").fetchone()[0] == 1
