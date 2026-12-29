#!/usr/bin/env bash
# 用本机 Chrome 重新生成项目介绍 PDF 和商品封面
set -euo pipefail
cd "$(dirname "$0")"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
[ -x "$CHROME" ] || { echo "错误：未找到 Google Chrome" >&2; exit 1; }
profile="$(mktemp -d)"; trap 'rm -rf "$profile"' EXIT
base="file://$(python3 -c 'import sys,urllib.parse,os; print(urllib.parse.quote(os.getcwd()))')/src"
"$CHROME" --headless --disable-gpu --allow-file-access-from-files --user-data-dir="$profile/a" --no-pdf-header-footer --print-to-pdf="$PWD/项目介绍.pdf" "$base/intro.html" 2>/dev/null
"$CHROME" --headless --disable-gpu --allow-file-access-from-files --user-data-dir="$profile/b" --hide-scrollbars --window-size=1080,1080 --screenshot="$PWD/商品封面.png" "$base/cover.html" 2>/dev/null
echo "已生成 项目介绍.pdf 和 商品封面.png"
