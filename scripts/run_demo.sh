#!/usr/bin/env bash
set -euo pipefail

# One-click zero-hardware startup for BadEject hub + physics simulator + Web console
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[错误] 未找到 python3，请先安装 Python 3.10+"
  exit 1
fi

PORT="${BADEJECT_HTTP_PORT:-8000}"

echo "============================================================"
echo "  BadEject 智能羽毛球发球与四端协同中控正在启动..."
echo "  本机浏览器打开:        http://localhost:${PORT}"
if command -v hostname >/dev/null 2>&1; then
  LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
  if [[ -n "${LAN_IP}" ]]; then
    echo "  手机/平板同Wi-Fi打开:  http://${LAN_IP}:${PORT}"
  fi
fi
echo "  按 Ctrl+C 即可停止服务"
echo "============================================================"

exec python3 -m uvicorn backend.app:app --host 0.0.0.0 --port "${PORT}" --ws wsproto
