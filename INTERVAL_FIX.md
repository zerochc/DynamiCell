# K线间隔配置修复说明

## 问题描述

### 错误信息
```
valuecell.agents.common.trading.data.market:_fetch_and_process:104 - 
Failed to fetch candles for XRP/USDT (normalized: XRP/USDT:USDT) from binance, 
data interval is 1s, return empty candles. 
Error: binance {"code":-1120,"msg":"Invalid interval."}
```

### 根本原因

系统配置的K线时间间隔为 `1s`（1秒），但**币安交易所不支持秒级K线数据**。

## 币安支持的时间间隔

币安（Binance）支持的K线时间间隔：

- ✅ **分钟级**：`1m`, `3m`, `5m`, `15m`, `30m`
- ✅ **小时级**：`1h`, `2h`, `4h`, `6h`, `8h`, `12h`
- ✅ **天/周/月**：`1d`, `3d`, `1w`, `1M`
- ❌ **秒级**：不支持 `1s`, `5s`, `15s` 等

其他交易所（OKX、Bybit、Hyperliquid等）也普遍**不支持秒级K线**。

## 修复方案

### 修改的文件

#### 1. K线配置文件

**文件**：`python/valuecell/agents/common/trading/features/pipeline.py`

**修改前**：
```python
self._candle_configurations = candle_configurations or [
    CandleConfig(interval="1s", lookback=60 * 3),  # ❌ 不支持
    CandleConfig(interval="1m", lookback=60 * 4),
]
```

**修改后**：
```python
self._candle_configurations = candle_configurations or [
    CandleConfig(interval="1m", lookback=60 * 3),  # ✅ Short-term: 3 hours (180 candles)
    CandleConfig(interval="5m", lookback=60 * 4),  # ✅ Medium-term: 20 hours (240 candles)
]
```

**说明**：
- **短期信号**：`1m` × 180根 = 3小时数据
- **中期趋势**：`5m` × 240根 = 20小时数据

#### 2. Prompt策略注释

**文件**：`python/valuecell/agents/common/trading/decision/prompt_based/composer.py`

**修改前**：
```python
"features.1m = structural trends (240 periods), features.1s = realtime signals (180 periods). "
```

**修改后**：
```python
"features.1m = short-term signals (180 periods), features.5m = structural trends (240 periods). "
```

#### 3. 网格策略逻辑

**文件**：`python/valuecell/agents/common/trading/decision/grid_composer/grid_composer.py`

**修改内容**：
1. 注释更新：`prefer 1s feature` → `prefer 1m feature`
2. 优先级排序更新：
   - 最高优先级：`1m`（原 `1s`）
   - 次优先级：市场快照
   - 第三优先级：`5m`（原 `1m`）

## 影响分析

### ✅ 正面影响

1. **消除错误**：不再出现 "Invalid interval" 错误
2. **兼容性提升**：支持所有主流交易所
3. **数据可靠性**：使用交易所原生支持的时间间隔

### ⚠️ 潜在影响

1. **信号延迟**：
   - 从1秒延迟到1分钟
   - 对高频策略影响较大
   - 对常规策略影响很小（决策周期通常 ≥ 60秒）

2. **数据粒度**：
   - 短期数据从3分钟延长到3小时
   - 中期数据从4小时延长到20小时
   - 更长的历史数据有助于判断趋势

## 测试建议

### 1. 基本功能测试
```bash
# 启动策略，观察是否还有 Invalid interval 错误
# 检查日志中的K线获取信息
```

### 2. 数据验证
```python
# 验证获取到的K线数据
# 确认数据量和时间间隔正确
```

### 3. 策略性能测试
- 对比修改前后的策略表现
- 评估1分钟间隔是否满足策略需求

## 回退方案

如果需要恢复更高频率的数据，可以考虑：

### 方案1：使用Ticker数据（推荐）
不使用K线，直接使用市场快照（ticker）获取实时价格：
- 已有实现：`MarketSnapshotFeatureComputer`
- 支持所有交易所
- 延迟最低（通常 < 1秒）

### 方案2：自定义数据源
对于支持秒级数据的特殊交易所，可以：
```python
# 创建自定义配置
custom_configs = [
    CandleConfig(interval="1s", lookback=180),  # 仅部分交易所支持
    CandleConfig(interval="1m", lookback=240),
]

# 传入pipeline
pipeline = DefaultFeaturesPipeline(
    request=request,
    market_data_source=market_data_source,
    candle_feature_computer=candle_computer,
    market_snapshot_computer=snapshot_computer,
    candle_configurations=custom_configs  # 自定义配置
)
```

## 最佳实践

### 1. 根据决策周期选择间隔

| 决策周期 | 推荐K线间隔 | 说明 |
|---------|------------|------|
| < 1分钟  | 使用市场快照 | K线数据更新不够快 |
| 1-5分钟  | `1m`, `3m` | 短期策略 |
| 5-30分钟 | `5m`, `15m` | 中期策略 |
| 30-60分钟 | `15m`, `30m` | 常规策略 |
| > 1小时  | `1h`, `4h` | 长期策略 |

### 2. 数据覆盖时长

建议K线数据覆盖：
- **最少**：决策周期 × 10
- **推荐**：决策周期 × 50
- **理想**：决策周期 × 100-200

例如：
- 决策周期 60秒，使用 `1m` × 100 = 100分钟历史数据
- 决策周期 300秒，使用 `5m` × 100 = 500分钟（8.3小时）历史数据

### 3. 多时间周期组合

推荐使用2-3个时间周期捕捉不同层次的信号：
```python
[
    CandleConfig(interval="1m", lookback=180),   # 短期：3小时
    CandleConfig(interval="5m", lookback=240),   # 中期：20小时
    CandleConfig(interval="1h", lookback=168),   # 长期：7天
]
```

## 相关文档

- [CCXT支持的时间间隔](https://docs.ccxt.com/#/?id=ohlcv-structure)
- [币安API文档](https://binance-docs.github.io/apidocs/spot/en/#kline-candlestick-data)
- ValueCell配置说明：`python/valuecell/agents/common/trading/features/pipeline.py`

## 文件清单

修改的文件：

1. `python/valuecell/agents/common/trading/features/pipeline.py`
   - 修改默认K线配置：`1s` → `1m`，添加 `5m`

2. `python/valuecell/agents/common/trading/decision/prompt_based/composer.py`
   - 更新提示词注释

3. `python/valuecell/agents/common/trading/decision/grid_composer/grid_composer.py`
   - 更新文档注释
   - 修改特征优先级排序逻辑

---

**修复日期**：2025-12-18
**版本**：v0.1.0
**状态**：✅ 已完成
**影响范围**：所有策略（Prompt策略、网格策略）
