"""兼容 OpenAI Chat Completions 的模型客户端。"""

from __future__ import annotations

from typing import Any

import httpx

from ..config import config
from ..security import redact
from .agent_config import check_host


class ExternalError(Exception):
    """外部依赖不可用。message 可直接展示，不含密钥。"""


def explain(exc: Exception, service: str) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return f"{service}响应超时"
    if isinstance(exc, httpx.ConnectError):
        return f"无法连接{service}，请检查地址与网络"
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        reason = {401: "密钥无效或已过期", 403: "没有访问权限", 404: "接口地址或模型不存在", 429: "请求过于频繁或额度不足"}.get(code)
        if not reason:
            reason = "服务端错误" if code >= 500 else "请求未被接受"
        return f"{service}返回 HTTP {code}：{reason}"
    if isinstance(exc, httpx.HTTPError):
        return f"{service}网络异常（{type(exc).__name__}）"
    return f"{service}返回了无法识别的内容"


def chat(base_url: str, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None, max_tokens: int = 800) -> dict[str, Any]:
    """返回 {message, usage}。任何失败都抛 ExternalError。"""
    if not (base_url and model and config.llm_api_key):
        raise ExternalError("模型服务尚未配置完整")
    check_host(base_url)
    body: dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens}
    if tools:
        body |= {"tools": tools, "tool_choice": "auto"}
    try:
        response = httpx.post(
            f"{base_url}/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {config.llm_api_key}"},
            timeout=config.llm_timeout,
            follow_redirects=False,  # 不带着密钥跟随跳转
        )
        response.raise_for_status()
        data = response.json()
        return {"message": data["choices"][0]["message"], "usage": data.get("usage")}
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise ExternalError(redact(explain(exc, "模型服务"))) from exc
