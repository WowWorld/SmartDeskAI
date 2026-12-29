# 工作流导入指南

| 文件 | 说明 | 版本 |
| --- | --- | --- |
| [dify/smartdesk-policy-qa.yml](dify/smartdesk-policy-qa.yml) | Dify 对话流：检索 → 判断有无依据 → 作答并标注出处 | DSL 0.3.1，按 Dify 1.21.1 校验 |
| [n8n/smartdesk-daily-report.json](n8n/smartdesk-daily-report.json) | n8n 日报流程 | n8n 2.50.20 实测 |
| [n8n/aggregate.js](n8n/aggregate.js) | 日报汇总逻辑，已内嵌在流程中 | |
| [n8n/executions/](n8n/executions/) | 真实执行记录：成功、重复执行、失败、重跑 | 2026-12-29 |
| [../demo-data/knowledge/](../demo-data/knowledge/) | 知识库源文件 | |

两个文件都不含密钥，导入后需要重新绑定。

## n8n 日报

1. 生成令牌：`openssl rand -hex 24`。写入 `.env` 的 `INTEGRATION_TOKEN`，重启后端。
2. 在 n8n 新建工作流，从菜单选择从文件导入，选 `smartdesk-daily-report.json`。
3. 新建 Header Auth 凭据：Name 填 `Authorization`，Value 填 `Bearer 你的令牌`。在“读取脱敏记录”“保存日报”“登记失败”三个节点选用它。
4. 打开“运行参数”节点，确认 `BASE_URL`。n8n 装在本机用 `http://127.0.0.1:8000`，用本项目的 compose 启动时用 `http://app:8000`。
5. 手动执行一次，到 管理后台 → 经营日报 查看结果，来源应为 n8n。
6. 发布工作流，定时才会生效。流程时区已设为 Asia/Shanghai，每天 09:00 运行。

补跑某一天：把 `REPORT_DATE` 改为 `YYYY-MM-DD` 后手动执行，完成后改回空值。

推送到测试渠道：在 `PUSH_WEBHOOK` 填写支持 `msgtype: text` 格式的机器人地址（如企业微信、钉钉）。留空不推送。推送失败不影响日报保存。

失败处理：读取和保存各重试 3 次，仍失败则把原因登记到后端并将本次执行标记为失败，管理后台的运行记录可以看到并重跑。

## Dify 政策问答

1. 在 Dify 创建知识库，上传 `demo-data/knowledge/` 中已发布的文件，**不要改文件名**，后端按文件名核对引用。不要上传已停用的 V1.1。
2. 分段标识符建议设为 `\n\n`，让每个小节单独成段。选择 Embedding 模型并完成索引。
3. 在工作室选择导入 DSL 文件，选 `smartdesk-policy-qa.yml`。出现版本提示时确认继续。
4. 重新绑定：
   - “检索已发布政策”节点：选择刚创建的知识库
   - “依据资料作答”节点：选择模型
5. 用下面两个问题各测一次，再发布：
   - “签收后多久可以换货？”应回答 15 天并注明出处
   - “能开增值税专票吗？”应返回以【无依据】开头的内容
6. 在访问 API 页创建密钥，写入 `.env`：`DIFY_BASE_URL=http://你的地址/v1`、`DIFY_API_KEY=app-...`，重启后端。
7. 管理后台 → 智能体配置：切换为真实 AI，政策问答来源选 Dify。

## 变量映射

### 后端 → Dify（`POST /chat-messages`）

| Dify 变量 | 来源 |
| --- | --- |
| `sys.query` | 模型提取的政策问题，已脱敏 |
| `inputs.order_context` | 当前顾客的订单号与状态，例如“A102 已签收” |
| `user` | 顾客编号的单向摘要，不含真实编号 |

| 后端使用 | Dify 返回 |
| --- | --- |
| 回答正文 | `answer`，以【无依据】开头时视为资料不足 |
| 引用 | `metadata.retriever_resources[].document_name`，按文件名匹配已发布文档 |
| 用量 | `metadata.usage`，写入调用日志 |

### 后端 ↔ n8n

| 步骤 | 接口 | 主要字段 |
| --- | --- | --- |
| 读取脱敏记录 | `GET /api/integrations/daily-data?date=` | `stats` 统计，`records[]` 脱敏会话，`open_tickets[]` 未结工单，`topics` 意图名称 |
| 保存日报 | `POST /api/integrations/daily-report` | `date`、`stats`、`top_questions[]`、`complaints[]`、`open_tickets[]` |
| 登记失败 | `POST /api/integrations/report-failure` | `date`、`error` |
