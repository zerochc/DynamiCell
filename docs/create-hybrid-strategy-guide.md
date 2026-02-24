# 通过 API 创建混合策略

由于前端 UI 暂未添加混合策略配置选项，你可以通过以下方式创建：

## 🚀 方案 1：使用 Python 脚本（推荐）

```bash
# 1. 编辑配置
vim scripts/create-hybrid-strategy.py
# 修改 API Key 等配置

# 2. 运行脚本
python scripts/create-hybrid-strategy.py
```

## 🌐 方案 2：使用 curl 命令

```bash
curl -X POST http://localhost:8000/api/strategy-agent/start \
  -H "Content-Type: application/json" \
  -d '{
    "llm_model_config": {
      "provider": "openai",
      "model_id": "gpt-4",
      "api_key": "YOUR_API_KEY"
    },
    "exchange_config": {
      "exchange_id": "binance",
      "trading_mode": "LIVE",
      "market_type": "SWAP",
      "api_key": "YOUR_BINANCE_API_KEY",
      "secret_key": "YOUR_BINANCE_SECRET",
      "testnet": true
    },
    "trading_config": {
      "symbols": ["SOL/USDT"],
      "initial_capital": 1000,
      "max_leverage": 5,
      "decide_interval": 60,
      "hybrid_strategy_enabled": true,
      "ai_prediction_interval_sec": 300,
      "ai_min_confidence": 0.7
    },
    "strategy_agent_request": {
      "name": "混合策略测试",
      "description": "AI预测+网格执行"
    }
  }'
```

## 📝 方案 3：修改前端（长期方案）

需要修改 `frontend/src/components/valuecell/form/trading-strategy-form.tsx`，添加以下字段：

```tsx
{/* 混合策略配置 */}
<form.AppField name="hybrid_strategy_enabled">
  {(field) => (
    <field.SwitchField
      label="启用混合策略 (AI预测+网格)"
    />
  )}
</form.AppField>

{/* 仅在启用混合策略时显示 */}
<form.Subscribe selector={(state) => state.values.hybrid_strategy_enabled}>
  {(enabled) => enabled && (
    <>
      <form.AppField name="ai_prediction_interval_sec">
        {(field) => (
          <field.NumberField
            label="AI 预测间隔 (秒)"
            placeholder="300"
          />
        )}
      </form.AppField>
      
      <form.AppField name="ai_min_confidence">
        {(field) => (
          <field.NumberField
            label="AI 最低置信度"
            placeholder="0.7"
            step={0.1}
          />
        )}
      </form.AppField>
    </>
  )}
</form.Subscribe>
```

---

## ⚡ 快速开始（推荐方案 1）

1. **编辑脚本**：
   ```bash
   code scripts/create-hybrid-strategy.py
   ```

2. **修改配置**：
   - `api_key`: 你的 OpenAI/Gemini API Key
   - `api_key/secret_key`: Binance API 密钥
   - `symbols`: 交易对
   - `initial_capital`: 初始资金

3. **运行**：
   ```bash
   python scripts/create-hybrid-strategy.py
   ```

4. **验证**：
   - 前端查看：http://localhost:3000/agent
   - 后端日志：`docker-compose logs -f`

---

## 📋 配置参数说明

| 参数 | 必填 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `hybrid_strategy_enabled` | ✅ | `false` | 启用混合策略 |
| `ai_prediction_interval_sec` | ❌ | `300` | AI 预测间隔（秒） |
| `ai_min_confidence` | ❌ | `0.7` | AI 最低置信度 |
| `retry_interval_sec` | ❌ | `10` | 重试间隔 |

**关键点**：只要设置 `hybrid_strategy_enabled: true`，后端就会自动使用混合策略！
