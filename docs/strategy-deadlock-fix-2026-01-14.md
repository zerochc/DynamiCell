# 策略死锁问题分析与修复

## 问题日期
2026-01-14

## 问题现象
服务重启时，两个策略陷入死锁状态，无限循环等待状态变为 `running`：
- strategy-c707114f5a8e4357945b224716589972 (SOL)
- strategy-e6383f6021494dca84a4f5bda36aa786 (XRP)

日志显示：
```
2026-01-14 23:21:XX | INFO | valuecell.agents.common.trading._internal.stream_controller:wait_running:86 
- Waiting for strategy_id=strategy-xxx to be marked as running
```

## 根本原因

### 1. 状态枚举值大小写不一致

**代码定义** (`valuecell/agents/common/trading/models.py`):
```python
class StrategyStatus(str, Enum):
    RUNNING = "running"  # 小写
    STOPPED = "stopped"  # 小写
```

**数据库实际值**:
- `status = "STOPPED"` (大写)
- 可能原因：手动修复脚本使用了大写字符串

### 2. 状态检查逻辑

`stream_controller.py` 的 `wait_running()` 方法等待条件：
```python
while not strategy_persistence.strategy_running(self.strategy_id):
    # 一直等待...
```

`strategy_persistence.strategy_running()` 检查：
```python
strategy.status == agent_models.StrategyStatus.RUNNING.value  # "running" (小写)
```

**结果**：
- 数据库 `status = "STOPPED"` (大写)
- 检查条件 `== "running"` (小写)  
- 条件永远不满足 → **死锁**

### 3. 触发场景

根据用户反馈，死锁发生在 **止损后重启**：

1. 策略触发止损 → 状态设置为某个值
2. 尝试重启策略 → 进入 `wait_running()` 等待
3. 但由于大小写不匹配，状态检查失败
4. 永久等待 → 死锁

## 修复步骤

### 立即修复（已完成）

1. **修复数据库中的状态大小写**：
```sql
UPDATE strategies 
SET status = 'stopped',  -- 使用小写
    updated_at = CURRENT_TIMESTAMP
WHERE strategy_id IN (
    'strategy-c707114f5a8e4357945b224716589972',
    'strategy-e6383f6021494dca84a4f5bda36aa786'
);
```

执行脚本：`python fix_status_case.py`

2. **验证修复**：
   - SOL: `stopped` (小写) ✓
   - XRP: `stopped` (小写) ✓

### 长期建议

1. **统一使用枚举值**：
   ```python
   # 推荐做法
   from valuecell.agents.common.trading.models import StrategyStatus
   
   repo.upsert_strategy(
       strategy_id=id, 
       status=StrategyStatus.STOPPED.value  # 使用枚举的 .value
   )
   ```

2. **添加数据库约束**（可选）：
   ```sql
   ALTER TABLE strategies 
   ADD CONSTRAINT check_status_lowercase 
   CHECK (status IN ('running', 'stopped'));
   ```

3. **添加状态验证**：
   在 `upsert_strategy` 中添加验证逻辑，确保传入的状态值与枚举一致。

4. **改进等待逻辑**：
   在 `wait_running()` 中添加更详细的日志和超时处理：
   ```python
   async def wait_running(self) -> None:
       self.transition_to(ControllerState.WAITING_RUNNING)
       since = datetime.now()
       try:
           while not strategy_persistence.strategy_running(self.strategy_id):
               elapsed = (datetime.now() - since).total_seconds()
               if elapsed > self.timeout_s:
                   # 记录当前实际状态，方便调试
                   actual_status = repo.get_strategy_by_strategy_id(
                       self.strategy_id
                   ).status
                   logger.error(
                       "Timeout waiting for strategy_id={} to be marked as running. "
                       "Current status in DB: {}, Expected: {}",
                       self.strategy_id,
                       actual_status,
                       StrategyStatus.RUNNING.value,
                   )
                   break
               await asyncio.sleep(1)
               logger.info(...)
       except Exception:
           logger.exception(...)
       self.transition_to(ControllerState.RUNNING)
   ```

## 相关文件

- `valuecell/agents/common/trading/models.py` - 状态枚举定义
- `valuecell/agents/common/trading/_internal/stream_controller.py` - 等待逻辑
- `valuecell/server/services/strategy_persistence.py` - 状态检查
- `valuecell/server/api/routers/strategy.py` - API 状态更新
- `fix_status_case.py` - 修复脚本（已执行）
- `check_strategy_status.py` - 检查脚本

## 后续行动

- [x] 修复当前死锁状态
- [ ] 审查所有状态设置代码，确保使用枚举值
- [ ] 添加单元测试覆盖状态转换逻辑
- [ ] 考虑添加数据库迁移，统一现有所有状态值为小写
- [ ] 改进日志记录，在状态不匹配时记录详细信息

## 总结

这是一个典型的 **字符串比较大小写敏感** 导致的死锁问题。虽然 Python 枚举定义了标准值，但在数据库层面写入了不一致的大小写格式，导致运行时检查失败。

**关键教训**：
1. 始终使用枚举的 `.value` 而非硬编码字符串
2. 在关键状态检查处添加详细日志
3. 数据库操作应该有统一的接口和验证层
