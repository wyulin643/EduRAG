#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
activate_conda

start_service rerank "$APP_DIR" \
  python -m uvicorn app.main:app --host "$RERANK_HOST" --port "$RERANK_PORT"

# 启动时加载模型约 10~15s，轮询 /health 等就绪
for _ in {1..120}; do
  if curl -fsS --max-time 2 "http://127.0.0.1:$RERANK_PORT/health" >/dev/null 2>&1; then
    echo "[rerank] 服务就绪 (http://127.0.0.1:$RERANK_PORT)"
    exit 0
  fi
  if ! is_running rerank; then
    echo "[rerank] 进程已退出，最近日志:" >&2
    tail -n 20 "$LOG_DIR/rerank.log" >&2 2>/dev/null || true
    exit 1
  fi
  sleep 0.5
done

echo "[rerank] 等待就绪超时（60s），请查看 $LOG_DIR/rerank.log" >&2
exit 1
