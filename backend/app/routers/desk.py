"""客服工作台接口。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from ..deps import Agent, Conn
from ..services import conversations, tickets

router = APIRouter(prefix="/api/desk", tags=["客服工作台"])


class ReplyBody(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class TransitionBody(BaseModel):
    to: Literal["processing", "done", "closed"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


@router.get("/conversations", summary="会话列表")
def list_conversations(user: Agent, conn: Conn, tab: Literal["waiting", "mine", "history"] = "waiting") -> dict[str, Any]:
    counts = {t: len(conversations.desk_list(conn, user["id"], t)) for t in ("waiting", "mine")}
    return {"items": conversations.desk_list(conn, user["id"], tab), "counts": counts}


@router.get("/conversations/{conv_id}", summary="会话详情")
def detail(conv_id: int, user: Agent, conn: Conn, after: int = 0) -> dict[str, Any]:
    return conversations.desk_detail(conn, conversations.visible_to_agent(conn, conv_id, user["id"]), after)


@router.post("/conversations/{conv_id}/takeover", summary="接管")
def takeover(conv_id: int, user: Agent, conn: Conn) -> dict[str, Any]:
    return conversations.desk_detail(conn, conversations.takeover(conn, conv_id, user))


@router.post("/conversations/{conv_id}/reply", summary="回复顾客")
def reply(conv_id: int, body: ReplyBody, user: Agent, conn: Conn, after: int = 0) -> dict[str, Any]:
    conversations.agent_reply(conn, conv_id, user, body.content)
    return conversations.desk_detail(conn, conversations.get(conn, conv_id), after)


@router.post("/conversations/{conv_id}/return", summary="归还给 AI")
def give_back(conv_id: int, user: Agent, conn: Conn) -> dict[str, Any]:
    return conversations.desk_detail(conn, conversations.return_to_bot(conn, conv_id, user))


@router.get("/tickets", summary="工单列表")
def list_tickets(user: Agent, conn: Conn, status: Literal["", "open", "pending", "processing", "done", "closed"] = "", q: str = "") -> list[dict[str, Any]]:
    return tickets.listing(conn, status, q.strip())


@router.get("/tickets/{ticket_no}", summary="工单详情")
def ticket(ticket_no: str, user: Agent, conn: Conn) -> dict[str, Any]:
    return tickets.by_no(conn, ticket_no)


@router.post("/tickets/{ticket_no}/transition", summary="变更工单状态")
def transition(ticket_no: str, body: TransitionBody, user: Agent, conn: Conn) -> dict[str, Any]:
    return tickets.transition(conn, ticket_no, body.to, body.note, user)
