#!/bin/bash
# ==============================================================================
# DynamiCell Docker 快速部署脚本 v2（简化版 - 仅后端）
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info() { echo -e "${GREEN}[INFO]${NC} $*"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; }
success() { echo -e "${GREEN}[SUCCESS]${NC} $*"; }

check_docker() {
    if ! command -v docker &> /dev/null; then
        error "Docker 未安装"
        exit 1
    fi
    if ! command -v docker-compose &> /dev/null; then
        error "Docker Compose 未安装"
        exit 1
    fi
    success "Docker 环境检查通过"
}

check_env() {
    if [ ! -f .env ]; then
        warn ".env 文件不存在"
        if [ -f .env.example ]; then
            cp .env.example .env
            warn "已创建 .env，请配置 API 密钥："
            warn "  - OPENAI_API_KEY 或 GEMINI_API_KEY"
            warn "  - BINANCE_API_KEY 和 BINANCE_SECRET_KEY"
            read -p "继续部署? (y/n) " -n 1 -r
            echo
            if [[ ! $REPLY =~ ^[Yy]$ ]]; then
                exit 1
            fi
        fi
    fi
}

create_dirs() {
    mkdir -p data logs
}

build() {
    info "构建 Docker 镜像..."
    docker-compose build
    success "构建完成"
}

start() {
    info "启动服务..."
    docker-compose up -d
    success "服务已启动"
}

logs() {
    docker-compose logs -f
}

stop() {
    info "停止服务..."
    docker-compose down
    success "服务已停止"
}

status() {
    docker-compose ps
    echo ""
    docker stats --no-stream valuecell-hybrid-strategy 2>/dev/null || echo "容器未运行"
}

health() {
    sleep 5
    if curl -f http://localhost:8000/health 2>/dev/null; then
        success "健康检查: OK"
    else
        error "健康检查失败"
        exit 1
    fi
}

case "${1:-}" in
    build) check_docker && create_dirs && build ;;
    start) check_docker && check_env && create_dirs && start && health ;;
    stop) stop ;;
    restart) stop && start ;;
    logs) logs ;;
    status) status ;;
    health) health ;;
    deploy)
        check_docker
        check_env
        create_dirs
        build
        start
        info "等待服务启动..."
        sleep 10
        health
        success "=========================================="
        success "  部署完成！"
        success "=========================================="
        info "访问: http://localhost:8000/health"
        info "日志: ./deploy-docker.sh logs"
        ;;
    *)
        echo "用法: $0 {deploy|build|start|stop|restart|logs|status|health}"
        exit 1
        ;;
esac
