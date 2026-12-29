#!/usr/bin/env bash
# 运行后端自动化测试。各测试文件使用独立的临时数据库，可同时执行。
set -uo pipefail
cd "$(dirname "$0")/../backend"
PY="../.venv/bin/python"
"$PY" -c "import pytest" 2>/dev/null || "$PY" -m pip install --quiet --disable-pip-version-check --require-hashes -r requirements-dev.lock || exit 1

logs="$(mktemp -d)"; pids=(); files=(tests/test_*.py); failed=0
for file in "${files[@]}"; do
  "$PY" -m pytest -q -p no:cacheprovider "$file" > "$logs/$(basename "$file").log" 2>&1 & pids+=($!)
done
for i in "${!pids[@]}"; do
  log="$logs/$(basename "${files[$i]}").log"
  if wait "${pids[$i]}"; then echo "通过 $(basename "${files[$i]}")：$(tail -1 "$log")"; else failed=1; echo "失败 $(basename "${files[$i]}")"; cat "$log"; fi
done
rm -rf "$logs"
exit "$failed"
