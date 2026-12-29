"""由代码生成参考文档：接口说明、数据字典、第三方依赖清单。改动接口、表结构或依赖后重新运行。

    cd backend && ../.venv/bin/python ../scripts/build_reference_docs.py
"""

from __future__ import annotations

import json
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

TABLES = {
    "users": "账号", "auth_sessions": "登录会话", "products": "商品", "orders": "订单（虚构）", "shipment_events": "物流轨迹（虚构）", "conversations": "客服会话",
    "messages": "会话消息", "exchange_requests": "换货申请", "tickets": "工单", "ticket_events": "工单流转记录", "kb_documents": "知识库文档", "kb_chunks": "知识库段落",
    "settings": "运行配置", "tool_logs": "工具调用日志", "daily_reports": "经营日报", "report_runs": "日报运行记录",
}
COLUMNS = {
    "id": "主键", "created_at": "创建时间", "updated_at": "更新时间", "user_id": "所属顾客或账号", "conversation_id": "所属会话", "order_id": "订单编号", "status": "状态", "reason": "故障描述",
    "username": "登录名", "display_name": "显示名称", "role": "角色：顾客、客服、管理员", "phone": "测试手机号", "expires_at": "过期时间", "sku": "货号", "name": "名称", "summary": "简介",
    "price_cents": "价格（分）", "stock": "库存", "on_sale": "1 在售，0 下架", "product_id": "商品", "quantity": "数量", "amount_cents": "金额（分）", "carrier": "承运方", "tracking_no": "运单号",
    "receiver_phone": "收件测试手机号", "signed_at": "签收时间", "happened_at": "发生时间", "location": "地点", "description": "说明", "assigned_agent_id": "当前接待客服", "last_agent_id": "最近接待客服",
    "handoff_reason": "转人工原因", "rating": "满意度 1～5，未评分为空", "ended_at": "结束时间", "sender": "发送方", "state": "会话状态", "sender_name": "客服名称", "content": "内容", "intent": "意图或系统消息类型",
    "request_id": "请求编号", "order_version": "申请时的订单版本", "policy_doc_id": "申请时依据的政策文档", "status_note": "状态说明", "ticket_no": "工单号", "kind": "工单类型", "policy_ref": "政策依据",
    "close_reason": "关闭原因", "ticket_id": "所属工单", "from_status": "变更前状态", "to_status": "变更后状态", "operator_id": "操作人编号", "operator_name": "操作人", "note": "说明", "version": "版本",
    "doc_type": "文档类型", "file_name": "原文件名", "file_ext": "扩展名", "file_size": "文件大小（字节）", "parse_status": "解析状态", "parse_error": "解析失败原因", "publish_status": "发布状态",
    "effective_to": "失效日期，含当日", "doc_id": "所属文档", "heading": "所在小节标题", "key": "配置项", "mode": "运行模式", "tool": "工具名", "duration_ms": "耗时（毫秒）", "success": "1 成功，0 失败",
    "source": "来源", "revision": "同一日期的写入次数", "generated_at": "生成时间", "error": "失败原因（已脱敏）", "started_at": "开始时间", "report_date": "日报日期",
}


def data_dictionary() -> str:
    lines = ["# 数据字典", "", "由 `scripts/build_reference_docs.py` 根据 [schema.sql](../backend/app/schema.sql) 生成。时间均为 UTC，金额单位为分。", ""]
    sql = (ROOT / "backend/app/schema.sql").read_text(encoding="utf-8")
    for table, body in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", sql, re.S):
        lines += [f"## {table}：{TABLES[table]}", "", "| 字段 | 类型 | 约束 | 说明 |", "| --- | --- | --- | --- |"]
        for raw in body.strip().split("\n"):
            code, _, comment = raw.partition("--")
            match = re.match(r"\s*(\w+)\s+(TEXT|INTEGER)\s*(.*?),?\s*$", code)
            if not match:
                continue
            column, kind, rest = match.groups()
            note = comment.strip() or COLUMNS[column]
            lines.append(f"| {column} | {kind} | {rest.replace('|', '、') or '可空'} | {note} |")
        lines.append("")
    lines += [
        "## 唯一约束与业务规则", "",
        "| 约束 | 作用 |", "| --- | --- |",
        "| `tickets.request_id` 唯一 | 同一次换货申请无论提交几次，只产生一张工单 |",
        "| `uq_ticket_open_order` | 同一订单同时只能有一张未结换货工单 |",
        "| `uq_conversation_active` | 每位顾客同时只有一个进行中的会话 |",
        "| `uq_messages_client` | 顾客消息重发不会重复处理 |",
        "| `daily_reports.report_date` 主键 | 同一日期只保留一份日报 |", "",
    ]
    return "\n".join(lines)


def api_reference() -> str:
    from app.main import app

    spec = app.openapi()
    groups: dict[str, list[tuple[str, str, str]]] = {}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            groups.setdefault(op["tags"][0], []).append((method.upper(), path, op["summary"]))
    auth = {
        "公共": "无需登录。", "顾客端": "需要顾客登录（Cookie `sd_customer`）。身份只取自服务端会话，接口不接受用户编号。",
        "客服工作台": "需要客服登录（Cookie `sd_staff`）。", "管理后台": "需要管理员登录（Cookie `sd_staff`）。",
        "工作流集成": "请求头 `Authorization: Bearer <INTEGRATION_TOKEN>`。只能读取脱敏数据和写入日报。",
    }
    lines = [
        "# 接口说明", "", "由 `scripts/build_reference_docs.py` 根据代码生成。服务启动后可在 `/api/docs` 查看请求与返回字段并在线调试。", "",
        "失败时统一返回 `{\"code\": \"...\", \"message\": \"可直接展示的中文说明\"}`。", "",
    ]
    for tag, rows in groups.items():
        lines += [f"## {tag}", "", auth[tag], "", "| 方法 | 路径 | 用途 |", "| --- | --- | --- |", *(f"| {m} | `{p}` | {s} |" for m, p, s in rows), ""]
    lines += [
        "## 关键约定", "",
        "- **越权查单**：他人订单与不存在的订单返回完全相同的 404 内容，不能借此探测订单是否存在。",
        "- **换货提交**：`confirm` 是幂等接口。返回 504 且 `code` 为 `submit_unknown` 时表示结果未知，应使用同一请求编号 `GET` 回查，或再次 `confirm`，不要重新申请。",
        "- **换货冲突**：返回 409 且 `code` 为 `conflict` 时，订单状态或政策在确认前已变化，系统已停止提交并转人工。",
        "- **消息去重**：`client_msg_id` 由客户端生成，重发时保持不变。",
        "- **增量拉取**：会话接口支持 `after=<最后一条消息编号>`。`tickets` 与 `requests` 每次都返回最新状态。",
        "- **日报校验**：`daily-report` 会用本库数据重新计算统计，不一致时返回 409 `stats_mismatch`。", "",
    ]
    return "\n".join(lines)


def third_party() -> str:
    lock = (ROOT / "backend/requirements.lock").read_text(encoding="utf-8")
    dev_lock = (ROOT / "backend/requirements-dev.lock").read_text(encoding="utf-8")
    names = lambda text: re.findall(r"^([A-Za-z0-9_.-]+)==([^\s;]+)", text, re.M)  # noqa: E731
    runtime = dict(names(lock))
    rows = []
    for name, version in names(dev_lock):
        try:
            meta = metadata.metadata(name)
        except metadata.PackageNotFoundError:
            license_ = "BSD-3-Clause" if name == "colorama" else "未安装，见项目主页"  # 仅 Windows 需要
        else:
            license_ = meta.get("License-Expression") or next((c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::")), "") or (meta.get("License") or "").split("\n")[0]
        rows.append(f"| {name} | {version} | {license_} | {'运行' if name in runtime else '测试'} |")
    node = []
    for folder, use in (("frontend", "前端"), ("e2e", "端到端测试")):
        package = json.loads((ROOT / folder / "package.json").read_text(encoding="utf-8"))
        packages = json.loads((ROOT / folder / "package-lock.json").read_text(encoding="utf-8"))["packages"]
        for section, label in (("dependencies", "运行"), ("devDependencies", "构建或测试")):
            for name in package.get(section, {}):
                info = packages[f"node_modules/{name}"]
                node.append(f"| {name} | {info['version']} | {info.get('license', '')} | {use}{label} |")
    return "\n".join([
        "# 第三方依赖与费用", "", "由 `scripts/build_reference_docs.py` 生成。完整的间接依赖见各锁定文件。", "",
        "## Python", "", "| 名称 | 版本 | 许可 | 用途 |", "| --- | --- | --- | --- |", *rows, "",
        "## Node.js（直接依赖）", "", "| 名称 | 版本 | 许可 | 用途 |", "| --- | --- | --- | --- |", *node, "",
        "## 外部服务与镜像", "", "| 名称 | 版本 | 许可 | 何时需要 | 开通与费用 |", "| --- | --- | --- | --- | --- |",
        "| python:3.12-slim、node:24-slim | 见 Dockerfile | PSF、MIT 等 | Docker 部署 | 免费 |",
        "| n8n | 2.50.20 | Sustainable Use License | 自动日报 | 自行部署免费，使用前请核对许可中的商用限制 |",
        "| Dify | 按 1.21.1 源码校验 | 基于 Apache 2.0 的附加条款许可 | Dify 政策问答 | 自行部署免费，云服务由使用方开通并付费 |",
        "| 大模型服务 | 由使用方选择 | 以服务商条款为准 | 真实 AI 模式 | 由使用方开通并按用量付费 |", "",
        "离线演示不需要任何外部服务，也不产生费用。", "",
    ])


if __name__ == "__main__":
    for name, build in (("数据字典.md", data_dictionary), ("接口说明.md", api_reference), ("第三方依赖.md", third_party)):
        (ROOT / "docs" / name).write_text(build(), encoding="utf-8")
        print(f"已生成 docs/{name}")
