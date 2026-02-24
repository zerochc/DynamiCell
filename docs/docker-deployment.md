# DynamiCell Docker 部署指南

本文档提供 DynamiCell 混合策略的 Docker 部署完整指南。

## 🚀 快速开始

### 前置要求

- Docker 20.10+
- Docker Compose 2.0+

### 1. 克隆或进入项目目录

```bash
cd d:\code\DynamiCell
```

### 2. 配置环境变量

复制并编辑 `.env` 文件：

```bash
cp .env.example .env
```

编辑 `.env`，配置必要的 API 密钥：

```env
# LLM 配置
OPENAI_API_KEY=sk-your-openai-api-key
GEMINI_API_KEY=your-gemini-api-key

# 交易所配置
BINANCE_API_KEY=your-binance-api-key
BINANCE_SECRET_KEY=your-binance-secret-key
BINANCE_TESTNET=true  # 建议先使用测试网

# 数据库（可选，默认使用 SQLite）
DATABASE_URL=sqlite:///app/data/valuecell.db
```

### 3. 构建并启动

```bash
# 构建镜像
docker-compose build

# 启动服务
docker-compose up -d

# 查看日志
docker-compose logs -f
```

### 4. 验证部署

访问 http://localhost:8000/health 检查健康状态。

---

## 📁 目录结构

```
DynamiCell/
├── Dockerfile              # 多阶段构建配置
├── docker-compose.yml      # Docker Compose 配置
├── .env                    # 环境变量（需手动创建）
├── data/                   # 持久化数据目录（自动创建）
│   └── valuecell.db        # SQLite 数据库
└── logs/                   # 日志目录（自动创建）
    └── server.log          # 应用日志
```

---

## 🔧 配置说明

### Docker Compose 主要配置

| 配置项 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `ports` | 端口映射 | 8000:8000 |
| `volumes.data` | 数据持久化 | ./data:/app/data |
| `volumes.logs` | 日志持久化 | ./logs:/app/logs |
| `deploy.resources.limits.cpus` | CPU 限制 | 2 |
| `deploy.resources.limits.memory` | 内存限制 | 2G |

### 环境变量

#### 必需环境变量
- `OPENAI_API_KEY` 或 `GEMINI_API_KEY` - LLM API 密钥
- `BINANCE_API_KEY` - 交易所 API Key
- `BINANCE_SECRET_KEY` - 交易所 Secret Key

#### 可选环境变量
- `BINANCE_TESTNET` - 是否使用测试网（默认 true）
- `DATABASE_URL` - 数据库连接字符串
- `AGENT_DEBUG_MODE` - 调试模式（默认 false）

---

## 🛠️ 常用命令

### 服务管理

```bash
# 启动服务
docker-compose up -d

# 停止服务
docker-compose down

# 重启服务
docker-compose restart

# 查看状态
docker-compose ps

# 查看日志
docker-compose logs -f

# 查看特定服务日志
docker-compose logs -f valuecell
```

### 镜像管理

```bash
# 重新构建镜像
docker-compose build --no-cache

# 拉取最新镜像
docker-compose pull

# 查看镜像
docker images | grep valuecell
```

### 数据管理

```bash
# 备份数据
tar -czf backup-$(date +%Y%m%d).tar.gz data/

# 恢复数据
tar -xzf backup-20260116.tar.gz

# 清理日志
rm -f logs/*.log
```

---

## 🐛 故障排查

### 问题 1: 容器启动失败

**检查日志**:
```bash
docker-compose logs valuecell
```

**常见原因**:
- 环境变量未配置
- 端口 8000 被占用
- 依赖安装失败

### 问题 2: API 密钥错误

**症状**: 日志中出现 "API key invalid" 错误

**解决**:
1. 检查 `.env` 文件配置
2. 确认 API 密钥有效性
3. 重启容器：`docker-compose restart`

### 问题 3: 内存不足

**症状**: 容器频繁重启或 OOM

**解决**:
编辑 `docker-compose.yml`，增加内存限制：
```yaml
deploy:
  resources:
    limits:
      memory: 4G  # 增加到 4G
```

### 问题 4: 数据库锁定

**症状**: SQLite database is locked

**解决**:
```bash
# 停止服务
docker-compose down

# 删除锁文件
rm -f data/valuecell.db-shm data/valuecell.db-wal

# 重启服务
docker-compose up -d
```

---

## 🔒 生产环境建议

### 安全配置

1. **使用环境变量文件**
   ```bash
   # 不要将 .env 提交到 Git
   echo ".env" >> .gitignore
   ```

2. **配置 HTTPS**（使用 Nginx 反向代理）
   ```nginx
   server {
       listen 443 ssl;
       server_name your-domain.com;
       
       ssl_certificate /path/to/cert.pem;
       ssl_certificate_key /path/to/key.pem;
       
       location / {
           proxy_pass http://localhost:8000;
       }
   }
   ```

3. **限制网络访问**
   ```yaml
   # docker-compose.yml
   networks:
     valuecell-network:
       driver: bridge
       internal: true  # 禁止外网访问
   ```

### 监控配置

1. **健康检查**（已内置）
   ```bash
   curl http://localhost:8000/health
   ```

2. **日志轮转**
   ```yaml
   # docker-compose.yml
   logging:
     driver: "json-file"
     options:
       max-size: "10m"
       max-file: "3"
   ```

3. **资源监控**
   ```bash
   docker stats valuecell-hybrid-strategy
   ```

---

## 📊 性能优化

### 镜像优化

- ✅ 使用多阶段构建（已实现）
- ✅ 分层缓存依赖（已实现）
- ✅ 中国镜像加速（已实现）

### 运行时优化

1. **调整资源限制**（根据实际负载）
   ```yaml
   deploy:
     resources:
       limits:
         cpus: '4'      # CPU 核心数
         memory: 4G     # 内存
   ```

2. **启用 swap（可选）**
   ```yaml
   deploy:
     resources:
       limits:
         memory: 2G
       reservations:
         memory: 512M
   ```

---

## 🌐 中国大陆优化

Dockerfile 和 docker-compose.yml 已配置中国镜像源：

- **Python**: 清华大学 PyPI 镜像
- **Bun**: npmmirror 镜像
- **Docker**: 阿里云容器镜像服务（可选）

如需使用 Docker 镜像加速：

```json
// /etc/docker/daemon.json
{
  "registry-mirrors": [
    "https://docker.mirrors.ustc.edu.cn",
    "https://registry.docker-cn.com"
  ]
}
```

---

## 📝 更新日志

### v1.0.0 (2026-01-16)
- ✅ 初始 Docker 配置
- ✅ 多阶段构建优化
- ✅ docker-compose 集成
- ✅ 健康检查和资源限制
- ✅ 中国镜像源配置

---

## 📞 技术支持

遇到问题？请查看：
- 项目文档: [README.md](../README.md)
- 混合策略配置: [hybrid-strategy-configuration.md](./hybrid-strategy-configuration.md)
- GitHub Issues: https://github.com/your-repo/DynamiCell/issues
