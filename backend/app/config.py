"""运行配置。密钥只从环境变量读取，不入库、不经接口返回。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _host(url: str) -> str:
    return (urlsplit(url).netloc or "").lower()


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Config:
    db_path: Path
    demo_data_dir: Path
    static_dir: Path
    app_mode: str
    demo_password: str
    session_hours: int
    cookie_secure: bool
    llm_base_url: str
    llm_api_key: str = field(repr=False)
    llm_model: str
    llm_timeout: float
    llm_allowed_hosts: frozenset[str]
    dify_base_url: str
    dify_api_key: str = field(repr=False)
    dify_timeout: float
    integration_token: str = field(repr=False)
    fault_delay: float

    @property
    def secrets(self) -> list[str]:
        """需要在日志中整体抹掉的值。"""
        return [s for s in (self.llm_api_key, self.dify_api_key, self.integration_token) if len(s) >= 6]


def load_config() -> Config:
    base_url = _env("LLM_BASE_URL").rstrip("/")
    allowed = {h.strip().lower() for h in _env("LLM_ALLOWED_HOSTS").split(",") if h.strip()}
    if base_url:
        allowed.add(_host(base_url))
    mode = _env("APP_MODE", "offline").lower()
    return Config(
        db_path=Path(_env("DB_PATH") or PROJECT_ROOT / "data" / "smartdesk.db"),
        demo_data_dir=Path(_env("DEMO_DATA_DIR") or PROJECT_ROOT / "demo-data"),
        static_dir=Path(_env("STATIC_DIR") or PROJECT_ROOT / "frontend" / "dist"),
        app_mode=mode if mode in ("offline", "live") else "offline",
        demo_password=_env("DEMO_PASSWORD") or "smartdesk-demo",
        session_hours=int(_env("SESSION_HOURS", "12")),
        cookie_secure=_env("COOKIE_SECURE", "false").lower() == "true",
        llm_base_url=base_url,
        llm_api_key=_env("LLM_API_KEY"),
        llm_model=_env("LLM_MODEL"),
        llm_timeout=float(_env("LLM_TIMEOUT", "30")),
        llm_allowed_hosts=frozenset(allowed),
        dify_base_url=_env("DIFY_BASE_URL").rstrip("/"),
        dify_api_key=_env("DIFY_API_KEY"),
        dify_timeout=float(_env("DIFY_TIMEOUT", "60")),
        integration_token=_env("INTEGRATION_TOKEN"),
        fault_delay=float(_env("FAULT_DELAY", "7")),
    )


config = load_config()
