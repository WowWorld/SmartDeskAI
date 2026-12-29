"""由 aggregate.js 生成可导入 n8n 的流程文件。

    python3 scripts/build_n8n_workflow.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "workflows" / "n8n"

CONFIG_JS = """// ===== 部署时按需修改这一段 =====
const BASE_URL = 'http://127.0.0.1:8000'; // 后端地址。n8n 跑在 Docker 里时改为 http://app:8000
const REPORT_DATE = '';                    // 留空 = 前一自然日（北京时间）；补跑时填 YYYY-MM-DD
const PUSH_WEBHOOK = '';                   // 可选：测试渠道的 Webhook 地址，留空则不推送
// ================================
const yesterday = new Date(Date.now() + 8 * 3600e3 - 24 * 3600e3).toISOString().slice(0, 10);
return [{ json: { base_url: BASE_URL, date: REPORT_DATE || yesterday, push_webhook: PUSH_WEBHOOK } }];"""

FAILURE_JS = """// 任一步失败都会到这里，把原因交给后端登记，管理后台可查看并重跑
const config = $('运行参数').first().json;
const error = $input.first().json.error;
const text = typeof error === 'string' ? error : (error?.message ?? error?.description ?? JSON.stringify(error ?? '未知错误'));
return [{ json: { base_url: config.base_url, date: config.date, error: String(text).slice(0, 500) } }];"""

PUSH_TEXT = (
    "={{ JSON.stringify({ msgtype: 'text', text: { content: "
    "`${$('汇总日报').first().json.date} 经营日报：${$('汇总日报').first().json.stats.conversations} 个会话，"
    "转人工 ${$('汇总日报').first().json.stats.handoffs}，潜在投诉 ${$('汇总日报').first().json.complaints.length}，"
    "待跟进工单 ${$('汇总日报').first().json.open_tickets.length}（模拟数据）` } }) }}"
)

AUTH = {"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"}
CREDENTIAL = {"httpHeaderAuth": {"id": "smartdesk-integration", "name": "智客 AI 集成令牌"}}


def node(name: str, kind: str, version: float, position: tuple[int, int], parameters: dict, **extra: object) -> dict:
    return {
        "parameters": parameters, "id": f"sd-{len(name)}-{position[0]}-{position[1]}", "name": name,
        "type": f"n8n-nodes-base.{kind}", "typeVersion": version, "position": list(position), **extra,
    }


def link(*targets: str) -> list[dict]:
    return [{"node": t, "type": "main", "index": 0} for t in targets]


def build() -> dict:
    aggregate = (ROOT / "aggregate.js").read_text(encoding="utf-8")
    retry = {"retryOnFail": True, "maxTries": 3, "waitBetweenTries": 2000, "onError": "continueErrorOutput"}
    nodes = [
        node("每天 09:00", "scheduleTrigger", 1.2, (0, 0), {"rule": {"interval": [{"field": "cronExpression", "expression": "0 9 * * *"}]}}),
        node("手动运行", "manualTrigger", 1, (0, 200), {}),
        node("运行参数", "code", 2, (240, 100), {"jsCode": CONFIG_JS}),
        node("读取脱敏记录", "httpRequest", 4.2, (480, 100), {"url": "={{ $json.base_url }}/api/integrations/daily-data?date={{ $json.date }}", **AUTH, "options": {"timeout": 30000}}, credentials=CREDENTIAL, **retry),
        node("汇总日报", "code", 2, (720, 0), {"jsCode": aggregate + "\nreturn [{ json: summarize($input.first().json) }];"}, onError="continueErrorOutput"),
        node("保存日报", "httpRequest", 4.2, (960, 0), {
            "method": "POST", "url": "={{ $('运行参数').first().json.base_url }}/api/integrations/daily-report", **AUTH,
            "sendBody": True, "specifyBody": "json", "jsonBody": "={{ JSON.stringify($json) }}", "options": {"timeout": 30000},
        }, credentials=CREDENTIAL, **retry),
        node("需要推送？", "if", 2.2, (1200, 0), {
            "conditions": {
                "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2}, "combinator": "and",
                "conditions": [{"id": "push", "leftValue": "={{ $('运行参数').first().json.push_webhook }}", "rightValue": "", "operator": {"type": "string", "operation": "notEmpty", "singleValue": True}}],
            }, "options": {},
        }),
        node("推送到测试渠道", "httpRequest", 4.2, (1440, -80), {
            "method": "POST", "url": "={{ $('运行参数').first().json.push_webhook }}", "sendBody": True, "specifyBody": "json", "jsonBody": PUSH_TEXT, "options": {"timeout": 15000},
        }, onError="continueRegularOutput"),
        node("整理失败原因", "code", 2, (960, 260), {"jsCode": FAILURE_JS}),
        node("登记失败", "httpRequest", 4.2, (1200, 260), {
            "method": "POST", "url": "={{ $json.base_url }}/api/integrations/report-failure", **AUTH,
            "sendBody": True, "specifyBody": "json", "jsonBody": "={{ JSON.stringify({ date: $json.date, error: $json.error }) }}", "options": {"timeout": 15000},
        }, credentials=CREDENTIAL),
        node("标记执行失败", "stopAndError", 1, (1440, 260), {"errorMessage": "={{ '日报生成失败：' + $('整理失败原因').first().json.error }}"}),
    ]
    main = lambda *branches: {"main": list(branches)}  # noqa: E731
    return {
        "id": "smartdeskdaily01", "name": "智客 AI 每日经营日报", "active": False, "nodes": nodes,
        "connections": {
            "每天 09:00": main(link("运行参数")),
            "手动运行": main(link("运行参数")),
            "运行参数": main(link("读取脱敏记录")),
            "读取脱敏记录": main(link("汇总日报"), link("整理失败原因")),
            "汇总日报": main(link("保存日报"), link("整理失败原因")),
            "保存日报": main(link("需要推送？"), link("整理失败原因")),
            "需要推送？": main(link("推送到测试渠道"), []),
            "整理失败原因": main(link("登记失败")),
            "登记失败": main(link("标记执行失败")),
        },
        "settings": {"timezone": "Asia/Shanghai", "executionOrder": "v1", "saveManualExecutions": True},
        "pinData": {},
    }


if __name__ == "__main__":
    target = ROOT / "smartdesk-daily-report.json"
    target.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成 {target.name}")
