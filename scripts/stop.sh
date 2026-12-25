#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

TARGET="${1:-all}"

usage() {
  cat <<EOF
用法: $0 [all|infra|embedding|rerank|algorithm|backend|frontend]

  all        停止前端、后端、算法端、rerank 服务、embedding 服务，再停止中间件（默认；数据卷保留）
  infra      只停止中间件
  embedding  只停止 bge-m3 embedding 服务
  rerank     只停止 bge-reranker-large rerank 服务
  algorithm  只停止算法端
  backend    只停止后端
  frontend   只停止前端
EOF
}

case "$TARGET" in
  all)
    "$ROOT_DIR/frontend/scripts/stop.sh"
    "$ROOT_DIR/backend/scripts/stop.sh"
    "$ROOT_DIR/algorithm/scripts/stop.sh"
    "$ROOT_DIR/rerank_service/scripts/stop.sh"
    "$ROOT_DIR/embedding_service/scripts/stop.sh"
    "$ROOT_DIR/deploy/scripts/stop-infra.sh"
    ;;
  infra) "$ROOT_DIR/deploy/scripts/stop-infra.sh" ;;
  embedding) "$ROOT_DIR/embedding_service/scripts/stop.sh" ;;
  rerank) "$ROOT_DIR/rerank_service/scripts/stop.sh" ;;
  algorithm) "$ROOT_DIR/algorithm/scripts/stop.sh" ;;
  backend) "$ROOT_DIR/backend/scripts/stop.sh" ;;
  frontend) "$ROOT_DIR/frontend/scripts/stop.sh" ;;
  -h|--help) usage ;;
  *) usage >&2; exit 1 ;;
esac
