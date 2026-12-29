"""生成 Dify 应用 DSL（对话流：检索 → 判断有无依据 → 生成带出处的答案）。

    .venv/bin/python scripts/build_dify_dsl.py

模型、向量服务和知识库属于各自工作区的资源，DSL 里留空，导入后须重新绑定。
"""

from __future__ import annotations

import json
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "workflows" / "dify" / "smartdesk-policy-qa.yml"

SYSTEM = """你是“回声耳机店”的售后政策助手。只能依据下面的政策资料回答，不要补充资料里没有的内容。

政策资料：
{{#context#}}

顾客订单概况（仅供判断，不要复述）：{{#start.order_context#}}

要求：
1. 用简体中文，先给结论，再说条件，不超过 120 字。
2. 结尾注明出处，格式为“依据：文档名”。
3. 资料不能回答该问题时，只输出：【无依据】现有政策资料中没有相关条款，建议转人工客服确认。
4. 不承诺退款、赔偿，不说“已为您办理”。"""

NO_BASIS = "【无依据】现有政策资料中没有相关条款，建议转人工客服确认。"


def node(id_: str, x: int, y: int, data: dict) -> dict:
    return {
        "id": id_, "type": "custom", "position": {"x": x, "y": y}, "positionAbsolute": {"x": x, "y": y},
        "sourcePosition": "right", "targetPosition": "left", "width": 244, "height": 90, "selected": False, "data": {"desc": "", "selected": False, **data},
    }


def edge(source: str, target: str, kinds: tuple[str, str], handle: str = "source") -> dict:
    return {
        "id": f"{source}-{handle}-{target}-target", "type": "custom", "source": source, "sourceHandle": handle, "target": target, "targetHandle": "target",
        "zIndex": 0, "data": {"isInIteration": False, "isInLoop": False, "sourceType": kinds[0], "targetType": kinds[1]},
    }


def build() -> dict:
    nodes = [
        node("start", 80, 280, {"title": "开始", "type": "start", "variables": [
            {"variable": "order_context", "label": "订单概况", "type": "paragraph", "required": False, "max_length": 500, "options": []}]}),
        node("retrieval", 380, 280, {
            "title": "检索已发布政策", "type": "knowledge-retrieval", "query_variable_selector": ["sys", "query"], "dataset_ids": [], "retrieval_mode": "multiple",
            "multiple_retrieval_config": {"top_k": 4, "score_threshold": 0.5, "reranking_enable": False, "reranking_mode": "weighted_score", "reranking_model": None, "weights": None}}),
        node("has_basis", 680, 280, {"title": "是否检索到依据", "type": "if-else", "cases": [{
            "case_id": "true", "id": "true", "logical_operator": "and",
            "conditions": [{"id": "not-empty", "variable_selector": ["retrieval", "result"], "comparison_operator": "not empty", "value": "", "varType": "array[object]"}]}]}),
        node("llm", 980, 180, {
            "title": "依据资料作答", "type": "llm", "model": {"provider": "", "name": "", "mode": "chat", "completion_params": {"temperature": 0.2}},
            "context": {"enabled": True, "variable_selector": ["retrieval", "result"]},
            "prompt_template": [{"role": "system", "text": SYSTEM}, {"role": "user", "text": "{{#sys.query#}}"}],
            "vision": {"enabled": False}, "variables": []}),
        node("answer", 1280, 180, {"title": "回答", "type": "answer", "answer": "{{#llm.text#}}", "variables": []}),
        node("no_basis", 980, 400, {"title": "说明资料不足", "type": "answer", "answer": NO_BASIS, "variables": []}),
    ]
    edges = [
        edge("start", "retrieval", ("start", "knowledge-retrieval")),
        edge("retrieval", "has_basis", ("knowledge-retrieval", "if-else")),
        edge("has_basis", "llm", ("if-else", "llm"), "true"),
        edge("has_basis", "no_basis", ("if-else", "answer"), "false"),
        edge("llm", "answer", ("llm", "answer")),
    ]
    off = {"enabled": False}
    return {
        "app": {"name": "智客 AI 政策问答", "description": "只依据店铺已发布政策回答，并标注出处；没有依据时明确说明。", "icon": "🎧", "icon_background": "#E2F2EF", "mode": "advanced-chat", "use_icon_as_answer_icon": False},
        "dependencies": [], "kind": "app", "version": "0.3.1",
        "workflow": {
            "conversation_variables": [], "environment_variables": [],
            "features": {
                "file_upload": off, "opening_statement": "您好，请问想了解哪项售后政策？", "retriever_resource": {"enabled": True}, "sensitive_word_avoidance": off, "speech_to_text": off,
                "suggested_questions": ["签收后多久可以换货？", "换货的运费谁出？", "能开增值税专票吗？"], "suggested_questions_after_answer": off, "text_to_speech": {"enabled": False, "language": "", "voice": ""},
            },
            "graph": {"edges": edges, "nodes": nodes, "viewport": {"x": 0, "y": 0, "zoom": 0.8}},
        },
    }


if __name__ == "__main__":
    # JSON 是合法的 YAML，这样不必为生成文件引入额外依赖
    TARGET.write_text("# 智客 AI 政策问答，Dify 对话流 DSL。由 scripts/build_dify_dsl.py 生成\n" + json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成 {TARGET.name}")
