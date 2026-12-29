"""管理后台接口。"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, Field, StringConstraints

from .. import seed
from ..db import dumps, many, one, tx
from ..deps import Admin, Conn
from ..errors import AppError
from ..security import mask_name
from ..services import agent_config, conversations, faults, knowledge, llm, metrics, reports, tickets, toollog
from ..services.kb_parse import MAX_SIZE
from ..services.orders import STATUS_LABEL, logistics
from ..services.products import row_to_product
from ..timeutil import now_iso, today

router = APIRouter(prefix="/api/admin", tags=["管理后台"])

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)]


def _day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise AppError(422, "bad_date", "日期格式应为 YYYY-MM-DD。") from exc


# ---------- 看板 ----------


@router.get("/dashboard", summary="运营看板")
def dashboard(user: Admin, conn: Conn, date: str = "") -> dict[str, Any]:
    return metrics.dashboard(conn, _day(date) if date else today())


# ---------- 商品 ----------


class ProductBody(BaseModel):
    sku: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9-]{2,30}$")]
    name: Text
    form: Tag
    scenes: Annotated[list[Tag], Field(max_length=8)] = []
    features: Annotated[list[Tag], Field(max_length=8)] = []
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    price_cents: Annotated[int, Field(gt=0, le=10_000_000)]
    stock: Annotated[int, Field(ge=0, le=1_000_000)]
    on_sale: bool = True


class ProductPatch(BaseModel):
    name: Text | None = None
    form: Tag | None = None
    scenes: Annotated[list[Tag], Field(max_length=8)] | None = None
    features: Annotated[list[Tag], Field(max_length=8)] | None = None
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    price_cents: Annotated[int, Field(gt=0, le=10_000_000)] | None = None
    stock: Annotated[int, Field(ge=0, le=1_000_000)] | None = None
    on_sale: bool | None = None


def _product(conn: sqlite3.Connection, product_id: int) -> dict[str, Any]:
    row = one(conn, "SELECT * FROM products WHERE id = ?", (product_id,))
    if not row:
        raise AppError(404, "not_found", "没有找到该商品。")
    return row_to_product(row)


@router.get("/products", summary="商品列表")
def list_products(user: Admin, conn: Conn) -> list[dict[str, Any]]:
    return [row_to_product(r) for r in many(conn, "SELECT * FROM products ORDER BY on_sale DESC, id")]


@router.post("/products", summary="新增商品", status_code=201)
def create_product(body: ProductBody, user: Admin, conn: Conn) -> dict[str, Any]:
    ts = now_iso()
    try:
        cur = conn.execute(
            "INSERT INTO products(sku, name, form, scenes, features, summary, price_cents, stock, on_sale, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (body.sku.upper(), body.name, body.form, dumps(body.scenes), dumps(body.features), body.summary, body.price_cents, body.stock, int(body.on_sale), ts, ts),
        )
    except sqlite3.IntegrityError as exc:
        raise AppError(409, "sku_exists", f"货号 {body.sku.upper()} 已存在。") from exc
    return _product(conn, int(cur.lastrowid or 0))


@router.patch("/products/{product_id}", summary="改价、调库存、上下架")
def update_product(product_id: int, body: ProductPatch, user: Admin, conn: Conn) -> dict[str, Any]:
    _product(conn, product_id)
    changes = body.model_dump(exclude_none=True)
    for key in ("scenes", "features"):
        if key in changes:
            changes[key] = dumps(changes[key])
    if changes:
        assignments = ", ".join(f"{k} = :{k}" for k in changes)  # 列名来自上面的模型字段，不含用户输入
        conn.execute(f"UPDATE products SET {assignments}, updated_at = :ts WHERE id = :id", {**changes, "ts": now_iso(), "id": product_id})
    return _product(conn, product_id)


# ---------- 订单与工单 ----------


@router.get("/orders", summary="按编号与状态检索订单")
def list_orders(user: Admin, conn: Conn, q: str = "", status: Literal["", "pending", "shipping", "signed", "canceled"] = "") -> list[dict[str, Any]]:
    rows = many(
        conn,
        "SELECT o.id, o.product_name, o.quantity, o.amount_cents, o.status, o.carrier, o.tracking_no, o.created_at, o.signed_at, o.updated_at, "
        "u.display_name AS customer_name, (SELECT t.ticket_no FROM tickets t WHERE t.order_id = o.id ORDER BY t.id DESC LIMIT 1) AS ticket_no "
        "FROM orders o JOIN users u ON u.id = o.user_id WHERE (:q = '' OR o.id LIKE '%' || :q || '%') AND (:status = '' OR o.status = :status) "
        "ORDER BY o.created_at DESC LIMIT 200",
        {"q": q.strip().upper(), "status": status},
    )
    return [{**r, "customer_name": mask_name(r["customer_name"]), "status_label": STATUS_LABEL[r["status"]], "events": logistics(conn, r["id"])} for r in rows]


class OrderStatusBody(BaseModel):
    status: Literal["pending", "shipping", "signed", "canceled"]


@router.patch("/orders/{order_id}", summary="修改模拟订单状态（演示状态冲突）")
def update_order(order_id: str, body: OrderStatusBody, user: Admin, conn: Conn) -> dict[str, Any]:
    with tx(conn):
        row = one(conn, "SELECT * FROM orders WHERE id = ?", (order_id,))
        if not row:
            raise AppError(404, "not_found", "没有找到该订单。")
        if row["status"] != body.status:
            signed_at = (row["signed_at"] or now_iso()) if body.status == "signed" else row["signed_at"]
            conn.execute(
                "UPDATE orders SET status = ?, version = version + 1, signed_at = ?, updated_at = ? WHERE id = ?", (body.status, signed_at, now_iso(), order_id)
            )
    return {"id": order_id, "status": body.status, "status_label": STATUS_LABEL[body.status]}


@router.get("/tickets", summary="工单列表")
def list_tickets(user: Admin, conn: Conn, status: Literal["", "open", "pending", "processing", "done", "closed"] = "", q: str = "") -> list[dict[str, Any]]:
    return tickets.listing(conn, status, q.strip())


@router.get("/conversations/{conv_id}", summary="脱敏会话记录")
def conversation(conv_id: int, user: Admin, conn: Conn) -> dict[str, Any]:
    return conversations.masked_detail(conn, conv_id)


# ---------- 知识库 ----------


@router.get("/documents", summary="文档列表")
def documents(user: Admin, conn: Conn) -> list[dict[str, Any]]:
    return knowledge.list_documents(conn)


@router.post("/documents", summary="上传文档", status_code=201)
def upload(
    user: Admin,
    conn: Conn,
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(min_length=1, max_length=60)],
    version: Annotated[str, Form(min_length=1, max_length=20)],
    doc_type: Annotated[str, Form()],
    effective_from: Annotated[str, Form()] = "",
    effective_to: Annotated[str, Form()] = "",
) -> dict[str, Any]:
    data = file.file.read(MAX_SIZE + 1)  # 多读一个字节即可判断超限，不把大文件整个读进内存
    return knowledge.add_document(
        conn, name=name.strip(), version=version.strip(), doc_type=doc_type, file_name=file.filename or "未命名", data=data,
        effective_from=effective_from, effective_to=effective_to,
    )


@router.get("/documents/{doc_id}", summary="预览解析结果")
def document(doc_id: int, user: Admin, conn: Conn) -> dict[str, Any]:
    return knowledge.get_document(conn, doc_id)


@router.post("/documents/{doc_id}/publish", summary="发布")
def publish(doc_id: int, user: Admin, conn: Conn) -> dict[str, Any]:
    return knowledge.publish(conn, doc_id)


@router.post("/documents/{doc_id}/disable", summary="停用")
def disable(doc_id: int, user: Admin, conn: Conn) -> dict[str, Any]:
    return knowledge.disable(conn, doc_id)


class SearchBody(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


@router.post("/documents/search", summary="检索测试")
def search_test(body: SearchBody, user: Admin, conn: Conn) -> dict[str, Any]:
    used = knowledge.search(conn, body.query)
    ids = {c["id"] for c in used}
    others = [c for c in knowledge.rank(knowledge.published_chunks(conn), body.query, 5) if c["id"] not in ids]
    hits = [{**c, "used": True} for c in used] + [{**c, "used": False} for c in others]
    return {"threshold": knowledge.MIN_COVERAGE, "answerable": bool(used), "hits": hits[:5]}


# ---------- 智能体配置与日志 ----------


class ConfigBody(BaseModel):
    mode: Literal["offline", "live"]
    base_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    model: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    system_prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=4000)]
    tools: list[str]
    policy_provider: Literal["local", "dify"]


@router.get("/agent-config", summary="读取智能体配置（不含密钥）")
def get_config(user: Admin, conn: Conn) -> dict[str, Any]:
    return agent_config.public(conn)


@router.put("/agent-config", summary="保存智能体配置")
def put_config(body: ConfigBody, user: Admin, conn: Conn) -> dict[str, Any]:
    return agent_config.update(conn, body.model_dump())


class TestBody(BaseModel):
    base_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    model: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""


@router.post("/agent-config/test", summary="连接测试")
def test_connection(body: TestBody, user: Admin, conn: Conn) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        with toollog.trace(conn, "connection_test", request_id=f"test-{uuid.uuid4().hex[:8]}", mode="live") as span:
            result = llm.chat(body.base_url.rstrip("/"), body.model, [{"role": "user", "content": "回复“连接成功”四个字。"}], max_tokens=20)
            span.detail, span.usage = f"模型 {body.model} 连接成功", result["usage"]
    except (llm.ExternalError, AppError) as exc:
        return {"ok": False, "message": str(exc), "duration_ms": round((time.perf_counter() - start) * 1000)}
    return {"ok": True, "message": f"连接成功，模型 {body.model} 可用。", "duration_ms": round((time.perf_counter() - start) * 1000)}


@router.get("/logs", summary="工具调用日志")
def logs(user: Admin, conn: Conn, only_failed: bool = False, tool: str = "", limit: Annotated[int, Field(ge=1, le=200)] = 100) -> list[dict[str, Any]]:
    rows = many(
        conn,
        "SELECT * FROM tool_logs WHERE (:failed = 0 OR success = 0) AND (:tool = '' OR tool = :tool) ORDER BY id DESC LIMIT :limit",
        {"failed": int(only_failed), "tool": tool, "limit": limit},
    )
    return [{**r, "success": bool(r["success"]), "usage": json.loads(r["usage"]) if r["usage"] else None} for r in rows]


# ---------- 日报 ----------


class RunBody(BaseModel):
    date: str = ""


@router.get("/reports", summary="日报列表与运行记录")
def list_reports(user: Admin, conn: Conn) -> dict[str, Any]:
    return {**reports.listing(conn), "yesterday": (today() - timedelta(days=1)).isoformat()}


@router.get("/reports/{day}", summary="日报详情")
def get_report(day: str, user: Admin, conn: Conn) -> dict[str, Any]:
    return reports.get(conn, _day(day).isoformat())


@router.post("/reports/run", summary="手动生成或重跑日报")
def run_report(body: RunBody, user: Admin, conn: Conn) -> dict[str, Any]:
    day = _day(body.date) if body.date else today() - timedelta(days=1)
    if day >= today():
        raise AppError(422, "bad_date", "只能生成今天之前的日报。")
    return reports.generate(conn, day)


# ---------- 演示工具 ----------


class ResetBody(BaseModel):
    confirm: str


class FaultBody(BaseModel):
    ticket_submit: Literal["none", "after_write", "before_write"] | None = None
    order_query: bool | None = None
    report: bool | None = None


def _offline_only(conn: sqlite3.Connection) -> None:
    if agent_config.load(conn)["mode"] != "offline":
        raise AppError(403, "demo_only", "故障模拟只在离线演示模式可用。")


@router.get("/faults", summary="故障模拟开关")
def get_faults(user: Admin, conn: Conn) -> dict[str, Any]:
    return faults.current(conn)


@router.put("/faults", summary="设置故障模拟（触发一次后自动复位）")
def set_faults(body: FaultBody, user: Admin, conn: Conn) -> dict[str, Any]:
    _offline_only(conn)
    return faults.update(conn, body.model_dump(exclude_none=True))


@router.post("/reset", summary="重置演示数据（须二次确认）")
def reset_demo(body: ResetBody, user: Admin, conn: Conn) -> dict[str, str]:
    if body.confirm != "重置":
        raise AppError(422, "confirm_required", "请输入“重置”两个字以确认。")
    seed.reset(conn)
    return {"message": "已恢复基准演示数据，所有账号需要重新登录。"}
