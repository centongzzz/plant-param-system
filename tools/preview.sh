#!/usr/bin/env bash
# 启动程序化花瓣 Web 预览
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${1:-8770}"
PY="${PYTHON:-/opt/homebrew/bin/python3}"
echo "http://127.0.0.1:${PORT}"
exec "$PY" tools/web_preview_server.py --port "$PORT"
