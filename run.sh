#!/usr/bin/env bash
set -euo pipefail
APP_ROOT="$(cd "$(dirname "$0")" && pwd)"
export PYTHONUTF8=1
export UV_NO_CONFIG=1
export UV_NO_MODIFY_PATH=1
export UV_PYTHON_PREFERENCE=only-managed
export UV_UNMANAGED_INSTALL="$APP_ROOT/.runtime/uv"
export UV_CACHE_DIR="$APP_ROOT/.runtime/cache/uv"
export UV_PYTHON_INSTALL_DIR="$APP_ROOT/.runtime/python"
export UV_PROJECT_ENVIRONMENT="$APP_ROOT/.runtime/venv"
export PLAYWRIGHT_BROWSERS_PATH="$APP_ROOT/.runtime/ms-playwright"
export HF_HOME="$APP_ROOT/.runtime/models/hf"
export FASTEMBED_CACHE_PATH="$APP_ROOT/.runtime/models/fastembed"
if [ ! -x "$APP_ROOT/.runtime/uv/uv" ]; then
  mkdir -p "$APP_ROOT/.runtime/uv"
  curl -LsSf https://astral.sh/uv/0.13.12/install.sh | sh
fi
cd "$APP_ROOT"
"$APP_ROOT/.runtime/uv/uv" sync --all-packages --frozen
exec "$APP_ROOT/.runtime/venv/bin/rag-forge-gate" launch "$@"
