@echo off
REM ==============================================================================
REM 仅启动后端服务（Windows）
REM ==============================================================================

echo 🚀 启动后端服务...
echo 📝 日志将输出到 python\valuecell\server\logs\server.log
echo.

cd /d "%~dp0python"

REM 确保依赖已安装
if not exist ".venv" (
    echo 📦 安装依赖...
    uv sync
)

REM 启动后端
echo ▶️  启动中...
set AGENT_DEBUG_MODE=true
uv run python -m valuecell.server.main
