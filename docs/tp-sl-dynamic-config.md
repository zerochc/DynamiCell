# 止盈止损动态配置功能

## 功能说明

现在止盈(Take Profit)和止损(Stop Loss)阈值支持动态配置，修改后在**下个决策周期自动生效**，无需重启服务。

## 配置方式

### 方式1：使用配置脚本（推荐）

**Windows PowerShell**:
```powershell
# 进入项目目录
cd d:\code\valuecell-personal\python

# 激活虚拟环境
.\.venv\Scripts\Activate.ps1

# 1. 查看当前配置
python scripts\update_tp_sl_config.py strategy-xxx

# 2. 更新配置（例如：止盈22%，止损-15%）
python scripts\update_tp_sl_config.py strategy-xxx 22.0 -15.0
```

**一行命令（无需激活虚拟环境）**:
```powershell
cd d:\code\valuecell-personal\python; .\.venv\Scripts\Activate.ps1; python scripts\update_tp_sl_config.py strategy-xxx 22.0 -15.0
```

**参数说明**：
- `take_profit_pct`: 止盈阈值，正数（如 `15.0` 表示 +15%）
- `stop_loss_pct`: 止损阈值，负数（如 `-10.0` 表示 -10%）

### 方式2：直接修改数据库

修改 `strategies` 表的 `config` 字段（JSON格式）：

```json
{
  "trading_config": {
    "take_profit_pct": 15.0,
    "stop_loss_pct": -10.0,
    ...其他配置...
  }
}
```

### 方式3：创建策略时指定

在策略配置中添加：

```python
TradingConfig(
    symbols=["BTC/USDT", "ETH/USDT"],
    take_profit_pct=15.0,   # 自定义止盈阈值
    stop_loss_pct=-10.0,    # 自定义止损阈值
    ...
)
```

## 默认值

如果不指定，使用以下默认值：
- **止盈**: `22.0%` (+22%)
- **止损**: `-20.0%` (-20%)

## 生效时间

- ✅ **新创建的策略** - 立即使用新默认值
- ⚠️ **运行中的策略** - 需要重启策略才能使新配置生效

### 重启策略使配置生效

**方式1：通过前端UI**
1. 等待策略触发止损自动停止
2. 在前端点击 "Restart" 按钮重启

**方式2：通过命令行脚本**
```powershell
# 进入项目目录并激活虚拟环境
cd d:\code\valuecell-personal\python
.\.venv\Scripts\Activate.ps1

# 重启策略
python scripts\restart_strategy.py --strategy-id strategy-xxx --symbol BTC/USDT

# 需要二次确认，输入 YES
```

**方式3：停止后重新启动**
```powershell
# 1. 通过前端UI停止策略
# 2. 修改TP/SL配置
python scripts\update_tp_sl_config.py strategy-xxx 22.0 -15.0
# 3. 通过前端UI重新启动策略
```

## 验证配置生效

重启后查看日志，会看到：

```
⚙️ TP/SL Config: Take Profit=15.0%, Stop Loss=-10.0%
```

如果触发止盈或止损，会看到：

```
🎯 TAKE PROFIT triggered for BTC/USDT: pnl=16.5% >= 15.0%
```

或

```
🛑 STOP LOSS triggered for ETH/USDT: pnl=-11.2% <= -10.0%
```

## 使用场景

### 1. 激进策略（更快止盈，较紧止损）
```bash
python scripts/update_tp_sl_config.py strategy-xxx 10.0 -8.0
```
- 止盈：10%
- 止损：-8%

### 2. 保守策略（更高止盈，较松止损）
```bash
python scripts/update_tp_sl_config.py strategy-xxx 30.0 -15.0
```
- 止盈：30%
- 止损：-15%

### 3. 日内交易（小幅止盈止损）
```bash
python scripts/update_tp_sl_config.py strategy-xxx 5.0 -3.0
```
- 止盈：5%
- 止损：-3%

## 注意事项

1. **杠杆影响**：实际PnL是 `价格变动% × 杠杆倍数`
   - 例如：12x杠杆，价格涨1.67% → PnL = 20%
   
2. **止盈触发后**：全仓平仓，网格会在重新入场时自然上移

3. **止损触发后**：策略会停止该交易对，需要重启策略才能继续

4. **配置验证**：
   - 止盈必须为正数
   - 止损必须为负数
   - 建议止盈 > 止损的绝对值

## 实时调整示例

场景：策略运行中，市场波动加大，想收紧止损

```bash
# 当前配置：TP=20%, SL=-12%
python scripts/update_tp_sl_config.py strategy-abc123 20.0 -8.0

# 输出：
# ✅ Updated strategy strategy-abc123
#    Take Profit: 20.0% → 20.0%
#    Stop Loss:   -12.0% → -8.0%
# 
# ⚙️  Changes will take effect in the next decision cycle (within 60 seconds)
```

60秒内，策略会自动使用新的-8%止损阈值。
