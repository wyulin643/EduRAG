#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

TARGET="${1:-all}"

usage() {
  cat <<EOF
用法: $0 [all|infra|embedding|rerank|algorithm|backend|frontend]

  all        启动中间件 + embedding 服务 + rerank 服务 + 算法端 + 后端 + 前端（默认）
  infra      只启动中间件（Milvus / etcd / MinIO / Attu / Redis）
  embedding  只启动 bge-m3 embedding 服务（8003）
  rerank     只启动 bge-reranker-large rerank 服务（8004）
  algorithm  只启动算法端
  backend    只启动后端
  frontend   只启动前端
EOF
}

case "$TARGET" in
  all)
    "$ROOT_DIR/deploy/scripts/start-infra.sh"
    "$ROOT_DIR/embedding_service/scripts/start.sh"
    "$ROOT_DIR/rerank_service/scripts/start.sh"
    "$ROOT_DIR/algorithm/scripts/start.sh"
    "$ROOT_DIR/backend/scripts/start.sh"
    "$ROOT_DIR/frontend/scripts/start.sh"
    ;;
  infra) "$ROOT_DIR/deploy/scripts/start-infra.sh" ;;
  embedding) "$ROOT_DIR/embedding_service/scripts/start.sh" ;;
  rerank) "$ROOT_DIR/rerank_service/scripts/start.sh" ;;
  algorithm) "$ROOT_DIR/algorithm/scripts/start.sh" ;;
  backend) "$ROOT_DIR/backend/scripts/start.sh" ;;
  frontend) "$ROOT_DIR/frontend/scripts/start.sh" ;;
  -h|--help) usage ;;
  *) usage >&2; exit 1 ;;
esac
