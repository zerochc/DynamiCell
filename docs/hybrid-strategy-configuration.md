# 混合策略配置示例

本文档提供混合策略的配置示例和说明。

## 基础配置示例

```python
from valuecell.agents.common.trading.models import (
    ExchangeConfig,
    LLMModelConfig,
    MarketType,
    TradingConfig,
    TradingMode,
    UserRequest,
)

# 创建混合策略配置
request = UserRequest(
    # LLM 配置
    llm_model_config=LLMModelConfig(
        provider="openai",
        model_id="gpt-4",
        api_key="YOUR_API_KEY",
    ),
    
    # 交易所配置
    exchange_config=ExchangeConfig(
        exchange_id="binance",
        trading_mode=TradingMode.LIVE,  # 或 TradingMode.VIRTUAL
        market_type=MarketType.SWAP,
        api_key="YOUR_BINANCE_API_KEY",
        secret_key="YOUR_BINANCE_SECRET",
        testnet=True,  # 建议先在测试网验证
    ),
    
    # 交易策略配置
    trading_config=TradingConfig(
        # 基础配置
        symbols=["BTC/USDT", "ETH/USDT", "SOL/USDT"],
        initial_capital=1000.0,
        max_leverage=5.0,
        decide_interval=60,  # 决策周期：60秒
        
        # 混合策略专用配置 ⭐
        hybrid_strategy_enabled=True,  # 启用混合策略
        ai_prediction_interval_sec=300,  # AI 预测间隔：5分钟
        ai_min_confidence=0.7,  # AI 最低置信度：70%
        retry_interval_sec=10,  # 重试间隔：10秒
        
        # 止盈止损配置
        take_profit_pct=22.0,
        stop_loss_pct=-20.0,
        
        # 分批止盈配置
        partial_tp_enabled=True,
        partial_tp_threshold_pct=15.0,
        partial_tp_close_ratio=0.3,
        trailing_stop_drawdown_pct=3.0,
    ),
)
```

---

## 配置参数详解

### 混合策略核心参数

| 参数 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `hybrid_strategy_enabled` | bool | `False` | 是否启用混合策略（AI预测+网格执行） |
| `ai_prediction_interval_sec` | int | `300` | AI 趋势预测的大周期间隔（秒），**支持热更新** |
| `ai_min_confidence` | float | `0.7` | AI 预测的最低置信度阈值（0-1） |
| `retry_interval_sec` | int | `10` | 数据获取失败时的重试间隔（秒） |

### 工作原理

#### AI 调用周期计算
```python
cycles_per_ai_call = ai_prediction_interval_sec / decide_interval

# 示例：
# AI间隔 = 300秒
# 决策周期 = 60秒
# → 每 5 个成功周期调用一次 AI
```

#### 周期计数机制
- ✅ **成功执行的周期**计入计数
- ❌ **重试期间**不计入计数（避免频繁调用 LLM）

---

## 配置场景示例

### 场景 1: 保守型（低频 AI 预测）

适合：波动小的市场、降低 Token 成本

```python
trading_config = TradingConfig(
    ...
    hybrid_strategy_enabled=True,
    ai_prediction_interval_sec=600,  # 10 分钟调用一次 AI
    ai_min_confidence=0.8,  # 高置信度要求
    decide_interval=60,
    # → 每 10 个成功周期调用一次 AI
)
```

### 场景 2: 激进型（高频 AI 预测）

适合：波动大的市场、追求精确决策

```python
trading_config = TradingConfig(
    ...
    hybrid_strategy_enabled=True,
    ai_prediction_interval_sec=180,  # 3 分钟调用一次 AI
    ai_min_confidence=0.6,  # 较低置信度要求
    decide_interval=60,
    # → 每 3 个成功周期调用一次 AI
)
```

### 场景 3: 纯网格模式（禁用 AI）

适合：震荡行情、仅依赖网格策略

```python
trading_config = TradingConfig(
    ...
    hybrid_strategy_enabled=False,  # 禁用混合策略
    # 使用默认的 GridComposer 或 LlmComposer
)
```

---

## 运行时热更新

所有混合策略参数支持运行时动态调整，无需重启：

```python
# 在策略运行时调整 AI 调用频率
# （下次 compose 时立即生效）
strategy.request.trading_config.ai_prediction_interval_sec = 180  # 改为 3 分钟

# 调整置信度阈值
strategy.request.trading_config.ai_min_confidence = 0.75
```

---

## 启动策略

```python
from valuecell.agents.common.trading._internal.runtime import create_strategy_runtime

# 创建策略运行时
runtime = await create_strategy_runtime(request)

# Composer 将自动根据 hybrid_strategy_enabled 选择：
# - hybrid_strategy_enabled=True  → HybridComposer
# - hybrid_strategy_enabled=False → LlmComposer

# 执行决策周期
result = await runtime.coordinator.run_once()
```

---

## 监控与日志

混合策略会输出以下关键日志：

```
🎯 Hybrid strategy enabled, using HybridComposer
🧠 Triggering AI prediction (after 5 successful cycles)
✅ AI Prediction: trending_up (confidence: 0.85, mode: follow_trend_grid, bias: long)
📊 Grid strategy generated 3 instructions
🔀 Conflict Resolution: No conflict, grid aligned with AI (long)
📝 Final instructions: 3
```

---

## 注意事项

1. **首次使用建议**：
   - 先在测试网环境验证
   - 使用小额资金测试
   - 观察 AI 预测质量和冲突解决逻辑

2. **Token 成本优化**：
   - 调大 `ai_prediction_interval_sec` 降低成本
   - 调高 `ai_min_confidence` 减少无效预测

3. **数据获取失败处理**：
   - 系统会自动重试（间隔 `retry_interval_sec`）
   - 重试期间不调用 LLM（避免浪费 Token）
   - 重试成功后继续正常周期计数

4. **订单簿功能**：
   - 启用 `hybrid_strategy_enabled` 后自动启用订单簿特征
   - 提供 OrderBook Pressure (OBP) 等微观结构指标
   - 帮助 AI 更准确判断短期多空力量
