"""顾客端接口。身份只取自服务端会话，请求里不接受任何用户编号。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from ..db import tx
from ..deps import Conn, Customer
from ..errors import AppError
from ..services import aftersales, bot, conversations, orders, tickets

router = APIRouter(prefix="/api/customer", tags=["顾客端"])

OrderId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]


class Action(BaseModel):
    type: Literal["view_order", "start_exchange"]
    order_id: OrderId
    reason: Annotated[str, StringConstraints(max_length=300)] = ""


class MessageBody(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    client_msg_id: Annotated[str, StringConstraints(min_length=8, max_length=64)]
    action: Action | None = None


class HandoffBody(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    needs: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class CloseBody(BaseModel):
    resolved: bool | None = None
    rating: Annotated[int, Field(ge=1, le=5)] | None = None


def _state(conn: Any, user_id: int, after: int = 0) -> dict[str, Any]:
    conv = conversations.active_for(conn, user_id)
    if not conv:
        return {"conversation": None, "messages": [], "tickets": {t["ticket_no"]: t for t in tickets.for_user(conn, user_id)}, "requests": {}}
    return {
        "conversation": conversations.public(conn, conv),
        "messages": conversations.messages(conn, conv["id"], after),
        **conversations.live_cards(conn, conv),
    }


def _active(conn: Any, user_id: int) -> dict[str, Any]:
    conv = conversations.active_for(conn, user_id)
    if not conv:
        raise AppError(409, "no_conversation", "当前没有进行中的会话。")
    return conv


@router.get("/conversation", summary="当前会话与新消息")
def conversation(user: Customer, conn: Conn, after: int = 0) -> dict[str, Any]:
    return _state(conn, user["id"], after)


@router.post("/messages", summary="发送消息")
def send(body: MessageBody, user: Customer, conn: Conn, after: int = 0) -> dict[str, Any]:
    bot.handle(conn, user, body.content, body.client_msg_id, body.action.model_dump() if body.action else None)
    return _state(conn, user["id"], after)


@router.post("/conversation/handoff", summary="转人工")
def handoff(body: HandoffBody, user: Customer, conn: Conn) -> dict[str, Any]:
    with tx(conn):  # 还没说话就点转人工，也要能进队
        conv = conversations.ensure_active(conn, user["id"])
        conversations.request_handoff(conn, conv["id"], body.reason or "顾客要求人工服务", body.needs)
    return _state(conn, user["id"])


@router.post("/conversation/cancel-handoff", summary="取消排队")
def cancel_handoff(user: Customer, conn: Conn) -> dict[str, Any]:
    conversations.cancel_handoff(conn, _active(conn, user["id"])["id"])
    return _state(conn, user["id"])


@router.post("/conversation/close", summary="结束会话并评价")
def close(body: CloseBody, user: Customer, conn: Conn) -> dict[str, Any]:
    conv = conversations.close(conn, _active(conn, user["id"])["id"], body.resolved, body.rating)
    return {"conversation": conversations.public(conn, conv)}


@router.get("/orders", summary="本人订单")
def my_orders(user: Customer, conn: Conn) -> list[dict[str, Any]]:
    return orders.list_for(conn, user["id"])


@router.get("/orders/{order_id}", summary="本人订单详情与物流")
def my_order(order_id: str, user: Customer, conn: Conn) -> dict[str, Any]:
    return orders.detail_for(conn, user["id"], order_id)


@router.get("/tickets", summary="本人工单")
def my_tickets(user: Customer, conn: Conn) -> list[dict[str, Any]]:
    return tickets.for_user(conn, user["id"])


@router.get("/exchange-requests/{request_id}", summary="按请求编号回查提交结果")
def request_status(request_id: str, user: Customer, conn: Conn) -> dict[str, Any]:
    return aftersales.lookup(conn, user["id"], request_id)


@router.post("/exchange-requests/{request_id}/confirm", summary="确认换货申请（幂等）")
def confirm_request(request_id: str, user: Customer, conn: Conn) -> dict[str, Any]:
    return aftersales.confirm(conn, user["id"], request_id)


@router.post("/exchange-requests/{request_id}/cancel", summary="取消换货申请")
def cancel_request(request_id: str, user: Customer, conn: Conn) -> dict[str, Any]:
    return aftersales.cancel(conn, user["id"], request_id)
