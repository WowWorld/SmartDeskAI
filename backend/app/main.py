"""应用入口。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import config
from .errors import AppError
from .routers import admin, auth, customer, desk, integrations
from .seed import ensure_ready


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    ensure_ready()
    yield


app = FastAPI(title="智客 AI 接口", version=__version__, lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")

for module in (auth, customer, desk, admin, integrations):
    app.include_router(module.router)


@app.exception_handler(AppError)
async def app_error(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse({"code": exc.code, "message": exc.message, **exc.extra}, status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    fields = "、".join(sorted({str(e["loc"][-1]) for e in exc.errors()}))
    return JSONResponse({"code": "invalid", "message": f"提交的内容不符合要求，请检查：{fields}。"}, status_code=422)


@app.middleware("http")
async def headers(request: Request, call_next):  # type: ignore[no-untyped-def]
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_api(path: str) -> JSONResponse:
    return JSONResponse({"code": "not_found", "message": "接口不存在。"}, status_code=404)


# 前端构建产物由后端一并提供，浏览器只需访问一个地址
if (config.static_dir / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=config.static_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        target = (config.static_dir / path).resolve()
        if path and target.is_file() and target.is_relative_to(config.static_dir.resolve()):
            return FileResponse(target)
        return FileResponse(config.static_dir / "index.html", headers={"Cache-Control": "no-cache"})
