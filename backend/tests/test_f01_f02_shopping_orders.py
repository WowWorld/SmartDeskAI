"""F01 商品推荐，F02 查单物流。"""

import pytest

from app.services.products import parse_budget


def names(client, message):
    card = client.card(message, "products")
    return [p["name"] for p in card["items"]] if card else []


def test_f01_budget_then_followup_keeps_budget(jia):
    first = jia.say("跑步用，预算 300 元以内。")
    assert [(p["name"], p["price_cents"]) for p in jia.card(first, "products")["items"]] == [("回声 Run Lite", 19900), ("回声 Run Pro", 25900)]
    second = jia.say("哪款便宜？")
    assert names(jia, second) == ["回声 Run Lite"]
    assert "199 元" in second["content"] and "300 元以内" in second["content"]


def test_f01_off_shelf_takes_effect_immediately(jia, admin):
    jia.say("跑步用，预算 300 元以内")
    lite = next(p for p in admin.get("/api/admin/products").json() if p["name"] == "回声 Run Lite")
    assert admin.http.patch(f"/api/admin/products/{lite['id']}", json={"on_sale": False}).status_code == 200
    assert names(jia, jia.say("哪款便宜？")) == ["回声 Run Pro"]
    assert "回声 Run Lite" not in jia.say("跑步用，预算 300 元以内")["content"]


def test_f01_out_of_stock_and_price_change(jia, admin):
    products = {p["name"]: p["id"] for p in admin.get("/api/admin/products").json()}
    assert "回声 Run Mini" not in jia.say("运动耳机推荐，300 以内")["content"]  # 缺货
    admin.http.patch(f"/api/admin/products/{products['回声 Run Lite']}", json={"stock": 0})
    admin.http.patch(f"/api/admin/products/{products['回声 Run Pro']}", json={"price_cents": 31900})
    assert "没有找到" in jia.say("跑步用，预算 300 元以内")["content"]


def test_f01_no_match_suggests_relaxing(jia):
    message = jia.say("跑步用，预算 100 元以内")
    assert names(jia, message) == []
    assert "放宽预算" in message["content"] and "199 元起" in message["content"]


def test_f01_new_budget_replaces_old_and_keeps_scene(jia):
    jia.say("跑步用，预算 300 元以内")
    message = jia.say("预算加到 500 以内呢")
    assert names(jia, message) == ["回声 Run Lite", "回声 Run Pro", "回声 Run Air"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("预算300元以内", {"max": 30000}),
        ("不超过 250 块", {"max": 25000}),
        ("三百以内", {"max": 30000}),
        ("一百五以下", {"max": 15000}),
        ("两百五十元以内", {"max": 25000}),
        ("200-300 元", {"min": 20000, "max": 30000}),
        ("200到300", {"min": 20000, "max": 30000}),
        ("300 左右", {"min": 24000, "max": 36000}),
        ("500 以上", {"min": 50000}),
        ("预算是 300", {"max": 30000}),
        ("跑步用", {}),
        ("A102 签收 7 天了", {}),
    ],
)
def test_f01_budget_parsing(text, expected):
    assert parse_budget(text) == expected


def test_f02_lists_own_orders_then_shows_logistics(jia):
    message = jia.say("我的耳机到哪了？")
    assert {o["id"] for o in jia.card(message, "order_picker")["orders"]} == {"A101", "A102"}
    detail = jia.say("A101")
    order = jia.card(detail, "logistics")["order"]
    assert order["status_label"] == "运输中" and order["updated_at"]
    assert order["events"][0]["description"] == "已离开上海转运中心，正发往浦东营业点"
    assert "已离开上海转运中心" in detail["content"]


def test_f02_single_order_is_shown_directly(yi):
    assert yi.card(yi.say("我的耳机到哪了？"), "logistics")["order"]["id"] == "B201"


@pytest.mark.parametrize("client_name", ["jia", "yi"])
def test_f02_other_customers_order_is_never_revealed(client_name, request):
    """他人订单与不存在的订单，页面与接口的返回必须完全一样。"""
    client = request.getfixturevalue(client_name)
    foreign = "B201" if client_name == "jia" else "A101"
    denied, missing = client.get(f"/api/customer/orders/{foreign}"), client.get("/api/customer/orders/Z999")
    assert denied.status_code == missing.status_code == 404
    assert denied.json() == missing.json()

    chat_denied, chat_missing = client.say(f"查一下 {foreign}"), client.say("查一下 Z999")
    assert chat_denied["content"] == chat_missing["content"] and chat_denied["cards"] == []
    by_button = client.say(f"查询订单 {foreign}", {"type": "view_order", "order_id": foreign})
    assert by_button["content"] == chat_denied["content"]
    exchange = client.say(f"{foreign} 左耳没声音，申请换货")
    assert exchange["content"] == chat_denied["content"] and exchange["cards"] == []


def test_f02_denied_order_not_leaked_to_agent_brief(jia, agent):
    jia.say("查一下 B201")
    jia.say("转人工")
    conv = agent.get("/api/desk/conversations").json()["items"][0]
    detail = agent.get(f"/api/desk/conversations/{conv['id']}").json()
    assert "Quiet Buds" not in str(detail)


def test_f02_logistics_failure_offers_human(jia, admin):
    admin.http.put("/api/admin/faults", json={"order_query": True})
    message = jia.say("查询 A101")
    assert "暂时查不到" in message["content"] and jia.card(message, "handoff_offer")
    assert jia.card(jia.say("查询 A101"), "logistics")  # 一次性故障，重试恢复
