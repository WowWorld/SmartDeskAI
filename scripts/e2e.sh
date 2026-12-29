#!/usr/bin/env bash
# 浏览器端到端测试。启动 4 个互不影响的临时实例并行执行，不会碰到本地演示数据。
# 需要：已运行过 scripts/start.sh（有依赖和前端构建产物），以及本机安装了 Google Chrome。
set -uo pipefail
cd "$(dirname "$0")/.."
[ -f frontend/dist/index.html ] && [ -x .venv/bin/python ] || { echo "错误：请先运行一次 scripts/start.sh" >&2; exit 1; }
[ -d e2e/node_modules ] || (cd e2e && npm ci --no-audit --no-fund --loglevel=error) || exit 1

SHARDS=4; BASE_PORT="${E2E_PORT:-8610}"
work="$(mktemp -d)"; servers=(); tests=(); failed=0
cleanup() { for pid in "${servers[@]}"; do kill "$pid" 2>/dev/null; done; wait 2>/dev/null; rm -rf "$work"; }
trap cleanup EXIT
rm -rf e2e/results; mkdir -p e2e/results test-records/screenshots

for i in $(seq "$SHARDS"); do
  port=$((BASE_PORT + i))
  (cd backend && exec env APP_MODE=offline DB_PATH="$work/$i.db" ../.venv/bin/python -m uvicorn app.main:app --port "$port" --log-level warning) & servers+=($!)
done
for i in $(seq "$SHARDS"); do
  port=$((BASE_PORT + i))
  for _ in $(seq 100); do curl -sf "http://127.0.0.1:$port/api/health" >/dev/null && break; sleep 0.2; done
  (cd e2e && SHARD="$i" BASE_URL="http://127.0.0.1:$port" npx playwright test --shard="$i/$SHARDS") > "$work/$i.log" 2>&1 & tests+=($!)
done
for pid in "${tests[@]}"; do wait "$pid" || failed=1; done
for i in $(seq "$SHARDS"); do cat "$work/$i.log"; done
exit "$failed"
