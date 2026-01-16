"""Position close service for manual position closure."""

from typing import Optional

from fastapi import HTTPException
from loguru import logger
from sqlalchemy.orm import Session

from valuecell.agents.common.trading.execution.ccxt_trading import CCXTExecutionGateway
from valuecell.agents.common.trading.models import (
    InstrumentRef,
    TradeInstruction,
    TradeSide,
    TxStatus,
)
from valuecell.server.api.schemas.strategy import ManualClosePositionData
from valuecell.server.db.repositories import get_strategy_repository


async def close_position_for_strategy(
    strategy_id: str,
    symbol: str,
    close_ratio: float,
    db: Session,
) -> ManualClosePositionData:
    """Close position for a specific strategy and symbol.

    Args:
        strategy_id: Strategy ID
        symbol: Trading symbol (BTC/USDT format)
        close_ratio: Ratio to close (0.0-1.0)
        db: Database session

    Returns:
        ManualClosePositionData with execution details

    Raises:
        HTTPException: If strategy not found, position not found, or execution fails
    """
    logger.info(
        f"🔄 Manual close position: strategy={strategy_id}, symbol={symbol}, ratio={close_ratio}"
    )

    # 1. 获取策略配置
    repo = get_strategy_repository(db_session=db)
    strategy = repo.get_strategy_by_strategy_id(strategy_id)
    if not strategy:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")

    # 2. 初始化交易网关
    config = strategy.config or {}
    exchange_config = config.get("exchange_config", {})

    if not exchange_config.get("exchange_id"):
        raise HTTPException(
            status_code=400, detail="Exchange ID not configured for strategy"
        )

    gateway = CCXTExecutionGateway(
        exchange_id=exchange_config.get("exchange_id", "okx"),
        api_key=exchange_config.get("api_key", ""),
        secret_key=exchange_config.get("secret_key", ""),
        passphrase=exchange_config.get("passphrase"),
        default_type=exchange_config.get("default_type", "swap"),
    )

    # 3. 标准化交易对格式 (统一使用 BTC/USDT 格式)
    normalized_symbol = symbol.replace("-", "/")

    # 4. 获取当前持仓 - 直接从交易所获取最新数据
    try:
        # 先尝试从交易所获取所有持仓
        all_positions = await gateway.fetch_positions()
        
        # 查找目标交易对的持仓
        position = None
        for pos in all_positions:
            pos_symbol = pos.get("symbol", "")
            # 标准化交易所返回的symbol格式进行匹配
            # 交易所可能返回 "BTC/USDT:USDT" 或 "BTC/USDT"
            normalized_pos_symbol = pos_symbol.split(":")[0].replace("-", "/")
            if normalized_pos_symbol == normalized_symbol:
                position = pos
                break
        
        if not position:
            # 如果在所有持仓中找不到，尝试只查询这个symbol
            logger.warning(f"Symbol {normalized_symbol} not found in all positions, trying direct fetch")
            positions = await gateway.fetch_positions([normalized_symbol])
            if positions:
                position = positions[0]
            
    except Exception as e:
        logger.error(f"Failed to fetch positions for {normalized_symbol}: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch positions: {str(e)}"
        )

    if not position:
        raise HTTPException(
            status_code=404, detail=f"No position found for {normalized_symbol}"
        )

    # 获取持仓数量和方向
    # 注意：CCXT的contracts字段是绝对值，需要根据side判断方向
    # 优先使用positionAmt，它保留了正负号（正=多头，负=空头）
    position_amt = position.get("positionAmt")
    if position_amt:
        # positionAmt 有符号，直接使用
        if isinstance(position_amt, str):
            current_qty = float(position_amt)
        else:
            current_qty = position_amt
    else:
        # Fallback: 使用contracts（绝对值）+ side字段
        contracts = position.get("contracts", 0.0)
        side_str = position.get("side", "").lower()
        
        if side_str == "short":
            current_qty = -abs(contracts)  # 空头用负数
        elif side_str == "long":
            current_qty = abs(contracts)   # 多头用正数
        else:
            current_qty = contracts  # 未知，使用原值

    logger.info(f"  📊 Current position: {current_qty} contracts (side: {position.get('side', 'unknown')})")
    logger.info(f"  📊 Position data: {position}")

    if current_qty == 0:
        raise HTTPException(
            status_code=400,
            detail=f"Position quantity is zero for {normalized_symbol}",
        )

    # 5. 计算平仓数量（绝对值）
    close_qty = abs(current_qty) * close_ratio

    logger.info(f"  📉 Closing quantity: {close_qty} ({close_ratio*100:.1f}%)")

    # 6. 确定平仓方向（根据持仓的正负号）
    if current_qty > 0:
        # Long position (+) -> sell to close
        side = TradeSide.SELL
        action = "close_long"
        logger.info(f"  ↘️ Closing LONG position (SELL {close_qty} contracts)")
    else:
        # Short position (-) -> buy to close
        side = TradeSide.BUY
        action = "close_short"
        logger.info(f"  ↗️ Closing SHORT position (BUY {close_qty} contracts)")

    # 7. 创建平仓指令
    from datetime import datetime
    compose_id = f"manual_close_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    
    instruction = TradeInstruction(
        instruction_id=f"manual_close_{strategy_id}_{normalized_symbol.replace('/', '-')}",
        compose_id=compose_id,  # 添加compose_id
        instrument=InstrumentRef(symbol=normalized_symbol),
        quantity=close_qty,
        side=side,
        meta={
            "action": action,
            "reduceOnly": True,  # 确保是平仓单
        },
    )

    # 8. 执行平仓
    logger.info(f"  🚀 Executing close order...")
    try:
        results = await gateway.execute([instruction])
    except Exception as e:
        logger.error(f"Failed to execute close order: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to execute close order: {str(e)}"
        )

    if not results:
        raise HTTPException(status_code=500, detail="No execution result received")

    result = results[0]

    # 检查执行状态
    if result.status == TxStatus.ERROR:
        logger.error(f"  ❌ Close order failed: {result.reason}")
        raise HTTPException(
            status_code=500, detail=f"Close order failed: {result.reason}"
        )

    if result.filled_qty == 0:
        logger.warning(f"  ⚠️ Close order not filled")
        raise HTTPException(status_code=500, detail="Close order was not filled")

    logger.info(f"  ✅ Position closed: {result.filled_qty} contracts")

    # 9. 返回结果
    return ManualClosePositionData(
        strategyId=strategy_id,
        symbol=normalized_symbol,
        closedQuantity=result.filled_qty,
        closeRatio=close_ratio,
        message=f"Closed {close_ratio*100:.1f}% of position ({result.filled_qty} contracts)",
    )
