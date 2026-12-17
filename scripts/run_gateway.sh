#!/usr/bin/env bash
# =============================================================================
# run_gateway.sh — Tạo venv và chạy các phần của gateway (Linux / macOS / Git Bash).
#   scripts/run_gateway.sh setup     tạo gateway/.venv + cài thư viện (1 lần)
#   scripts/run_gateway.sh mock      Node M giả (Flask, http://127.0.0.1:5000)
#   scripts/run_gateway.sh gateway   chương trình gateway
#   scripts/run_gateway.sh ui        giao diện Streamlit
#   scripts/run_gateway.sh test      chạy pytest
# Mỗi lệnh chạy ở 1 terminal riêng (mock, gateway, ui chạy song song).
# Cần gateway/.env (chép từ .env.example) trước khi chạy "gateway".
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")/../gateway"

# venv trên Windows (Git Bash) có Scripts/, trên Linux/macOS có bin/
if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe; else PY=.venv/bin/python; fi

case "${1:-}" in
  setup)
    python3 -m venv --clear .venv 2>/dev/null || python -m venv --clear .venv
    if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe; else PY=.venv/bin/python; fi
    "$PY" -m pip install -r requirements-dev.txt
    [ -f .env ] || echo "Nhớ tạo .env: cp .env.example .env rồi điền NODE_M_URL, GATEWAY_TOKEN"
    ;;
  mock)    exec "$PY" mock_node_m.py ;;
  gateway)
    [ -f .env ] || { echo "Chưa có gateway/.env — chép từ .env.example và điền NODE_M_URL, GATEWAY_TOKEN"; exit 1; }
    exec "$PY" gateway.py ;;
  ui)      exec "$PY" -m streamlit run ui_app.py ;;
  test)    exec "$PY" -m pytest -q ;;
  *)
    echo "Cách dùng: scripts/run_gateway.sh {setup|mock|gateway|ui|test}"
    exit 1 ;;
esac
