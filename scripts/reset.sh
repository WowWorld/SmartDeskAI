#!/usr/bin/env bash
# 清空本地数据并恢复基准演示数据。Docker 部署请用：docker compose exec app python -m app.seed --reset
set -euo pipefail
cd "$(dirname "$0")/.."
[ -x .venv/bin/python ] || { echo "错误：请先运行一次 scripts/start.sh" >&2; exit 1; }

if [ "${1:-}" != "--yes" ]; then
  read -r -p "将清空所有会话、工单、日志和配置修改，且不能撤销。输入“重置”继续：" answer
  [ "$answer" = "重置" ] || { echo "已取消。"; exit 1; }
fi
source scripts/_env.sh
load_env
cd backend && ../.venv/bin/python -m app.seed --reset
