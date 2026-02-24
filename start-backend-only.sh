#!/bin/bash
# ==============================================================================
# 仅启动后端服务（用于调试）
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/python"

echo "🚀 启动后端服务..."
echo "📝 日志将输出到 python/valuecell/server/logs/server.log"
echo ""

# 确保依赖已安装
if [ ! -d ".venv" ]; then
    echo "📦 安装依赖..."
    uv sync
fi

# 启动后端
echo "▶️  启动中..."
AGENT_DEBUG_MODE=true uv run python -m valuecell.server.main
