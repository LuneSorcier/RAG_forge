@echo off
setlocal
chcp 65001 >nul
set "APP_ROOT=%~dp0"
if "%APP_ROOT:~-1%"=="\" set "APP_ROOT=%APP_ROOT:~0,-1%"
set "PYTHONUTF8=1"
set "UV_NO_CONFIG=1"
set "UV_NO_MODIFY_PATH=1"
set "UV_PYTHON_PREFERENCE=only-managed"
set "UV_UNMANAGED_INSTALL=%APP_ROOT%\.runtime\uv"
set "UV_CACHE_DIR=%APP_ROOT%\.runtime\cache\uv"
set "UV_PYTHON_INSTALL_DIR=%APP_ROOT%\.runtime\python"
set "UV_PROJECT_ENVIRONMENT=%APP_ROOT%\.runtime\venv"
set "PLAYWRIGHT_BROWSERS_PATH=%APP_ROOT%\.runtime\ms-playwright"
set "HF_HOME=%APP_ROOT%\.runtime\models\hf"
set "FASTEMBED_CACHE_PATH=%APP_ROOT%\.runtime\models\fastembed"
if not exist "%APP_ROOT%\.runtime\uv\uv.exe" (
  if not exist "%APP_ROOT%\.runtime\uv" mkdir "%APP_ROOT%\.runtime\uv"
  powershell -ExecutionPolicy Bypass -NoProfile -Command "irm https://astral.sh/uv/0.13.12/install.ps1 | iex"
  if errorlevel 1 exit /b 1
)
pushd "%APP_ROOT%"
"%APP_ROOT%\.runtime\uv\uv.exe" sync --all-packages --frozen
if errorlevel 1 (
  popd
  exit /b 1
)
"%APP_ROOT%\.runtime\venv\Scripts\rag-forge-gate.exe" launch %*
set "EXIT_CODE=%ERRORLEVEL%"
popd
exit /b %EXIT_CODE%
