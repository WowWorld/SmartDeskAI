"""测试环境：临时数据库、故障不真正等待、本地假模型与假 Dify（仅验证协议与容错，不代表真实联调）。"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


class FakeAI(BaseHTTPRequestHandler):
    """replies 里依次放模型响应；status 非 200 时直接返回该状态码。"""

    replies: list[dict] = []
    dify_reply: dict = {}
    status = 200
    requests: list[dict] = []

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeAI.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if FakeAI.status != 200:
            payload = {"error": "fake"}
        elif self.path.endswith("/chat-messages"):
            payload = FakeAI.dify_reply
        else:
            message = FakeAI.replies.pop(0) if FakeAI.replies else {"role": "assistant", "content": "连接成功"}
            payload = {"choices": [{"message": message}], "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17}}
        data = json.dumps(payload).encode()
        self.send_response(FakeAI.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: object) -> None:
        pass


_server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAI)
threading.Thread(target=_server.serve_forever, daemon=True).start()
_port = _server.server_port
_tmp = tempfile.mkdtemp(prefix="smartdesk-test-")

os.environ.update(
    {
        "DB_PATH": str(Path(_tmp) / "test.db"),
        "STATIC_DIR": str(Path(_tmp) / "no-static"),
        "APP_MODE": "offline",
        "FAULT_DELAY": "0",
        "DEMO_PASSWORD": "test-password",
        "INTEGRATION_TOKEN": "integration-token-for-test",
        "LLM_BASE_URL": f"http://127.0.0.1:{_port}/v1",
        "LLM_API_KEY": "sk-test-SECRET-1234567890",
        "LLM_MODEL": "fake-model",
        "LLM_ALLOWED_HOSTS": "",
        "LLM_TIMEOUT": "3",
        "DIFY_BASE_URL": f"http://127.0.0.1:{_port}/dify/v1",
        "DIFY_API_KEY": "app-test-SECRET-1234567890",
    }
)

from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.db import connect, init_schema  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def conn():
    c = connect()
    init_schema(c)
    seed.reset(c)
    FakeAI.replies, FakeAI.dify_reply, FakeAI.status, FakeAI.requests = [], {}, 200, []
    yield c
    c.close()


class Client:
    """已登录的客户端，附带常用操作。"""

    def __init__(self, username: str) -> None:
        self.http = TestClient(app)
        r = self.http.post("/api/login", json={"username": username, "password": "test-password"})
        assert r.status_code == 200, r.text
        self.n = 0

    def get(self, url: str, **kw):
        return self.http.get(url, **kw)

    def post(self, url: str, body: dict | None = None, **kw):
        return self.http.post(url, json=body or {}, **kw)

    def say(self, text: str, action: dict | None = None) -> dict:
        """发一条消息，返回机器人最后一条回复（没有回复时返回空字典）。"""
        self.n += 1
        before = self.get("/api/customer/conversation").json()["messages"]
        last = before[-1]["id"] if before else 0
        r = self.post("/api/customer/messages", {"content": text, "client_msg_id": f"test-msg-{self.n:04d}", "action": action})
        assert r.status_code == 200, r.text
        bots = [m for m in r.json()["messages"] if m["sender"] == "bot" and m["id"] > last]
        return bots[-1] if bots else {}

    def card(self, message: dict, kind: str) -> dict | None:
        return next((c for c in message["cards"] if c["type"] == kind), None)


@pytest.fixture
def jia() -> Client:
    return Client("jia")


@pytest.fixture
def yi() -> Client:
    return Client("yi")


@pytest.fixture
def agent() -> Client:
    return Client("agent")


@pytest.fixture
def agent2() -> Client:
    return Client("agent2")


@pytest.fixture
def admin() -> Client:
    return Client("admin")


@pytest.fixture
def fake_ai() -> type[FakeAI]:
    return FakeAI
