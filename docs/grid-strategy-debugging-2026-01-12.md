# 网格交易策略调试与优化记录

**日期**: 2026-01-12 ~ 2026-01-13  
**版本**: v1.1

---

## 📋 目录

1. [关键问题修复](#关键问题修复)
2. [性能优化](#性能优化)
3. [系统改进](#系统改进)
4. [配置调整](#配置调整)

---

## 🔧 关键问题修复

### 1. 止损止盈不触发问题 ⭐⭐⭐

**问题描述**:  
持仓亏损超过12%（实际-39%）但止损未触发，系统继续加仓导致亏损扩大。

**根本原因**:
1. **杠杆倍数未考虑**: PnL计算只基于价格变动，未乘以杠杆倍数
2. **Symbol格式不匹配**: 交易所返回`SOL/USDT:USDT`，但配置使用`SOL/USDT`，导致持仓查找失败

**技术分析**:
```python
# ❌ 错误计算（修复前）
price_move = (avg_px - mark_px) / avg_px * 100.0  # -3.25%
pnl_pct = -3.25%  # 未触发 -12% 止损

# ✅ 正确计算（修复后）
price_move = (avg_px - mark_px) / avg_px * 100.0  # -3.25%
actual_leverage = 12.0  # 从exchange反推
pnl_pct = -3.25% × 12.0 = -39%  # 触发止损！
```

**解决方案**:

#### 1.1 Leverage反推逻辑 (`utils.py`)
```python
# CCXT的leverage字段不可靠，从margin反推
if leverage == 1.0 and notional != 0:
    initial_margin = float(pos.get("initialMargin", 0.0) or 0.0)
    if initial_margin > 0:
        leverage = abs(notional) / initial_margin
        # 例如: 661 USDT / 55 USDT ≈ 12倍杠杆
```

**修改文件**: 
- `valuecell/agents/common/trading/utils.py` (156-168行)
- `valuecell/agents/common/trading/decision/grid_composer/grid_composer.py` (334-345行)

---

#### 1.2 Symbol格式统一 (`utils.py`, `coordinator.py`)

**问题**: 不同来源的symbol格式不一致
- 交易所: `SOL/USDT:USDT` (CCXT标准格式)
- 配置: `SOL/USDT` (简化格式)
- 用户输入: `SOL-USDT` (常见格式)

**解决方案**: 创建统一标准化函数

```python
def standardize_symbol_key(symbol: str) -> str:
    """统一所有symbol格式为 BASE/QUOTE"""
    # SOL-USDT -> SOL/USDT
    # SOL/USDT:USDT -> SOL/USDT
    # SOL/USDT -> SOL/USDT (不变)
    
    if ":" in symbol:
        symbol = symbol.split(":")[0]
    symbol = symbol.replace("-", "/")
    return symbol
```

**应用位置**:
1. **持仓同步**: `coordinator.py` (156行)
2. **价格映射**: `utils.py` (251行)
3. 确保所有内部键使用统一格式

**修改文件**:
- `valuecell/agents/common/trading/utils.py` (新增standardize_symbol_key函数)
- `valuecell/agents/common/trading/_internal/coordinator.py` (156行)
- `valuecell/agents/common/trading/utils.py:extract_price_map` (251行)

---

### 2. 持仓同步数据一致性 ⭐⭐

**问题描述**:  
本地持仓与交易所持仓不一致，导致策略决策错误。

**场景**:
- 交易所已平仓，本地仍显示持仓 → 继续尝试平仓（失败）
- 交易所有持仓，本地没有 → 错过止盈止损机会

**解决方案**: 完全以交易所数据为准

```python
# coordinator.py (151-204行)
# Step 1: 更新/创建交易所存在的持仓
for exchange_symbol, pos_data in exchange_positions.items():
    symbol = standardize_symbol_key(exchange_symbol)
    # 更新或创建持仓...

# Step 2: 清理交易所不存在的持仓
for symbol in list(portfolio.positions.keys()):
    if symbol not in exchange_symbols:
        # 标记为已平仓
        portfolio.positions[symbol].quantity = 0.0
```

**修改文件**:
- `valuecell/agents/common/trading/_internal/coordinator.py` (138-204行)

---

## 🚀 性能优化

### 3. LLM调用成本优化 ⭐⭐

**问题**: 每次决策周期都调用LLM，即使余额不足无法下单

**执行顺序分析**:
```
旧流程:
1. LLM调用（获取网格参数）← 💰 昂贵！
2. 检查余额
3. 发现余额不足
4. 返回空指令 ← 🤦‍♂️ LLM调用白费了！

新流程:
1. 快速检查余额和持仓 ← ⚡ 几乎零成本
2. 如果余额不足且无持仓 → 直接返回
3. 否则调用LLM ← 💰 只在必要时调用
```

**优化策略**:
```python
# grid_composer.py (151-171行)
# 预检查：余额 < $10 且无持仓 → 跳过LLM
has_positions = any(
    context.portfolio.positions.get(sym) and 
    context.portfolio.positions[sym].quantity != 0
    for sym in symbols
)
buying_power = float(context.portfolio.buying_power or 0.0)
min_required_bp = 10.0

if not has_positions and buying_power < min_required_bp:
    logger.warning("⚠️ Skipping LLM call to save costs")
    return ComposeResult(instructions=[], rationale="...")
```

**效果**:
- ✅ **节省LLM成本**: 余额不足时不调用LLM
- ✅ **保留必要调用**: 有持仓时仍调用（需要止盈止损决策）
- ✅ **响应更快**: 跳过LLM调用，减少延迟

**修改文件**:
- `valuecell/agents/common/trading/decision/grid_composer/grid_composer.py` (151-171行)

---

### 4. CCXT API超时优化 ⭐

**问题**: 网络慢时频繁出现 `RequestTimeout` 错误

**解决方案**: 将超时时间从10秒增加到30秒

```python
# 市场数据源
exchange = exchange_cls({
    "newUpdates": False,
    "timeout": 30000,  # 30秒
})

# 执行网关
config = {
    "enableRateLimit": True,
    "timeout": 30000,  # 30秒
    "options": {...}
}
```

**修改文件**:
- `valuecell/agents/common/trading/data/market.py` (64, 210行)
- `valuecell/agents/common/trading/execution/ccxt_trading.py` (117行)

---

### 5. K线数据回看优化 ⭐

**调整**: 增加1分钟K线的lookback数量

| 时间周期 | 之前 | 现在 | 覆盖时长 |
|---------|------|------|---------|
| 1分钟 | 180根 (3小时) | **300根 (5小时)** | +120根 |
| 5分钟 | 240根 (20小时) | 240根 (20小时) | 不变 |

**优势**: 
- LLM有更长的历史数据做参数推荐
- 趋势判断更准确

**修改文件**:
- `valuecell/agents/common/trading/features/pipeline.py` (53行)

---

## 🛠 系统改进

### 6. 日志系统完善 ⭐⭐

**问题**: 非后台模式下日志未正确记录到文件

**解决方案**: 配置loguru文件输出

```python
# main.py
logger.add(
    "valuecell/logs/server.log",
    rotation="100 MB",      # 文件轮转
    retention="7 days",     # 保留期限
    compression="zip",      # 压缩旧日志
    encoding="utf-8",
    enqueue=True,          # 线程安全
    level="DEBUG",
)
```

**日志位置**:
- 控制台: stderr（实时显示）
- 文件: `python/valuecell/logs/server.log`（持久化）

**修改文件**:
- `valuecell/server/main.py` (48-66行)
- `start.sh` (简化，移除tee命令)

---

### 7. 调试日志增强 ⭐

**新增调试信息**:

1. **持仓同步日志**:
```
📝 Updated position SOL/USDT from exchange: qty=-5.85, lev=12.0, pnl=-27.13
```

2. **止盈止损检查日志**:
```
TP/SL Check: SOL/USDT qty=-5.85 mark_px=143.56 avg_px=138.90 
price_move=-3.25% lev=12.0x pnl=-39.0% (TP=20% SL=-12%)
```

3. **Leverage异常检测**:
```
⚠️ SOL/USDT: leverage=1.0 but price moved 3.25%. 
Leverage might not be synced correctly from exchange!
```

**修改文件**:
- `valuecell/agents/common/trading/decision/grid_composer/grid_composer.py` (336-351行)
- `valuecell/agents/common/trading/_internal/coordinator.py` (172-175行)
- `valuecell/agents/common/trading/utils.py` (166行)

---

## ⚙️ 配置调整

### 8. cap_factor风险参数调整 ⭐

**问题**: 默认值1.5太保守，导致网格策略无法正常加仓

**调整**: 
```python
# interfaces.py (148行)
cap_factor = float(self._request.trading_config.cap_factor or 3.0)
# 从 1.5 → 3.0
```

**影响**:
- 允许更大的仓位规模
- 网格策略可以正常运作
- 仍在风控范围内（3倍equity以内）

**修改文件**:
- `valuecell/agents/common/trading/decision/interfaces.py` (148行)

---

## 📊 修改文件汇总

### 核心修改

| 文件 | 修改内容 | 重要性 |
|------|---------|--------|
| `utils.py` | 新增standardize_symbol_key + leverage反推 | ⭐⭐⭐ |
| `coordinator.py` | 持仓同步逻辑优化 + symbol标准化 | ⭐⭐⭐ |
| `grid_composer.py` | PnL计算加入leverage + 调试日志 | ⭐⭐⭐ |
| `interfaces.py` | cap_factor调整为3.0 | ⭐⭐ |
| `market.py` | CCXT超时30秒 | ⭐ |
| `ccxt_trading.py` | CCXT超时30秒 | ⭐ |
| `pipeline.py` | 1m K线lookback=300 | ⭐ |
| `main.py` | loguru文件日志配置 | ⭐⭐ |
| `start.sh` | 简化日志处理 | ⭐ |

### 测试建议

1. **止损测试**: 手动制造-15%亏损，验证止损触发
2. **止盈测试**: 等待+20%收益，验证止盈触发
3. **Symbol兼容性**: 测试`SOL-USDT`, `SOL/USDT`, `SOL/USDT:USDT`都能正常工作
4. **Leverage检测**: 检查日志确认leverage正确反推（非1.0）
5. **持仓同步**: 在交易所手动平仓，验证本地同步清零

---

## 🔍 已知限制

1. **Leverage反推依赖`initialMargin`**: 如果交易所不返回此字段，将回退到1.0
2. **Symbol标准化假设**: 假设所有symbol都是`BASE/QUOTE`或`BASE-QUOTE`格式
3. **止盈止损阈值硬编码**: 当前TP=20%, SL=-12%，未做参数化

---

## 📝 后续优化建议

1. **动态止盈止损**: 根据市场波动率调整TP/SL阈值
2. **Trailing Stop**: 实现移动止损，锁定利润
3. **Symbol验证**: 启动时验证所有配置symbol的格式正确性
4. **Leverage缓存**: 缓存leverage值，减少重复计算
5. **多交易所适配**: 测试OKX、Bybit等其他交易所的兼容性

---

**文档维护者**: Antigravity AI  
**最后更新**: 2026-01-12

---

## 🆕 2026-01-13 更新

---

### 12. 分批止盈 + 追踪止损机制 ⭐⭐⭐

**需求**: 改进止盈策略，允许带走更多利润同时避免过度回撤

**当前问题**: 固定22%全仓止盈，错过了更多上涨机会

**新机制设计**:

#### 12.1 分批止盈（Tier 1）

- **触发阈值**: 15%盈利
- **平仓比例**: 30%仓位
- **作用**: 锁定部分利润，降低风险

#### 12.2 追踪止损（Tier 2）  

- **激活条件**: 部分平仓后自动激活
- **峰值追踪**: 持续记录最高PnL
- **回撤容忍**: 从峰值回撤3%触发
- **作用**: 保护剩余利润，允许继续上涨

**示例场景**:
```
初始成本: $100
├─ PnL 15% → 触发分批止盈
│   └─ 平仓30%，锁定$4.5利润
├─ 剩余70%继续持有，启用追踪止损
├─ PnL 25% → 峰值（剩余仓位）
├─ PnL 22% → 从峰值回撤3%
│   └─ 触发追踪止损，平仓剩余70%
└─ 总利润: $4.5 + $15.4 = $19.9 (约20%)
```

相比固定22%止盈，新机制更灵活，可能获取更多收益。

**配置参数**:
```python
# models.py (新增字段)
partial_tp_enabled: bool = True
partial_tp_threshold_pct: float = 15.0  # 第一档阈值
partial_tp_close_ratio: float = 0.3     # 平仓30%
trailing_stop_drawdown_pct: float = 3.0 # 回撤容忍
```

**实现逻辑**:
```python
# grid_composer.py
self._tp_tracking: dict[str, dict] = {}  # 追踪状态

# Tier 1: 部分止盈
if pnl >= 15% and not track['partial_closed']:
    close_quantity = abs(position.quantity) * 0.3
    emit_close_instruction(...)
    track['partial_closed'] = True
    track['peak_pnl'] = pnl

# Tier 2: 追踪止损
if track['partial_closed']:
    if pnl > track['peak_pnl']:
        track['peak_pnl'] = pnl  # 更新峰值
    
    drawdown = track['peak_pnl'] - pnl
    if drawdown >= 3.0:
        close_remaining_position(...)
```

**修改文件**:
- aluecell/agents/common/trading/models.py - 新增4个配置字段
- aluecell/agents/common/trading/decision/grid_composer/grid_composer.py - 实现分批止盈逻辑

---

### 13. 网格步长优化 ⭐⭐⭐

**问题描述**:
日志显示LLM建议的step_pct=0.001（0.1%）过小，导致网格间距太密，频繁触发最小名义价值限制（min_notional < 5.0）。

**日志示例**:
```
🚫 Skipping order due to notional<5.0
Applied dynamic LLM grid params: step_pct=0.001
```

**根本原因**:
1. LLM提示词建议范围:  .002~0.01 (0.2%~1%)
2. 实际LLM经常建议最低值0.001
3. 网格间距太小导致单笔订单量不足

**解决方案**:

#### 13.1 调整LLM提示词

```python
# llm_param_advisor.py (20-22行)
# 修改前
"IMPORTANT: Respect typical ranges: step_pct 0.002~0.01 (0.2%~1%)"

# 修改后  
"IMPORTANT: Respect typical ranges: step_pct 0.003~0.01 (0.3%~1%)"
"CRITICAL: step_pct must be >= 0.003 to ensure sufficient grid spacing"
```

#### 13.2 强制最小值约束

```python
# grid_composer.py (205行)
# 修改前
self._step_pct = max(1e-6, float(advice.grid_step_pct))

# 修改后
self._step_pct = max(0.003, float(advice.grid_step_pct))  # 最小0.3%
```

**效果验证**:
```
# 修复前
step_pct=0.001, notional=.59 <  → 被拒绝

# 修复后  
step_pct=0.003, notional= >  → 正常执行
```

**修改文件**:
- aluecell/agents/common/trading/decision/grid_composer/llm_param_advisor.py (20-22行)
- aluecell/agents/common/trading/decision/grid_composer/grid_composer.py (205行)

---

### 14. 🔥 期货杠杆Buying Power计算Bug修复 ⭐⭐⭐

**问题描述**:
期货交易的订单量被错误缩小了约12倍（杠杆倍数），导致订单因
otional<5.0被系统拒绝。

**日志示例**:
```
📤 Processing XRP/USDT BUY qty=0.7714664267750209
🚫 Skipping order due to notional<5.0
Before normalize: XRP/USDT quantity=15.100150546723569
After normalize: XRP/USDT quantity=0.7714664267750209
```

**分析**:
- Grid Composer生成: 15.1个XRP (notional=) ✅
- Normalize后变成: 0.77个XRP (notional=.59) ❌
- 缩小倍数: 15.1 / 0.77 ≈ 19.6倍（接近12x杠杆）

**根本原因**:

#### 14.1 可购买单位数（ap_units）未乘以杠杆

```python
# interfaces.py (228行)
# ❌ 错误（修复前）
ap_units = avail_bp / effective_px
#  / .07 = 70.5个XRP
# 但12x杠杆下，！

# ✅ 正确（修复后）
if self._request.exchange_config.market_type == MarketType.SPOT:
    ap_units = avail_bp / effective_px
else:
    # 期货: margin × leverage = notional购买力
    ap_units = avail_bp * allowed_lev / effective_px
    #  * 12 / .07 = 846个XRP
```

**原理**:
- vail_bp = 可用保证金（margin）
- 12x杠杆意味着: 
- 所以: ap_units = (保证金 × 杠杆) / 价格

#### 14.2 消耗的buying power未除以杠杆

```python
# interfaces.py (283行)
# ❌ 错误（修复前）
consumed_bp_delta = delta_abs * effective_px  # notional

# ✅ 正确（修复后）
if self._request.exchange_config.market_type == MarketType.SPOT:
    consumed_bp_delta = delta_abs * effective_px
else:
    # 期货: margin consumed = notional / leverage
    consumed_bp_delta = delta_abs * effective_px / allowed_lev
```

**原理**:
- 消耗的buying power应该是**margin（保证金）**，不是notional
- notional = 合约价值 = quantity × price
- margin = notional / leverage

#### 14.3 做多做空验证

```python
# BUY操作（239-246行）
if side is TradeSide.BUY:
    if current_qty >= 0:  # 多头或无仓
        q_allowed = ap_units  # ✅ 受buying power限制
    else:  # 空头
        if qty <= 2 * abs(current_qty):
            q_allowed = qty  # ✅ 平仓不受限制
        else:
            q_allowed = 2 * abs(current_qty) + ap_units  # ✅ 平仓后开多

# SELL操作（247-254行）  
else:  # SELL
    if current_qty <= 0:  # 空头或无仓
        q_allowed = ap_units  # ✅ 受buying power限制
    else:  # 多头
        if qty <= 2 * abs(current_qty):
            q_allowed = qty  # ✅ 平仓不受限制
        else:
            q_allowed = 2 * abs(current_qty) + ap_units  # ✅ 平仓后开空
```

**验证结果**:
- ✅ BUY开多: 使用ap_units限制
- ✅ SELL开空: 使用ap_units限制  
- ✅ 平多（SELL reducing）: 不受buying power限制
- ✅ 平空（BUY reducing）: 不受buying power限制
- ✅ consumed_bp正确计算margin消耗

**影响**:
- 修复前: 0.77个XRP (notional=.59) → 被拒绝 ❌
- 修复后: 15.1个XRP (notional=) → 正常执行 ✅

**修改文件**:
- aluecell/agents/common/trading/decision/interfaces.py (225-235行, 283-290行)

---

### 15. Symbol格式一致性验证 ⭐⭐

**检查项**: 确保分批止盈追踪字典的symbol键格式正确

**验证内容**:

1. **Symbol来源** (grid_composer.py:152):
   ```python
   symbols = list(dict.fromkeys(self._request.trading_config.symbols))
   # 配置中: SOL/USDT 格式
   ```

2. **持仓键格式** (coordinator.py:157):
   ```python
   symbol = standardize_symbol_key(exchange_symbol)
   # SOL/USDT:USDT → SOL/USDT
   # SOL-USDT → SOL/USDT
   ```

3. **追踪字典使用** (grid_composer.py:411):
   ```python
   if symbol not in self._tp_tracking:
       self._tp_tracking[symbol] = {...}
   # symbol格式: SOL/USDT
   ```

**结论**: ✅ 所有symbol格式统一为BASE/QUOTE格式，追踪字典键与持仓键一致。

---

### 16. 配置调整 ⭐

**cap_factor回调**:

用户将网格策略的cap_factor从4.0回调到3.0，保持风控严格性。

```python
# interfaces.py (161行)
# 修改前
cap_factor = max(cap_factor, 4.0)

# 修改后
cap_factor = max(cap_factor, 3.0)
```

**影响**: 限制单个交易对的最大仓位为3倍equity。

---

## 📊 完整修改文件汇总（2026-01-13）

| 文件 | 修改内容 | 重要性 |
|------|---------|--------|
| models.py | 新增分批止盈配置字段 | ⭐⭐⭐ |
| grid_composer.py | 实现分批止盈+追踪止损逻辑 | ⭐⭐⭐ |
| grid_composer.py | step_pct最小值0.003 | ⭐⭐⭐ |
| llm_param_advisor.py | 调整LLM提示词范围 | ⭐⭐ |
| interfaces.py | 修复期货杠杆buying power计算 | ⭐⭐⭐ |
| interfaces.py | cap_factor回调3.0 | ⭐ |

---

## 🧪 测试建议（2026-01-13）

1. **分批止盈测试**:
   - 等待持仓盈利达到15%
   - 验证平仓30%仓位
   - 验证追踪止损激活

2. **追踪止损测试**:
   - 部分平仓后继续上涨到25%
   - 回撤到22%（从峰值回撤3%）
   - 验证剩余仓位全部平仓

3. **网格步长测试**:
   - 检查日志step_pct >= 0.003
   - 验证订单notional >= 
   - 无min_notional拒绝

4. **期货杠杆测试**:
   - 验证订单量正确（不再被缩小12倍）
   - 检查日志Before/After normalize数量接近
   - 验证consumed_bp计算正确

---

**文档维护者**: Antigravity AI  
**最后更新**: 2026-01-13 15:15
