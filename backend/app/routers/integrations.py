"""供 n8n 调用的接口，使用独立令牌，只能读脱敏数据和写日报。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints

from ..deps import Conn, require_integration
from ..errors import AppError
from ..services import reports
from ..timeutil import today

router = APIRouter(prefix="/api/integrations", tags=["工作流集成"], dependencies=[Depends(require_integration)])


def _past_day(value: str) -> date:
    try:
        day = date.fromisoformat(value) if value else today() - timedelta(days=1)
    except ValueError as exc:
        raise AppError(422, "bad_date", "日期格式应为 YYYY-MM-DD。") from exc
    if day >= today():
        raise AppError(422, "bad_date", "只能汇总今天之前的日期。")
    return day


class ReportBody(BaseModel):
    date: str
    stats: dict[str, float | int | None]
    top_questions: list[dict[str, Any]] = []
    complaints: list[dict[str, Any]] = []
    open_tickets: list[dict[str, Any]] = []


class FailureBody(BaseModel):
    date: str = ""
    error: Annotated[str, StringConstraints(max_length=1000)] = ""


@router.get("/daily-data", summary="前一自然日的脱敏记录")
def daily_data(conn: Conn, date: str = "") -> dict[str, Any]:
    return reports.daily_data(conn, _past_day(date))


@router.post("/daily-report", summary="保存日报（同一日期覆盖）")
def save_report(body: ReportBody, conn: Conn) -> dict[str, Any]:
    saved = reports.receive(conn, _past_day(body.date), body.model_dump())
    return {k: saved[k] for k in ("report_date", "revision", "source", "generated_at")}


@router.post("/report-failure", summary="登记工作流失败原因", status_code=204)
def report_failure(body: FailureBody, conn: Conn) -> None:
    reports.record_failure(conn, body.date[:10] or (today() - timedelta(days=1)).isoformat(), body.error)
