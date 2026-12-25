#!/usr/bin/env bash
# 公共变量与工具函数，被 scripts/*.sh 和各服务 scripts/*.sh source

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# 加载 .env（如果存在）
if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi

LOG_DIR="$ROOT_DIR/logs"
RUN_DIR="$ROOT_DIR/.run"
mkdir -p "$LOG_DIR" "$RUN_DIR"

# 默认值（可在 .env 中覆盖）
: "${BACKEND_HOST:=0.0.0.0}"
: "${BACKEND_PORT:=8080}"
: "${ALGORITHM_HOST:=0.0.0.0}"
: "${ALGORITHM_PORT:=8001}"
: "${EMBEDDING_HOST:=0.0.0.0}"
: "${EMBEDDING_PORT:=8003}"
: "${RERANK_HOST:=0.0.0.0}"
: "${RERANK_PORT:=8004}"
: "${FRONTEND_PORT:=5173}"
: "${CONDA_ENV:=EduRAG}"
: "${CONDA_SH:=${HOME}/miniconda3/etc/profile.d/conda.sh}"

# 激活 conda 环境
activate_conda() {
  if [[ ! -f "$CONDA_SH" ]]; then
    echo "[error] 找不到 conda 初始化脚本: $CONDA_SH" >&2
    echo "        请检查 .env 中的 CONDA_SH 配置" >&2
    return 1
  fi
  # shellcheck disable=SC1090
  source "$CONDA_SH"
  conda activate "$CONDA_ENV"
}

# 判断服务是否在运行
is_running() {
  local name="$1" pid_file="$RUN_DIR/$1.pid"
  [[ -f "$pid_file" ]] && kill -0 "$(cat "$pid_file")" 2>/dev/null
}

# 后台启动一个进程，写入 PID 文件并记录日志
# 用法: start_service <name> <workdir> <command...>
start_service() {
  local name="$1" workdir="$2"; shift 2
  local pid_file="$RUN_DIR/$name.pid" log_file="$LOG_DIR/$name.log"

  if is_running "$name"; then
    echo "[$name] 已在运行 (PID $(cat "$pid_file"))，跳过"
    return 0
  fi

  echo "[$name] 启动中 ... 日志: $log_file"
  (
    cd "$workdir" || exit 1
    nohup "$@" >>"$log_file" 2>&1 </dev/null &
    echo $! >"$pid_file"
  )
  sleep 1
  if is_running "$name"; then
    echo "[$name] 已启动 (PID $(cat "$pid_file"))"
  else
    echo "[$name] 启动失败，最近日志:" >&2
    tail -n 20 "$log_file" >&2 2>/dev/null || true
    rm -f "$pid_file"
    return 1
  fi
}

# 停止服务
stop_service() {
  local name="$1"
  local pid_file="$RUN_DIR/$name.pid"
  if ! is_running "$name"; then
    echo "[$name] 未在运行"
    rm -f "$pid_file"
    return 0
  fi

  local pid children
  pid="$(cat "$pid_file")"
  echo "[$name] 停止中 (PID $pid) ..."
  children="$(pgrep -P "$pid" 2>/dev/null || true)"
  kill "$pid" $children 2>/dev/null || true
  for _ in {1..20}; do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.5
  done
  if kill -0 "$pid" 2>/dev/null; then
    echo "[$name] 强制结束"
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$pid_file"
  echo "[$name] 已停止"
}
