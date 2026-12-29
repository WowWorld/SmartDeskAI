"""Dify 问答应用。只采信引用了本系统“已发布且生效”文档的答案。"""

from __future__ import annotations

import hashlib
from typing import Any

import httpx

from ..config import config
from ..security import redact
from .llm import ExternalError, explain

NO_BASIS = "【无依据】"


def ask(query: str, user_id: int, context: str) -> dict[str, Any]:
    """返回 {answer, sources: [{document, content}], usage}。"""
    if not (config.dify_base_url and config.dify_api_key):
        raise ExternalError("Dify 尚未配置")
    try:
        response = httpx.post(
            f"{config.dify_base_url}/chat-messages",
            json={
                "inputs": {"order_context": context},
                "query": query,
                "response_mode": "blocking",
                # 不把站内用户编号直接交给第三方
                "user": "sd-" + hashlib.sha256(f"smartdesk:{user_id}".encode()).hexdigest()[:16],
            },
            headers={"Authorization": f"Bearer {config.dify_api_key}"},
            timeout=config.dify_timeout,
            follow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        answer = str(data["answer"]).strip()
        metadata = data.get("metadata") or {}
        sources = [
            {"document": str(r.get("document_name", "")), "content": str(r.get("content", ""))}
            for r in metadata.get("retriever_resources") or []
        ]
        return {"answer": answer, "sources": sources, "usage": metadata.get("usage")}
    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ExternalError(redact(explain(exc, "Dify 服务"))) from exc
