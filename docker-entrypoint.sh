#!/usr/bin/env bash
# ==============================================================================
# Quant-AH Docker Container Entrypoint
# 支持模式:
#   1) 默认双服务守护 (QUANT_MODE=all): 同时运行 Web 控制台 (:8688) + live-monitor 日历复盘守护
#   2) 仅 Web 服务   (QUANT_MODE=web-only): 仅运行 FastAPI Web 实时控制台
#   3) 仅定时复盘守护 (QUANT_MODE=monitor-only): 仅运行 live-monitor 后台调度
#   4) 单次 CLI 子命令: docker run --rm quant-ah hk1347 / scan-once / pytest -v 等
# ==============================================================================
set -euo pipefail

APP_DIR="${QUANT_APP_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
HOST="${QUANT_HOST:-0.0.0.0}"
PORT="${QUANT_PORT:-8688}"
MODE="${QUANT_MODE:-all}"

mkdir -p "${APP_DIR}/data" "${APP_DIR}/reports/daily"
cd "${APP_DIR}"

OFFLINE_ARGS=()
if [[ "${QUANT_OFFLINE:-false}" == "true" || "${QUANT_OFFLINE:-0}" == "1" ]]; then
  OFFLINE_ARGS+=("--offline")
fi

# 若显式传入参数，支持直接调用 main.py 子命令或任意系统命令 (如 pytest / bash)
if [[ $# -gt 0 ]]; then
  case "$1" in
    serve)
      shift
      exec python "${APP_DIR}/main.py" serve --host "${HOST}" --port "${PORT}" \
        ${OFFLINE_ARGS[@]+"${OFFLINE_ARGS[@]}"} "$@"
      ;;
    live-monitor|morning-brief|scan-once|daily-review|backtest|us-scan|hk1347|limit-up|decision-analytics)
      exec python "${APP_DIR}/main.py" "$@"
      ;;
    *)
      exec "$@"
      ;;
  esac
fi

# 无参数启动时，按 QUANT_MODE 运行容器常驻服务
case "${MODE}" in
  web-only|web)
    echo "🚀 [Quant-AH Container] 启动轻量 Web 模式 (监听 ${HOST}:${PORT})..."
    exec python "${APP_DIR}/main.py" serve --host "${HOST}" --port "${PORT}" \
      ${OFFLINE_ARGS[@]+"${OFFLINE_ARGS[@]}"}
    ;;

  monitor-only|monitor)
    echo "🚀 [Quant-AH Container] 启动交易日历自动扫描与复盘守护模式 (live-monitor)..."
    exec python "${APP_DIR}/main.py" live-monitor ${OFFLINE_ARGS[@]+"${OFFLINE_ARGS[@]}"}
    ;;

  all|full)
    echo "🚀 [Quant-AH Container] 启动完整双服务模式 (Web ${HOST}:${PORT} + live-monitor 日历复盘守护)..."
    python "${APP_DIR}/main.py" live-monitor ${OFFLINE_ARGS[@]+"${OFFLINE_ARGS[@]}"} &
    MON_PID=$!

    python "${APP_DIR}/main.py" serve --host "${HOST}" --port "${PORT}" \
      ${OFFLINE_ARGS[@]+"${OFFLINE_ARGS[@]}"} &
    WEB_PID=$!

    shutdown() {
      echo "🛑 [Quant-AH Container] 收到退出信号，正在平滑停止服务..."
      kill -TERM "${WEB_PID}" "${MON_PID}" 2>/dev/null || true
      wait "${WEB_PID}" "${MON_PID}" 2>/dev/null || true
      exit 0
    }
    trap shutdown SIGTERM SIGINT SIGQUIT

    # 任一核心常驻进程异常退出时，同步停止另一进程并返回对应退出码，交由容器重启策略接管
    set +e
    if (( BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 3) )); then
      wait -n "${WEB_PID}" "${MON_PID}"
      EXIT_CODE=$?
    else
      EXIT_CODE=0
      while kill -0 "${WEB_PID}" 2>/dev/null && kill -0 "${MON_PID}" 2>/dev/null; do
        sleep 1
      done
    fi
    echo "⚠️ [Quant-AH Container] 检测到子进程退出 (code=${EXIT_CODE})，正在清理其余进程..."
    kill -TERM "${WEB_PID}" "${MON_PID}" 2>/dev/null || true
    wait "${WEB_PID}" "${MON_PID}" 2>/dev/null || true
    exit "${EXIT_CODE}"
    ;;

  *)
    echo "❌ 未知的 QUANT_MODE='${MODE}'，可选值: all | web-only | monitor-only" >&2
    exit 1
    ;;
esac
