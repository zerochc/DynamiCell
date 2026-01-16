"""修复策略死锁 - 更新策略状态为 STOPPED，以便重启"""

from loguru import logger
from valuecell.server.db.repositories.strategy_repository import (
    get_strategy_repository,
)
from valuecell.agents.common.trading import models as agent_models


def fix_deadlocked_strategies():
    """将卡死的策略状态更新为 STOPPED"""
    
    # 从日志中识别的死锁策略 ID
    deadlocked_strategy_ids = [
        "strategy-c707114f5a8e4357945b224716589972",
        "strategy-e6383f6021494dca84a4f5bda36aa786",
    ]
    
    repo = get_strategy_repository()
    
    for strategy_id in deadlocked_strategy_ids:
        try:
            # 获取当前策略信息
            strategy = repo.get_strategy_by_strategy_id(strategy_id)
            
            if strategy is None:
                logger.warning(f"策略 {strategy_id} 不存在")
                continue
            
            logger.info(f"当前状态: {strategy_id} -> {strategy.status}")
            
            # 更新状态为 STOPPED
            updated = repo.upsert_strategy(
                strategy_id, 
                status=agent_models.StrategyStatus.STOPPED.value
            )
            
            if updated:
                logger.success(f"✓ 已将策略 {strategy_id} 状态更新为 STOPPED")
            else:
                logger.error(f"✗ 更新策略 {strategy_id} 状态失败")
                
        except Exception as e:
            logger.exception(f"处理策略 {strategy_id} 时出错: {e}")
    
    logger.info("\n修复完成！现在可以手动重启服务了。")


if __name__ == "__main__":
    logger.info("开始修复策略死锁问题...")
    fix_deadlocked_strategies()
