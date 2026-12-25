#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "$0")/lib.sh"

echo "=== 中间件 (docker compose) ==="
"$ROOT_DIR/deploy/scripts/status-infra.sh" || true

echo
echo "=== 应用服务 ==="
for name in embedding rerank algorithm backend frontend; do
  if is_running "$name"; then
    echo "[$name] 运行中 (PID $(cat "$RUN_DIR/$name.pid"))"
  else
    echo "[$name] 未运行"
  fi
done

echo
echo "=== 健康检查 ==="
check() {
  local name="$1" url="$2"
  printf "%-12s %-32s " "$name" "$url"
  if curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then
    echo "OK"
  else
    echo "不可用"
  fi
}
check embedding "http://127.0.0.1:$EMBEDDING_PORT/health"
check rerank "http://127.0.0.1:$RERANK_PORT/health"
check algorithm "http://127.0.0.1:$ALGORITHM_PORT/health"
check backend "http://127.0.0.1:$BACKEND_PORT/health"
