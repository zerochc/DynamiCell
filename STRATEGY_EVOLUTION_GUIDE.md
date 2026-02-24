# 策略自我进化系统 - 使用指南

## 系统概述

策略自我进化系统会每36小时自动执行一次以下流程：
1. 采集最近36小时的市场数据和交易记录
2. 量化市场状态（趋势、波动率、资金流等）
3. 查询知识库寻找相似市场环境
4. 生成并回测候选策略
5. 评估最优策略
6. 自动部署（如果性能提升）
7. 更新知识库

## 配置说明

主配置文件：`python/valuecell/strategy_evolution/config.py`

关键配置项：
```python
EVOLUTION_INTERVAL_HOURS = 36  # 优化周期
SIMILARITY_THRESHOLD = 0.75     # 知识库匹配阈值
ENABLE_AUTO_EVOLUTION = True    # 自动进化开关
REQUIRE_MANUAL_APPROVAL = False  # 虚拟盘自动部署
```

## 使用方法

### 1. 自动运行（推荐）

系统随server启动自动开始：

```bash
python python/valuecell/server/main.py
```

日志中会显示：
```
🧬 Strategy evolution system initialized
🕐 Strategy evolution scheduler started
⏰ Will run every 36 hours
```

### 2. 手动触发进化

```bash
# 使用管理工具
python scripts/kb_manager.py evolve

# 或直接运行引擎
python -m python.valuecell.strategy_evolution.evolution_engine
```

### 3. 查看知识库

```bash
# 列出所有条目
python scripts/kb_manager.py list

# 查看详情
python scripts/kb_manager.py show <entry_id>

# 统计信息
python scripts/kb_manager.py stats

# 系统状态
python scripts/kb_manager.py status
```

## 进化流程

```
36小时周期触发
    ↓
📥 数据采集 (最近36小时)
    ↓
📊 市场状态量化
    - 趋势评分: -100~100
    - 波动率: low/medium/high
    - RSI、MACD等指标
    - 资金流向评分
    ↓
📚 查询知识库
    - 计算市场相似度
    - 相似度>=0.75 → 找到历史经验
    - 相似度<0.75 → 全新市场
    ↓
🔬 生成候选策略
    - 相似市场: 5个微调策略（±10%）
    - 全新市场: 20-30个网格搜索
    ↓
🧪 回测所有候选
    - 使用最近36小时数据
    - 计算盈亏比、胜率等
    ↓
⚖️ 评估最优策略
    - 盈亏比提升5%+
    - 胜率>=50%
    - 总盈亏为正
    - 至少5笔交易
    ↓
✅ 通过 → 自动部署
❌ 未通过 → 保持当前策略
    ↓
💾 更新知识库
    - 新市场 → 添加条目
    - 相似市场 → 更新性能
```

## 知识库结构

每个知识条目包含：

**市场状态画像**：
- 时间范围
- 趋势特征（评分、方向、强度、一致性）
- 波动率特征（ATR%、级别、价格区间%）
- 资金流向（Funding Rate、OI变化、评分）
- 技术指标（RSI、MACD、EMA排列）
- 交易行为（频率、持仓时长、胜率）
- 综合regime

**最优策略**：
- max_loss_per_trade: -7.5%
- tier1_tp: 7.0%
- tier2_tp: 10.0%
- tier3_tp: 14.0%
- trailing_drawdown: 1.8%
- ...

**性能指标**：
- profit_factor: 2.06
- win_rate: 69.2%
- total_pnl: +41.26%
- ...

## 日志文件

- **进化日志**: `python/valuecell/strategy_evolution/history/evolution_log.json`
- **知识库**: `python/valuecell/strategy_evolution/history/knowledge_base.json`
- **部署日志**: `python/valuecell/strategy_evolution/history/deployment_log.json`
- **策略备份**: `python/valuecell/strategy_evolution/history/backups/`

## 监控和调试

### 查看进化日志

```bash
# 查看最近一次进化
tail -100 python/valuecell/strategy_evolution/history/evolution_log.json | jq '.[-1]'

# 查看server日志中的进化事件
grep "Strategy Evolution" python/valuecell/logs/server.log
```

### 监控关键事件

```bash
# 36小时周期触发
grep "Scheduled evolution triggered" python/valuecell/logs/server.log

# 知识库命中
grep "Found similar market" python/valuecell/logs/server.log

# 策略部署
grep "Deployed new strategy" python/valuecell/logs/server.log
```

## 常见问题

### Q: 如何禁用自动进化？

修改 `config.py`:
```python
ENABLE_AUTO_EVOLUTION = False
```

### Q: 如何调整优化周期？

修改 `config.py`:
```python
EVOLUTION_INTERVAL_HOURS = 24  # 改为24小时
```

### Q: 如何清空知识库？

```bash
rm python/valuecell/strategy_evolution/history/knowledge_base.json
```

### Q: 新策略没有自动应用？

检查 `deployment_log.json` 查看原因。可能是：
- 盈亏比提升不足5%
- 胜率<50%
- 交易数<5笔

### Q: 如何强制部署某个策略？

修改 `config.py` 降低部署阈值：
```python
AUTO_DEPLOY_CONDITIONS = {
    'min_profit_factor_improvement': 1.0,  # 不要求提升
    ...
}
```

## 性能优化建议

1. **知识库积累**: 运行1-2周后知识库会包含10+市场模式，优化速度显著提升
2. **相似度阈值**: 初期可以降低到0.70以增加匹配率
3. **数据采集周期**: 可以延长到48小时以获取更多样本
4. **参数搜索空间**: 可以根据实际情况调整 `GRID_SEARCH_PARAMS`

## 安全机制

1. **参数边界检查**: 所有参数必须在合理范围内
2. **自动备份**: 每次部署前自动备份（保留最近10个）
3. **回滚机制**: 支持手动回滚到任意备份
4. **最小交易数**: 至少5笔交易才考虑部署
5. **多重评估**: 盈亏比、胜率、总盈亏等多维度检查

---

**当前版本**: 1.0.0  
**更新日期**: 2026-02-05
