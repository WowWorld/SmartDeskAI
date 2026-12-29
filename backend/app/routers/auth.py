"""登录与会话。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, StringConstraints

from .. import __version__
from ..config import config
from ..db import one, tx
from ..deps import CUSTOMER_COOKIE, STAFF_COOKIE, Conn, cookie_for, session_user
from ..errors import AppError
from ..security import create_session, token_digest, verify_password
from ..services import agent_config

router = APIRouter(prefix="/api", tags=["公共"])

DEMO_ACCOUNTS = [
    {"username": "jia", "label": "顾客甲", "note": "订单 A101 运输中，A102 已签收", "role": "customer"},
    {"username": "yi", "label": "顾客乙", "note": "订单 B201，用于验证权限", "role": "customer"},
    {"username": "agent", "label": "客服小林", "note": "接管会话、处理工单", "role": "agent"},
    {"username": "admin", "label": "店长", "note": "商品、知识库、看板与日报", "role": "admin"},
]


class LoginBody(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class DemoLoginBody(BaseModel):
    username: str


def _sign_in(conn: Any, response: Response, user: dict[str, Any]) -> dict[str, Any]:
    with tx(conn):
        token = create_session(conn, user["id"])
    response.set_cookie(
        cookie_for(user["role"]), token, max_age=config.session_hours * 3600, httponly=True, samesite="strict", secure=config.cookie_secure, path="/"
    )
    return {k: user[k] for k in ("username", "display_name", "role")}


@router.get("/meta", summary="运行模式与版本")
def meta(conn: Conn) -> dict[str, Any]:
    offline = agent_config.load(conn)["mode"] == "offline"
    return {
        "version": __version__,
        "mode": "offline" if offline else "live",
        "mode_label": "模拟数据 / 离线演示" if offline else "模拟数据 / 真实 AI",
        "demo_accounts": DEMO_ACCOUNTS if offline else [],
        "store": "回声耳机店（虚构）",
    }


@router.get("/health", summary="健康检查")
def health(conn: Conn) -> dict[str, str]:
    one(conn, "SELECT 1 AS ok")
    return {"status": "ok"}


@router.get("/session", summary="当前登录状态")
def session(request: Request, conn: Conn) -> dict[str, Any]:
    pick = lambda u: {k: u[k] for k in ("username", "display_name", "role")} if u else None  # noqa: E731
    return {
        "customer": pick(session_user(conn, request.cookies.get(CUSTOMER_COOKIE))),
        "staff": pick(session_user(conn, request.cookies.get(STAFF_COOKIE))),
    }


@router.post("/login", summary="账号密码登录")
def login(body: LoginBody, response: Response, conn: Conn) -> dict[str, Any]:
    user = one(conn, "SELECT * FROM users WHERE username = ?", (body.username,))
    if not user or not verify_password(body.password, user["password_hash"]):
        raise AppError(401, "bad_credentials", "账号或密码不正确。")
    return _sign_in(conn, response, user)


@router.post("/demo-login", summary="离线演示模式一键切换角色")
def demo_login(body: DemoLoginBody, response: Response, conn: Conn) -> dict[str, Any]:
    if agent_config.load(conn)["mode"] != "offline":
        raise AppError(403, "demo_only", "一键登录只在离线演示模式可用，请使用账号密码登录。")
    if body.username not in {a["username"] for a in DEMO_ACCOUNTS}:
        raise AppError(404, "not_found", "没有这个演示账号。")
    user = one(conn, "SELECT * FROM users WHERE username = ?", (body.username,))
    assert user
    return _sign_in(conn, response, user)


@router.post("/logout/{side}", summary="退出登录", status_code=204)
def logout(side: str, request: Request, response: Response, conn: Conn) -> None:
    name = CUSTOMER_COOKIE if side == "customer" else STAFF_COOKIE
    if token := request.cookies.get(name):
        conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (token_digest(token),))
    response.delete_cookie(name, path="/")
