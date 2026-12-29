#!/usr/bin/env bash
# 在 Mac 本地启动（不需要 Docker）。首次运行会安装依赖并构建前端。
# 用法：scripts/start.sh            前台运行，Ctrl+C 停止
#       PORT=9000 scripts/start.sh  换端口
set -euo pipefail
cd "$(dirname "$0")/.."

source scripts/_env.sh
load_env
PORT="${PORT:-8000}"
VENV=".venv"

fail() { echo "错误：$1" >&2; exit 1; }

PYTHON=""
for candidate in python3.12 python3.13 python3.11 python3.14 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then PYTHON="$candidate"; break; fi
done
[ -n "$PYTHON" ] || fail "需要 Python 3.11 或更高版本。可运行 brew install python@3.12"
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then fail "端口 $PORT 已被占用。可运行 PORT=9000 scripts/start.sh 换一个端口"; fi

[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
lock_hash="$(shasum backend/requirements.lock | cut -d' ' -f1)"
if [ "$(cat "$VENV/.lock-hash" 2>/dev/null || true)" != "$lock_hash" ]; then
  echo "正在安装后端依赖…"
  "$VENV/bin/python" -m ensurepip --upgrade >/dev/null 2>&1 || true
  "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check --require-hashes -r backend/requirements.lock
  echo "$lock_hash" > "$VENV/.lock-hash"
fi

if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/public frontend/index.html frontend/package-lock.json -newer frontend/dist/index.html -print -quit)" ]; then
  command -v npm >/dev/null || fail "需要 Node.js 22.12 或更高版本来构建前端。可运行 brew install node"
  echo "正在构建前端…"
  (cd frontend && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent)
fi

echo "智客 AI 已启动：http://localhost:$PORT （按 Ctrl+C 停止）"
cd backend
exec "../$VENV/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning
