#!/usr/bin/env bash
set -euo pipefail
DEPLOY_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DEPLOY_DIR"

echo "[infra] 停止中间件（数据卷保留在 deploy/volumes 与 docker 命名卷中）..."
docker compose down
