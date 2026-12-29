#!/usr/bin/env bash
# ==============================================================================
# Quant-AH 一键启动 / 一键退出 / 状态检查 / 重启 管理脚本
# 用法:
#   ./quant.sh start [--web-only] [--hk1347-only] [--us-short-only] [--no-open] [--offline]
#   ./quant.sh stop
#   ./quant.sh restart [--web-only] [--hk1347-only] [--us-short-only] [--no-open] [--offline]
#   ./quant.sh status
#   ./quant.sh logs
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_BASE="${QUANT_RUNTIME_DIR:-/tmp/quant-ah}"
RUN_DIR="${RUNTIME_BASE}/pids"
LOG_DIR="${RUNTIME_BASE}/logs"
WEB_PID_FILE="${RUN_DIR}/web_server.pid"
MON_PID_FILE="${RUN_DIR}/live_monitor.pid"
WEB_LOG_FILE="${LOG_DIR}/web_server.log"
MON_LOG_FILE="${LOG_DIR}/live_monitor.log"

HOST="${QUANT_HOST:-127.0.0.1}"
PORT="${QUANT_PORT:-8688}"
CONDA_ENV="${QUANT_CONDA_ENV:-d2l}"

mkdir -p "${RUN_DIR}" "${LOG_DIR}"

# 解析 Python 解释器路径（兼顾新电脑本地 .venv/venv、Conda 环境与当前激活环境）
resolve_python() {
  if [[ -n "${QUANT_PYTHON:-}" && -x "${QUANT_PYTHON}" ]]; then
    echo "${QUANT_PYTHON}"
    return 0
  fi
  local candidates=(
    "${ROOT_DIR}/.venv/bin/python"
    "${ROOT_DIR}/venv/bin/python"
    "${HOME}/.conda/envs/${CONDA_ENV}/bin/python"
    "/opt/miniconda3/envs/${CONDA_ENV}/bin/python"
    "/opt/anaconda3/envs/${CONDA_ENV}/bin/python"
    "${HOME}/miniconda3/envs/${CONDA_ENV}/bin/python"
    "${HOME}/anaconda3/envs/${CONDA_ENV}/bin/python"
  )
  if [[ -n "${VIRTUAL_ENV:-}" ]]; then
    candidates=("${VIRTUAL_ENV}/bin/python" "${candidates[@]}")
  fi
  for c in "${candidates[@]}"; do
    if [[ -x "${c}" ]]; then
      echo "${c}"
      return 0
    fi
  done
  if command -v conda >/dev/null 2>&1; then
    local env_py
    env_py="$(conda run -n "${CONDA_ENV}" python -c 'import sys; print(sys.executable)' 2>/dev/null | tail -n 1 || true)"
    if [[ -n "${env_py}" && -x "${env_py}" ]]; then
      echo "${env_py}"
      return 0
    fi
  fi
  if [[ -n "${CONDA_PREFIX:-}" && -x "${CONDA_PREFIX}/bin/python" ]]; then
    echo "${CONDA_PREFIX}/bin/python"
    return 0
  fi
  if command -v python3 >/dev/null 2>&1; then
    command -v python3
    return 0
  fi
  echo "ERROR: 未找到可用的 Python 解释器（请先创建 .venv 或 Conda 环境并执行 pip install -r requirements.txt）。" >&2
  exit 1
}

is_pid_alive() {
  local pid="$1"
  [[ -n "${pid}" && "${pid}" =~ ^[0-9]+$ ]] && kill -0 "${pid}" 2>/dev/null
}

stop_single_pid() {
  local pid="$1"
  local label="$2"
  if ! is_pid_alive "${pid}"; then
    return 0
  fi
  echo "⏹️  正在停止 ${label} (PID: ${pid})..."
  kill "${pid}" 2>/dev/null || true
  for _ in {1..15}; do
    if ! is_pid_alive "${pid}"; then
      return 0
    fi
    sleep 0.2
  done
  echo "⚠️  ${label} (PID: ${pid}) 未及时响应 SIGTERM，执行强制清理..."
  kill -9 "${pid}" 2>/dev/null || true
}

do_stop() {
  echo "🛑 【Quant-AH】正在一键退出系统及清理所有后台服务..."

  # 1) 优先按 PID 文件停止受管进程
  if [[ -f "${WEB_PID_FILE}" ]]; then
    stop_single_pid "$(cat "${WEB_PID_FILE}" 2>/dev/null || true)" "Web 实时控制台服务"
    rm -f "${WEB_PID_FILE}"
  fi

  if [[ -f "${MON_PID_FILE}" ]]; then
    stop_single_pid "$(cat "${MON_PID_FILE}" 2>/dev/null || true)" "live-monitor 自动扫描复盘守护进程"
    rm -f "${MON_PID_FILE}"
  fi

  # 2) 精确排查并清理监听在指定端口上的残留服务端进程（严格限定 LISTEN 状态，绝不误伤浏览器连接）
  if command -v lsof >/dev/null 2>&1; then
    local listen_pids
    listen_pids="$(lsof -tiTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null || true)"
    for lpid in ${listen_pids}; do
      stop_single_pid "${lpid}" "占用端口 ${PORT} 的残留服务进程"
    done
  fi

  # 3) 兜底清理当前项目目录下手动启动的 main.py serve / live-monitor 后台进程
  local orphan_pids
  orphan_pids="$(ps -axo pid=,command= | awk -v root="${ROOT_DIR}" '
    ($0 ~ "main\\.py (serve|live-monitor)") && ($0 !~ "awk") { print $1 }
  ' || true)"
  for opid in ${orphan_pids}; do
    stop_single_pid "${opid}" "Quant-AH 残留后台进程"
  done

  sleep 0.3
  if command -v lsof >/dev/null 2>&1 && [[ -n "$(lsof -tiTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null || true)" ]]; then
    echo "❌ 警告：端口 ${PORT} 仍被占用，请运行 lsof -iTCP:${PORT} -sTCP:LISTEN 检查。"
    exit 1
  fi

  echo "✅ 所有后台服务已彻底安全退出，端口 ${PORT} 已完全释放。"
}

do_start() {
  local web_only=false
  local auto_open=true
  local hk1347_only=false
  local us_short_only=false
  local a_hype_only=false
  local extra_args=()

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --web-only)
        web_only=true
        shift
        ;;
      --hk1347-only)
        web_only=true
        hk1347_only=true
        shift
        ;;
      --us-short-only)
        web_only=true
        us_short_only=true
        shift
        ;;
      --a-hype-only)
        web_only=true
        a_hype_only=true
        shift
        ;;
      --no-open)
        auto_open=false
        shift
        ;;
      --offline)
        extra_args+=("--offline")
        shift
        ;;
      *)
        echo "未知参数: $1" >&2
        exit 1
        ;;
    esac
  done

  # 启动前先清理旧残留进程，彻底杜绝旧路由占端口问题
  if command -v lsof >/dev/null 2>&1 && [[ -n "$(lsof -tiTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null || true)" ]]; then
    echo "ℹ️  检测到端口 ${PORT} 已有旧服务运行，正在自动清理并热替换..."
    do_stop
  elif [[ -f "${WEB_PID_FILE}" || -f "${MON_PID_FILE}" ]]; then
    do_stop
  fi

  local py_bin
  py_bin="$(resolve_python)"
  echo "🚀 【Quant-AH】正在后台启动服务 (Python: ${py_bin})..."

  # 1) 启动 FastAPI Web 控制台与实时行情 API（忽略 SIGHUP，关闭终端窗口也不会中断后台服务）
  trap '' HUP
  cd "${ROOT_DIR}"
  "${py_bin}" "${ROOT_DIR}/main.py" serve --host "${HOST}" --port "${PORT}" ${extra_args[@]+"${extra_args[@]}"} \
    >> "${WEB_LOG_FILE}" 2>&1 < /dev/null &
  local web_pid=$!
  echo "${web_pid}" > "${WEB_PID_FILE}"

  # 2) 启动按 A/H 交易日历运行的后台自动扫描与收盘+30m复盘守护进程（除非指定 --web-only / --hk1347-only）
  local mon_pid=""
  if [[ "${web_only}" == "false" ]]; then
    "${py_bin}" "${ROOT_DIR}/main.py" live-monitor ${extra_args[@]+"${extra_args[@]}"} \
      >> "${MON_LOG_FILE}" 2>&1 < /dev/null &
    mon_pid=$!
    echo "${mon_pid}" > "${MON_PID_FILE}"
  fi

  # 3) 等待 /api/status 健康检查就绪
  local ready=false
  for _ in {1..25}; do
    if curl -fsS "http://${HOST}:${PORT}/api/status" >/dev/null 2>&1; then
      ready=true
      break
    fi
    sleep 0.4
  done

  if [[ "${ready}" != "true" ]]; then
    echo "❌ Web 服务启动超时，请检查日志: ${WEB_LOG_FILE}"
    tail -n 20 "${WEB_LOG_FILE}" 2>/dev/null || true
    exit 1
  fi

  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "✅ Quant-AH 系统已一键启动成功！"
  echo "  • Web 服务进程     : PID ${web_pid} (监听 http://${HOST}:${PORT})"
  if [[ -n "${mon_pid}" ]]; then
    echo "  • 日历复盘守护进程 : PID ${mon_pid} (08:45早报 / 盘中扫描 / 收盘+30m自动复盘)"
  else
    echo "  • 日历复盘守护进程 : 未启动 (轻量 Web 模式)"
  fi
  echo "  • 主多市场控制台   : http://${HOST}:${PORT}/"
  echo "  • A股放量涨停买点  : http://${HOST}:${PORT}/a-hype   (炒作因子+放量+涨停定制买点)"
  echo "  • 华虹宏力专属页   : http://${HOST}:${PORT}/hk1347  (含0延迟报价+买卖点位弹窗提醒)"
  echo "  • 美股高位做空页   : http://${HOST}:${PORT}/us-short  (90只高弹性美股+三风格一键切换)"
  echo "  • 运行日志查看     : ./quant.sh logs  (目录: ${LOG_DIR})"
  echo "  • 一键退出命令     : ./quant.sh stop"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

  if [[ "${auto_open}" == "true" ]] && command -v open >/dev/null 2>&1; then
    if [[ "${hk1347_only}" == "true" ]]; then
      open "http://${HOST}:${PORT}/hk1347" >/dev/null 2>&1 || true
    elif [[ "${us_short_only}" == "true" ]]; then
      open "http://${HOST}:${PORT}/us-short" >/dev/null 2>&1 || true
    elif [[ "${a_hype_only}" == "true" ]]; then
      open "http://${HOST}:${PORT}/a-hype" >/dev/null 2>&1 || true
    else
      open "http://${HOST}:${PORT}/" >/dev/null 2>&1 || true
      open "http://${HOST}:${PORT}/a-hype" >/dev/null 2>&1 || true
      open "http://${HOST}:${PORT}/hk1347" >/dev/null 2>&1 || true
      open "http://${HOST}:${PORT}/us-short" >/dev/null 2>&1 || true
    fi
  fi
}

do_status() {
  echo "📊 【Quant-AH 后台服务运行状态】"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

  local web_pid=""
  if [[ -f "${WEB_PID_FILE}" ]]; then
    web_pid="$(cat "${WEB_PID_FILE}" 2>/dev/null || true)"
  fi
  if ! is_pid_alive "${web_pid}" && command -v lsof >/dev/null 2>&1; then
    web_pid="$(lsof -tiTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null | head -n 1 || true)"
  fi

  if is_pid_alive "${web_pid}"; then
    echo "  🟢 Web 实时控制台 (:8688) : 运行中 (PID: ${web_pid})"
    local health
    health="$(curl -fsS "http://${HOST}:${PORT}/api/status" 2>/dev/null || true)"
    if [[ -n "${health}" ]]; then
      echo "     ├─ 健康检查 /api/status : ${health}"
      echo "     ├─ 主控制台入口         : http://${HOST}:${PORT}/"
      echo "     ├─ A股放量涨停买点页    : http://${HOST}:${PORT}/a-hype"
      echo "     ├─ 华虹宏力专属页       : http://${HOST}:${PORT}/hk1347"
      echo "     └─ 美股高位做空页       : http://${HOST}:${PORT}/us-short"
    fi
  else
    echo "  ⚪ Web 实时控制台 (:8688) : 未运行"
  fi

  local mon_pid=""
  if [[ -f "${MON_PID_FILE}" ]]; then
    mon_pid="$(cat "${MON_PID_FILE}" 2>/dev/null || true)"
  fi
  if ! is_pid_alive "${mon_pid}"; then
    mon_pid="$(ps -axo pid=,command= | awk '$0 ~ "main\\.py live-monitor" && $0 !~ "awk" { print $1; exit }' || true)"
  fi

  if is_pid_alive "${mon_pid}"; then
    echo "  🟢 日历守护进程 live-monitor: 运行中 (PID: ${mon_pid})"
  else
    echo "  ⚪ 日历守护进程 live-monitor: 未运行"
  fi
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
}

do_logs() {
  echo "📜 正在实时追踪日志 (按 Ctrl+C 仅退出日志查看，不影响后台服务)..."
  touch "${WEB_LOG_FILE}" "${MON_LOG_FILE}"
  tail -n 40 -f "${WEB_LOG_FILE}" "${MON_LOG_FILE}"
}

ACTION="${1:-status}"
shift || true

case "${ACTION}" in
  start)
    do_start "$@"
    ;;
  stop|exit|down)
    do_stop
    ;;
  restart|reload)
    do_stop
    do_start "$@"
    ;;
  status)
    do_status
    ;;
  logs|log)
    do_logs
    ;;
  *)
    echo "用法: ./quant.sh {start|stop|restart|status|logs} [--web-only] [--hk1347-only] [--us-short-only] [--no-open] [--offline]"
    exit 1
    ;;
esac
