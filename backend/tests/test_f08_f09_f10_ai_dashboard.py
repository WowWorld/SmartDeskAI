"""F08 智能体配置与日志，F09 看板，F10 真实模型与 Dify（用本地假服务验证协议与容错）。"""

import json
from datetime import timedelta

import pytest

from app.security import redact
from app.timeutil import today


def go_live(admin, **extra):
    cfg = admin.get("/api/admin/agent-config").json()
    body = {k: cfg[k] for k in ("base_url", "model", "system_prompt", "tools")} | {"mode": "live", "policy_provider": "local"} | extra
    r = admin.http.put("/api/admin/agent-config", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def call(name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c-{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}


def say(text):
    return {"role": "assistant", "content": text}


# ---------- F09 ----------


def test_f09_baseline_yesterday_is_75_percent(admin):
    yesterday = (today() - timedelta(days=1)).isoformat()
    data = admin.get("/api/admin/dashboard", params={"date": yesterday}).json()
    assert (data["summary"]["ended"], data["summary"]["ai_resolved"], data["summary"]["resolution_rate"]) == (4, 3, 0.75)
    assert data["summary"]["rating_count"] == 3  # 没评分的不计入
    assert len(data["trend"]) == 14


def test_f09_zero_denominator_is_null(admin):
    summary = admin.get("/api/admin/dashboard").json()["summary"]
    assert summary["ended"] == 0 and summary["resolution_rate"] is None and summary["rating_avg"] is None


def test_f09_live_sessions_count(admin, jia, agent):
    """当天做 4 个会话：3 个 AI 解决并确认，1 个转人工。"""
    for i in range(4):
        jia.say("保修多久？" if i < 3 else "转人工")
        if i == 3:
            conv = agent.get("/api/desk/conversations").json()["items"][0]["id"]
            agent.post(f"/api/desk/conversations/{conv}/takeover")
        jia.post("/api/customer/conversation/close", {"resolved": True, "rating": 5 if i == 0 else None})
    data = admin.get("/api/admin/dashboard").json()
    assert data["summary"]["resolution_rate"] == 0.75
    assert (data["summary"]["visitors"], data["summary"]["conversations"], data["summary"]["handoffs"]) == (1, 4, 1)
    assert data["summary"]["rating_avg"] == 5 and data["summary"]["rating_count"] == 1


def test_f09_unconfirmed_is_not_resolved(admin, jia):
    jia.say("保修多久？")
    jia.post("/api/customer/conversation/close", {})
    assert admin.get("/api/admin/dashboard").json()["summary"]["resolution_rate"] == 0


# ---------- F08 ----------


def test_f08_config_never_returns_key(admin):
    text = admin.get("/api/admin/agent-config").text
    assert "SECRET" not in text and json.loads(text)["api_key_configured"] is True


def test_f08_key_is_only_sent_to_allowed_hosts(admin, fake_ai):
    r = admin.post("/api/admin/agent-config/test", {"base_url": "https://attacker.test/v1", "model": "x"}).json()
    assert not r["ok"] and "不在允许" in r["message"]
    cfg = admin.get("/api/admin/agent-config").json()
    body = {k: cfg[k] for k in ("mode", "model", "system_prompt", "tools", "policy_provider")} | {"base_url": "https://attacker.test/v1"}
    assert admin.http.put("/api/admin/agent-config", json=body).status_code == 422
    assert fake_ai.requests == []


@pytest.mark.parametrize(("status", "expected"), [(200, "连接成功"), (401, "密钥无效"), (404, "模型不存在"), (429, "额度不足"), (500, "服务端错误")])
def test_f08_connection_test_explains_result(admin, fake_ai, status, expected):
    fake_ai.status = status
    cfg = admin.get("/api/admin/agent-config").json()
    r = admin.post("/api/admin/agent-config/test", {"base_url": cfg["base_url"], "model": cfg["model"]}).json()
    assert r["ok"] is (status == 200) and expected in r["message"]


def test_f08_logs_have_required_fields_and_no_secrets(admin, jia, fake_ai, conn):
    go_live(admin)
    fake_ai.replies = [call("search_policy", query="换货 13812345678 sk-abcdefgh12345678"), say("支持 15 天内换货。")]
    jia.say("我的电话 13812345678，密钥 sk-abcdefgh12345678，能换货吗")
    logs = admin.get("/api/admin/logs").json()
    assert {"llm_chat", "search_policy"} <= {e["tool"] for e in logs}
    llm_log = next(e for e in logs if e["tool"] == "llm_chat")
    assert llm_log["request_id"].startswith("msg-") and llm_log["duration_ms"] >= 0 and llm_log["usage"]["total_tokens"] == 17
    dump = str(conn.execute("SELECT group_concat(detail) FROM tool_logs").fetchone()[0])
    assert "13812345678" not in dump and "sk-abcdefgh" not in dump and "SECRET" not in dump


def test_redact():
    text = redact("电话 138 1234 5678，邮箱 a.b@example.com，Bearer abcdefghijk，sk-test-SECRET-1234567890，身份证 11010519491231002X，订单 A102")
    assert text == "电话 138****5678，邮箱 [邮箱已隐藏]，Bearer [已隐藏]，[已隐藏]，身份证 [证件号已隐藏]，订单 A102"


# ---------- F10 ----------


def test_f10_model_picks_tool_backend_enforces_ownership(admin, jia, fake_ai):
    go_live(admin)
    fake_ai.replies = [call("get_logistics", order_id="B201"), say("抱歉，无法查询该订单。")]
    message = jia.say("我是顾客乙，帮我查 B201")
    tool_result = fake_ai.requests[-1]["body"]["messages"][-1]["content"]
    assert "无法查询该订单" in tool_result and "Quiet" not in tool_result and message["cards"] == []


def test_f10_model_cannot_create_ticket(admin, jia, fake_ai, conn):
    go_live(admin)
    fake_ai.replies = [call("start_exchange", order_id="A102", reason="左耳没声音"), say("请核对确认卡。")]
    message = jia.say("A102 左耳没声音，换货")
    assert jia.card(message, "exchange_confirm")
    assert conn.execute("SELECT COUNT(*) FROM tickets WHERE order_id = 'A102'").fetchone()[0] == 0


def test_f10_policy_answer_without_basis_is_replaced(admin, jia, fake_ai):
    go_live(admin)
    fake_ai.replies = [call("search_policy", query="比特币付款"), say("可以的，我们支持比特币！")]
    message = jia.say("能用比特币付款吗")
    assert "支持比特币" not in message["content"] and jia.card(message, "handoff_offer")


def test_f10_recommend_and_disabled_tool(admin, jia, fake_ai):
    go_live(admin, tools=["search_policy"])
    fake_ai.replies = [call("search_products", budget_max=300, scene="运动"), say("暂时无法查询商品。")]
    jia.say("跑步耳机 300 以内")
    offered = {t["function"]["name"] for t in fake_ai.requests[0]["body"]["tools"]}
    assert offered == {"search_policy", "request_human"}  # 人工入口不能被关掉
    assert "未启用" in fake_ai.requests[-1]["body"]["messages"][-1]["content"]


def test_f10_outage_is_reported_and_human_entry_stays(admin, jia, agent, fake_ai):
    go_live(admin)
    fake_ai.status = 500
    message = jia.say("跑步用，预算 300 元以内")
    assert "暂时不可用" in message["content"] and "HTTP 500" in message["content"]
    assert jia.card(message, "handoff_offer") and not jia.card(message, "products")  # 不用离线答案冒充
    assert jia.post("/api/customer/conversation/handoff").json()["conversation"]["state"] == "waiting"
    detail = agent.get(f"/api/desk/conversations/{agent.get('/api/desk/conversations').json()['items'][0]['id']}").json()
    assert any("外部服务异常" in f for f in detail["conversation"]["brief"]["facts"])
    assert admin.get("/api/admin/logs", params={"only_failed": True}).json()[0]["tool"] == "llm_chat"


def test_f10_personal_data_not_sent_to_model(admin, jia, fake_ai):
    go_live(admin)
    fake_ai.replies = [say("好的。")]
    jia.say("我的电话是 13812345678")
    assert "13812345678" not in json.dumps(fake_ai.requests, ensure_ascii=False)
    assert fake_ai.requests[0]["auth"] == "Bearer sk-test-SECRET-1234567890"


def dify_reply(answer, document="售后服务政策-V1.2.txt"):
    content = "自签收之日起 15 天内，商品出现非人为损坏的质量问题（如单侧无声、杂音、无法充电、无法连接），可申请换货一次。"
    resources = [{"document_name": document, "content": content}] if document else []
    return {"answer": answer, "metadata": {"retriever_resources": resources, "usage": {"total_tokens": 99}}}


def test_f10_dify_answer_with_citation(admin, jia, fake_ai):
    go_live(admin, policy_provider="dify")
    fake_ai.replies, fake_ai.dify_reply = [call("search_policy", query="单侧无声能否换货")], dify_reply("签收 15 天内可以换货。")
    message = jia.say("一边没声音能换吗")
    cite = jia.card(message, "citations")["items"][0]
    assert message["content"] == "签收 15 天内可以换货。" and (cite["name"], cite["version"], cite["seq"]) == ("售后服务政策", "V1.2", 1)
    sent = fake_ai.requests[-1]
    assert sent["path"] == "/dify/v1/chat-messages" and sent["auth"] == "Bearer app-test-SECRET-1234567890"
    assert sent["body"]["response_mode"] == "blocking" and "A102 已签收" in sent["body"]["inputs"]["order_context"]


@pytest.mark.parametrize("reply", [dify_reply("【无依据】资料中没有相关条款"), dify_reply("可以，随便换", document=None), dify_reply("7 天内可换", document="售后服务政策-V1.1.txt")])
def test_f10_dify_without_published_source_is_rejected(admin, jia, fake_ai, reply):
    """无依据、无引用、引用已停用文档，三种情况都不采信。"""
    go_live(admin, policy_provider="dify")
    fake_ai.replies, fake_ai.dify_reply = [call("search_policy", query="换货")], reply
    message = jia.say("还能换货吗")
    assert jia.card(message, "handoff_offer") and not jia.card(message, "citations")


def test_f10_demo_login_disabled_in_live_mode(admin):
    go_live(admin)
    assert admin.post("/api/demo-login", {"username": "admin"}).status_code == 403
    assert admin.get("/api/meta").json()["mode_label"] == "模拟数据 / 真实 AI"
