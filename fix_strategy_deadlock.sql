-- 修复策略死锁 - 将卡死的策略状态更新为 STOPPED
-- 执行此SQL后，可以手动重启服务

-- 首先查看当前这两个策略的状态
SELECT 
    strategy_id,
    name,
    status,
    created_at,
    updated_at,
    strategy_metadata
FROM strategies 
WHERE strategy_id IN (
    'strategy-c707114f5a8e4357945b224716589972',
    'strategy-e6383f6021494dca84a4f5bda36aa786'
);

-- 将状态更新为 STOPPED
UPDATE strategies 
SET 
    status = 'STOPPED',
    updated_at = CURRENT_TIMESTAMP
WHERE strategy_id IN (
    'strategy-c707114f5a8e4357945b224716589972',
    'strategy-e6383f6021494dca84a4f5bda36aa786'
);

-- 验证更新结果
SELECT 
    strategy_id,
    name, 
    status,
    updated_at
FROM strategies 
WHERE strategy_id IN (
    'strategy-c707114f5a8e4357945b224716589972',
    'strategy-e6383f6021494dca84a4f5bda36aa786'
);
