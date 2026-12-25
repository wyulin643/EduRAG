#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"

if [[ -f "$APP_DIR/package.json" && -d "$APP_DIR/node_modules" ]]; then
  start_service frontend "$APP_DIR" npm run dev -- --host --port "$FRONTEND_PORT"
elif [[ -f "$APP_DIR/index.html" ]]; then
  start_service frontend "$APP_DIR" python3 -m http.server "$FRONTEND_PORT" --bind 0.0.0.0
else
  echo "[frontend] 未找到前端文件（index.html 或 package.json），跳过。"
  exit 0
fi
