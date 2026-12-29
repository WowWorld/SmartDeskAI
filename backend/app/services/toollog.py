"""工具调用日志：请求编号、工具名、耗时、结果、用量。写入前统一脱敏。"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from ..db import dumps
from ..errors import AppError
from ..security import redact
from ..timeutil import now_iso


@dataclass
class Span:
    detail: str = ""
    success: bool = True
    usage: dict[str, Any] | None = None


@contextmanager
def trace(conn: sqlite3.Connection, tool: str, *, request_id: str, mode: str, conversation_id: int | None = None) -> Iterator[Span]:
    span = Span()
    start = time.perf_counter()
    try:
        yield span
    except Exception as exc:
        span.success = False
        span.detail = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {exc}"
        raise
    finally:
        conn.execute(
            "INSERT INTO tool_logs(request_id, conversation_id, mode, tool, duration_ms, success, detail, usage, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (request_id, conversation_id, mode, tool, round((time.perf_counter() - start) * 1000), int(span.success),
             redact(span.detail)[:500], dumps(span.usage) if span.usage else None, now_iso()),
        )
