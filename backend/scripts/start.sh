#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
activate_conda

start_service backend "$APP_DIR" \
  python -m uvicorn app.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT"
