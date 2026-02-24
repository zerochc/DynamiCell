# 止损阈值更新至 20%

## 修改日期
2026-01-15

## 修改目标
将所有策略的默认止损阈值从 **-15%** 调整为 **-20%**，给予策略更大的容错空间。

## 修改内容

### 1. 核心配置文件

#### 文件: `python/valuecell/agents/common/trading/models.py`
**位置**: 第258行

**修改前**:
```python
stop_loss_pct: float = Field(
    default=-15.0,  # Updated default: -15% stop loss
    description="Stop loss threshold in percentage (e.g., -15.0 for -15%)",
)
```

**修改后**:
```python
stop_loss_pct: float = Field(
    default=-20.0,  # Updated default: -20% stop loss
    description="Stop loss threshold in percentage (e.g., -20.0 for -20%)",
)
```

**影响范围**: 所有新创建的策略都将使用新的 -20% 止损阈值

---

### 2. 网格策略实现

#### 文件: `python/valuecell/agents/common/trading/decision/grid_composer/grid_composer.py`
**位置**: 第289行

**修改前**:
```python
sl_pct_threshold = float(
    getattr(self._request.trading_config, 'stop_loss_pct', -15.0)
)
```

**修改后**:
```python
sl_pct_threshold = float(
    getattr(self._request.trading_config, 'stop_loss_pct', -20.0)
)
```

**影响范围**: 确保网格策略在读取配置时，如果没有配置止损阈值，使用 -20% 作为默认值

---

### 3. 配置更新脚本

#### 文件: `python/scripts/update_tp_sl_config.py`
**位置**: 第37行 和 第83行

**修改前**:
```python
old_sl = trading_config.get("stop_loss_pct", -15.0)
...
sl = trading_config.get("stop_loss_pct", -15.0)
```

**修改后**:
```python
old_sl = trading_config.get("stop_loss_pct", -20.0)
...
sl = trading_config.get("stop_loss_pct", -20.0)
```

**影响范围**: 使用脚本查看和更新策略配置时，显示正确的默认值

---

### 4. 文档更新

#### 文件: `docs/tp-sl-dynamic-config.md`
**位置**: 第66行

**修改前**:
```markdown
- **止损**: `-15.0%` (-15%)
```

**修改后**:
```markdown
- **止损**: `-20.0%` (-20%)
```

---

#### 文件: `docs/grid-position-limit-removal-2026-01-15.md`
**位置**: 第141行 和 第164行

**修改前**:
```python
stop_loss_pct = -15.0  # -15% 止损
...
    stop_loss_pct=-15.0,        # 标准止损
```

**修改后**:
```python
stop_loss_pct = -20.0  # -20% 止损
...
    stop_loss_pct=-20.0,        # 标准止损
```

---

## 修改原因

1. **增加容错空间**: -15% 的止损在杠杆交易中可能过于严格，容易被市场正常波动触发
2. **符合杠杆特性**: 使用 10x 杠杆时，价格仅需波动 1.5% 就会触发 -15% 止损，这对于加密货币市场的波动性来说过于敏感
3. **优化风险收益比**: -20% 的止损配合 22% 的止盈，提供更合理的风险收益比
4. **减少误触发**: 避免因短期波动而过早止损，给策略更多时间实现盈利目标

## 生效时间

### 新创建的策略
✅ **立即生效** - 所有在此修改后创建的策略将自动使用 -20% 止损阈值

### 运行中的策略
⚠️ **需要更新配置** - 已运行的策略需要手动更新配置才能使用新阈值

**更新方法**:
```powershell
# 进入项目目录
cd d:\code\valuecell-personal\python

# 激活虚拟环境
.\.venv\Scripts\Activate.ps1

# 更新策略配置（保持止盈22%，更新止损为-20%）
python scripts\update_tp_sl_config.py <strategy_id> 22.0 -20.0
```

## 验证方法

### 1. 查看日志
策略运行时会在日志中显示当前配置:
```
⚙️ TP/SL Config: Take Profit=22.0%, Stop Loss=-20.0%
```

### 2. 触发止损时的日志
```
🛑 STOP LOSS triggered for BTC/USDT: pnl=-21.5% <= -20.0%
```

### 3. 使用配置查看脚本
```powershell
python scripts\update_tp_sl_config.py <strategy_id>
```

输出示例:
```
[INFO] Current TP/SL Config for strategy-xxx:
       Take Profit: 22.0%
       Stop Loss:   -20.0%
```

## 风险控制

虽然放宽了止损阈值，但系统仍有多重风险控制机制：

1. **杠杆限制**: 最大 10x 杠杆
2. **保证金控制**: 实时计算可用保证金，防止爆仓
3. **单symbol规模限制**: `cap_factor` 限制单个symbol的最大持仓
4. **止盈机制**: 22% 止盈确保及时兑现利润

## 相关文件

修改涉及的所有文件:
- ✅ `python/valuecell/agents/common/trading/models.py` - 核心配置模型
- ✅ `python/valuecell/agents/common/trading/decision/grid_composer/grid_composer.py` - 网格策略实现
- ✅ `python/scripts/update_tp_sl_config.py` - 配置更新脚本
- ✅ `docs/tp-sl-dynamic-config.md` - 止盈止损配置文档
- ✅ `docs/grid-position-limit-removal-2026-01-15.md` - 网格策略优化文档
- ✅ `docs/stop-loss-threshold-update-2026-01-15.md` - 本文档

## 建议

### 保守策略（初学者）
```python
TradingConfig(
    take_profit_pct=15.0,   # 较低止盈（快速获利）
    stop_loss_pct=-10.0,    # 较严格止损（控制风险）
    max_leverage=5.0,       # 较低杠杆
)
```

### 标准策略（推荐）
```python
TradingConfig(
    take_profit_pct=22.0,   # 标准止盈
    stop_loss_pct=-20.0,    # 标准止损
    max_leverage=10.0,      # 标准杠杆
)
```

### 激进策略（高风险）
```python
TradingConfig(
    take_profit_pct=30.0,   # 更高止盈（长期持有）
    stop_loss_pct=-25.0,    # 更宽松止损（容忍波动）
    max_leverage=10.0,      # 最大杠杆
)
```

## 总结

✅ **修改完成**: 所有相关文件已更新至新的 -20% 止损阈值
✅ **向后兼容**: 已运行的策略不受影响，需要手动更新配置
✅ **文档同步**: 所有相关文档已更新，确保信息一致性
⚠️ **风险提示**: 虽然放宽了止损，但仍需密切监控策略表现，及时调整参数
