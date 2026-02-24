# DynamiCell 混合策略 - 快速启动指南

## 🚀 推荐：仅启动后端（避免依赖问题）

### Windows (PowerShell)
```powershell
cd D:\code\DynamiCell
.\start-backend-only.bat
```

### Linux/Mac
```bash
cd /path/to/DynamiCell
chmod +x start-backend-only.sh
./start-backend-only.sh
```

### 或手动启动
```bash
cd python
uv sync
uv run python -m valuecell.server.main
```

访问：http://localhost:8000/health

---

## 🐳 Docker 部署（推荐生产环境）

```bash
# 构建并启动
docker-compose up --build -d

# 查看日志
docker-compose logs -f

# 停止
docker-compose down
```

---

## 📝 配置

编辑 `.env` 文件：
```env
# LLM 配置
OPENAI_API_KEY=sk-xxx
GEMINI_API_KEY=xxx

# 交易所配置
BINANCE_API_KEY=xxx
BINANCE_SECRET_KEY=xxx
BINANCE_TESTNET=true

# 混合策略配置（在创建策略时设置）
# hybrid_strategy_enabled=true
# ai_prediction_interval_sec=300
```

---

## 🔧 常见问题

### 问题：前端端口占用（Port 1420 in use）
**解决**：仅启动后端服务
```bash
./start-backend-only.sh
```

### 问题：模块缺失（ModuleNotFoundError）
**解决**：重新同步依赖
```bash
cd python
uv sync --reload
```

### 问题：Docker 构建失败
**解决**：清理缓存重新构建
```bash
docker-compose down -v
docker-compose build --no-cache
docker-compose up -d
```

---

## 📚 文档索引

- [混合策略配置指南](docs/hybrid-strategy-configuration.md)
- [Docker 部署文档](docs/docker-deployment.md)
- [实施总结](walkthrough.md)

---

## ✅ 验证部署

```bash
# 检查健康状态
curl http://localhost:8000/health

# 查看API文档
curl http://localhost:8000/docs
```
