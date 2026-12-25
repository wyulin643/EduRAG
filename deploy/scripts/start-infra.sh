#!/usr/bin/env bash
set -euo pipefail
DEPLOY_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DEPLOY_DIR"

echo "[infra] 启动中间件（Milvus / etcd / MinIO / Attu / Redis）..."
docker compose up -d --wait --wait-timeout 180
docker compose ps
