#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
activate_conda

start_service algorithm "$APP_DIR" \
  python -m uvicorn app.main:app --host "$ALGORITHM_HOST" --port "$ALGORITHM_PORT"
