"""鉴权依赖。顾客端与员工端使用各自的 Cookie，同一浏览器可同时打开两端演示。"""

from __future__ import annotations

import hmac
import sqlite3
from typing import Annotated, Any

from fastapi import Depends, Header, Request

from .config import config
from .db import get_conn, one
from .errors import AppError
from .security import token_digest
from .timeutil import now_iso

CUSTOMER_COOKIE = "sd_customer"
STAFF_COOKIE = "sd_staff"

Conn = Annotated[sqlite3.Connection, Depends(get_conn)]
User = dict[str, Any]


def cookie_for(role: str) -> str:
    return CUSTOMER_COOKIE if role == "customer" else STAFF_COOKIE


def session_user(conn: sqlite3.Connection, token: str | None) -> User | None:
    if not token:
        return None
    return one(
        conn,
        "SELECT u.id, u.username, u.display_name, u.role FROM auth_sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?",
        (token_digest(token), now_iso()),
    )


def _require(role: str):
    def dependency(request: Request, conn: Conn) -> User:
        user = session_user(conn, request.cookies.get(cookie_for(role)))
        if not user:
            raise AppError(401, "login_required", "登录已失效，请重新登录。")
        if user["role"] != role:
            raise AppError(403, "forbidden", "当前账号没有此操作的权限。")
        return user

    return dependency


Customer = Annotated[User, Depends(_require("customer"))]
Agent = Annotated[User, Depends(_require("agent"))]
Admin = Annotated[User, Depends(_require("admin"))]


def require_integration(authorization: Annotated[str, Header()] = "") -> None:
    if not config.integration_token:
        raise AppError(503, "integration_disabled", "未设置 INTEGRATION_TOKEN，集成接口未启用。")
    expected = f"Bearer {config.integration_token}"
    if not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise AppError(401, "bad_token", "集成令牌不正确。")
