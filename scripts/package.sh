#!/usr/bin/env bash
# 打包交付物：dist/SmartDeskAI-v1.0.zip。只包含已提交到 Git 的文件，不会带上 .env、数据库和依赖目录。
set -euo pipefail
cd "$(dirname "$0")/.."
[ -z "$(git status --porcelain)" ] || { echo "错误：有未提交的改动，请先提交再打包" >&2; exit 1; }
mkdir -p dist
git archive --format=zip --prefix=SmartDeskAI-v1.0/ -o dist/SmartDeskAI-v1.0.zip HEAD
echo "已生成 dist/SmartDeskAI-v1.0.zip（$(du -h dist/SmartDeskAI-v1.0.zip | cut -f1 | tr -d ' ')，提交 $(git rev-parse --short HEAD)）"
