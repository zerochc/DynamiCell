# 网格策略持仓限制优化

## 修改日期
2026-01-15

## 修改目标
移除网格策略的默认 `max_positions` 限制，允许策略在保证金充裕时自由加仓，充分利用可用资金。

## 主要修改

### 1. 移除网格策略的 max_positions 限制

**文件**: `python/valuecell/agents/common/trading/_internal/runtime.py`

**修改内容**:
- 对于**网格策略**（`StrategyType.GRID`）：`max_positions` 设置为 `None`（无限制）
- 对于**Prompt策略**：保持原有的 `max_positions` 限制（默认 5）

```python
# Grid 策略: max_positions = None (无限制)
# Prompt 策略: max_positions = 5 (或用户配置值)

from ..models import StrategyType
max_positions_limit = None  # 默认无限制
if hasattr(request.trading_config, 'strategy_type'):
    if request.trading_config.strategy_type != StrategyType.GRID:
        # 非网格策略：使用配置的 max_positions
        max_positions_limit = request.trading_config.max_positions
    # 网格策略：max_positions_limit 保持 None（无限制）
```

### 2. 调整网格策略的 cap_factor

**文件**: `python/valuecell/agents/common/trading/decision/interfaces.py`

**当前值**: 
- 网格策略最小 `cap_factor = 5.0` (从 7.0 降低)
- 其他策略最小 `cap_factor = 3.0`

`cap_factor` 控制单个symbol的最大持仓规模：
```python
max_abs_by_factor = (cap_factor * equity) / price
```

- `cap_factor = 5.0` 意味着单个symbol最多可持有 5 倍权益的名义价值
- 结合杠杆 10x，理论上可以用 50% 保证金开满一个symbol

## 修改效果

### 之前的限制
1. **max_positions = 5**: 同时最多持有 5 个不同的symbol
2. **cap_factor**: 单个symbol持仓规模限制
3. **buying_power**: 可用保证金限制

网格策略可能因为 `max_positions=5` 限制而无法继续加仓，即使保证金充裕。

### 修改后的逻辑

对于**网格策略**：
1. ❌ ~~max_positions 限制~~ → 移除
2. ✅ **cap_factor = 5.0**: 单个symbol最多 5 倍权益
3. ✅ **buying_power**: 实际可用保证金
4. ✅ **max_leverage = 10x**: 杠杆倍数

**持仓限制只由以下因素决定**：
- **可用保证金** (`buying_power`)
- **单symbol规模上限** (`cap_factor * equity / price`)
- **杠杆限制** (`max_leverage`)

### 预期行为

#### 场景1: 单symbol多次加仓（网格策略）
假设：
- 初始权益 `equity = 1000 USDT`
- SOL/USDT 价格 `price = 100 USDT`
- 杠杆 `leverage = 10x`
- `cap_factor = 5.0`

**单symbol持仓上限**:
```python
max_abs_by_factor = (5.0 * 1000) / 100 = 50 SOL
max_notional = 50 * 100 = 5000 USDT (5倍权益)
required_margin = 5000 / 10 = 500 USDT (50%保证金)
```

✅ **可以持续加仓直到**：
  - 持仓达到 50 SOL，或
  - 保证金用完（剩余保证金 < 单次加仓所需保证金）

❌ **不会因为**：
  - ~~达到 max_positions=5 限制~~ （已移除）

#### 场景2: 多symbol分散持仓（网格策略）
假设同时交易 SOL, XRP, DOGE：

✅ **可以同时持有多个symbol**：
  - 只要总保证金占用 < 可用保证金
  - 每个symbol都受 `cap_factor` 限制
  - 不再受 `max_positions` 数量限制

例如：
- SOL: 500 USDT 保证金
- XRP: 300 USDT 保证金  
- DOGE: 200 USDT 保证金
- 总计: 1000 USDT 保证金 (100%使用率) ✅

### Prompt 策略（保持原有限制）

对于 **Prompt 策略**，仍然保持 `max_positions = 5` 的限制：
- 同时最多持有 5 个不同symbol
- 避免过度分散
- 保持策略聚焦

## 风险控制

虽然移除了 `max_positions` 限制，但仍有多重风险控制机制：

### 1. 保证金限制（最关键）
```python
avail_bp = equity * allowed_lev - projected_gross
```
- 可用保证金耗尽时，无法继续加仓
- 实时动态计算，确保不会爆仓

### 2. 单symbol规模限制
```python
max_abs_by_factor = (cap_factor * equity) / price
```
- 防止单个symbol持仓过大
- `cap_factor = 5.0` 意味着单symbol最多 5 倍权益

### 3. 杠杆限制
```python
max_leverage = 10.0
```
- 全局杠杆上限 10x
- 防止过度杠杆风险

### 4. 止损机制
```python
stop_loss_pct = -20.0  # -20% 止损
```
- 单symbol亏损达到阈值时触发止损
- 及时止损，控制单笔损失

## 建议配置

### 保守配置（建议初期使用）
```python
TradingConfig(
    strategy_type=StrategyType.GRID,
    max_leverage=5.0,          # 降低杠杆
    cap_factor=3.0,             # 降低单symbol规模
    stop_loss_pct=-10.0,        # 更严格止损
)
```

### 激进配置（保证金充裕时）
```python
TradingConfig(
    strategy_type=StrategyType.GRID,
    max_leverage=10.0,          # 最大杠杆
    cap_factor=5.0,             # 较大单symbol规模
    stop_loss_pct=-20.0,        # 标准止损
)
```

## 监控要点

在实盘运行时，建议监控：

1. **保证金使用率**:
   ```python
   margin_usage = projected_gross / (equity * allowed_lev)
   ```
   - 建议不超过 80% 使用率，留有缓冲

2. **单symbol集中度**:
   ```python
   symbol_concentration = symbol_notional / total_notional
   ```
   - 建议单symbol不超过 50% 总持仓

3. **未实现盈亏比例**:
   ```python
   unrealized_pnl_pct = unrealized_pnl / equity * 100
   ```
   - 密切关注浮亏，及时止损

## 相关文件

- `python/valuecell/agents/common/trading/_internal/runtime.py` - 约束初始化
- `python/valuecell/agents/common/trading/decision/interfaces.py` - 持仓规模限制
- `python/valuecell/agents/common/trading/constants.py` - 默认常量
- `python/valuecell/agents/common/trading/models.py` - 数据模型

## 后续优化建议

1. **动态 cap_factor**:
   根据市场波动率动态调整 `cap_factor`
   - 高波动：降低 `cap_factor`
   - 低波动：提高 `cap_factor`

2. **自适应保证金管理**:
   根据历史回撤动态调整最大保证金使用率

3. **分symbol风险预算**:
   为不同symbol设置不同的 `cap_factor`
   - 高风险币种（DOGE）：降低规模上限
   - 低风险币种（ETH）：允许更大规模

## 总结

✅ **修改完成**：
- 网格策略移除 `max_positions` 限制
- 保持其他风险控制机制
- Prompt 策略不受影响

✅ **预期效果**：
- 网格策略可以在保证金允许的范围内自由加仓
- 不再因为持仓数量限制而错过交易机会
- 风险仍然受多重机制控制

⚠️ **注意事项**：
- 建议初期使用保守配置
- 密切监控保证金使用率
- 及时执行止损
