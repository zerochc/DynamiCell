# ==============================================================================
# 简化版 Dockerfile - 仅后端服务（交易策略核心）
# ==============================================================================
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 设置工作目录
WORKDIR /app

# 设置环境变量
ENV PYTHONUNBUFFERED=1
ENV UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

# 复制 Python 项目文件
COPY python/pyproject.toml python/uv.lock ./

# 预缓存依赖
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project

# 复制完整的后端代码
COPY python/ ./

# 安装项目
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked

# 创建数据和日志目录
RUN mkdir -p /app/data /app/logs

# 暴露端口
EXPOSE 8000

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# 启动命令
CMD ["uv", "run", "python", "-m", "valuecell.server.main"]
