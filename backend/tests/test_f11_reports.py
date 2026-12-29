"""F11 日报：脱敏、统计一致、同日唯一、失败可查可重跑，以及 n8n 脚本与后端结果一致。"""

import json
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import reports
from app.timeutil import day_range, today

HEADERS = {"Authorization": "Bearer integration-token-for-test"}
AGGREGATE = Path(__file__).resolve().parents[2] / "workflows" / "n8n" / "aggregate.js"


@pytest.fixture
def yesterday():
    return today() - timedelta(days=1)


def test_beijing_day_boundaries():
    assert day_range(date(2026, 3, 1)) == ("2026-02-28T16:00:00Z", "2026-03-01T16:00:00Z")


def test_f11_two_runs_keep_one_report(admin, conn, yesterday):
    first, second = (admin.post("/api/admin/reports/run", {"date": yesterday.isoformat()}).json() for _ in range(2))
    assert first["content"] == second["content"] and (first["revision"], second["revision"]) == (1, 2)
    assert conn.execute("SELECT COUNT(*) FROM daily_reports WHERE report_date = ?", (yesterday.isoformat(),)).fetchone()[0] == 1


def test_f11_content_matches_previous_day_and_is_masked(admin, yesterday):
    content = admin.post("/api/admin/reports/run").json()["content"]
    summary = admin.get("/api/admin/dashboard", params={"date": yesterday.isoformat()}).json()["summary"]
    assert content["date"] == yesterday.isoformat() and all(content["stats"][k] == summary[k] for k in content["stats"])
    assert "13800000099" not in json.dumps(content) and "138****0099" in json.dumps(content)
    complaint = content["complaints"][0]
    detail = admin.get(f"/api/admin/conversations/{complaint['conversation_id']}")  # 可追查到脱敏会话
    assert detail.status_code == 200 and "13800000099" not in detail.text and "顾客 #" in detail.text


def test_f11_failure_is_recorded_then_rerun(admin):
    admin.http.put("/api/admin/faults", json={"report": True})
    failed = admin.post("/api/admin/reports/run")
    assert failed.status_code == 503
    runs = admin.get("/api/admin/reports").json()["runs"]
    assert not runs[0]["success"] and "模拟故障" in runs[0]["error"]
    assert admin.post("/api/admin/reports/run").status_code == 200
    assert admin.get("/api/admin/reports").json()["runs"][0]["success"] == 1


def test_f11_cannot_report_today(admin):
    assert admin.post("/api/admin/reports/run", {"date": today().isoformat()}).status_code == 422


def test_f11_integration_api(admin, conn, yesterday):
    http = TestClient(app, headers=HEADERS)
    data = http.get("/api/integrations/daily-data").json()
    assert data["date"] == yesterday.isoformat() and "13800000099" not in json.dumps(data)
    body = reports.summarize(data)
    assert http.post("/api/integrations/daily-report", json=body).json()["revision"] == 1
    assert http.post("/api/integrations/daily-report", json=body).json()["revision"] == 2
    body["stats"]["ended"] = 99
    assert http.post("/api/integrations/daily-report", json=body).json()["code"] == "stats_mismatch"
    assert http.post("/api/integrations/report-failure", json={"date": yesterday.isoformat(), "error": "连接超时 Bearer abcdefgh1234"}).status_code == 204
    run = admin.get("/api/admin/reports").json()["runs"][0]
    assert run["error"] == "连接超时 Bearer [已隐藏]" and run["source"] == "n8n"
    assert TestClient(app, headers={"Authorization": "Bearer wrong"}).get("/api/integrations/daily-data").status_code == 401


@pytest.mark.skipif(not shutil.which("node"), reason="需要 Node.js")
@pytest.mark.parametrize("days_ago", range(1, 14))
def test_f11_n8n_script_equals_backend(conn, days_ago):
    data = reports.daily_data(conn, today() - timedelta(days=days_ago))
    script = f"const data = {json.dumps(data, ensure_ascii=False)};\n{AGGREGATE.read_text(encoding='utf-8')}\nconsole.log(JSON.stringify(summarize(data)));"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    assert json.loads(out) == json.loads(json.dumps(reports.summarize(data)))
