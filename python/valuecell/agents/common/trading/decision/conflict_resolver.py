"""
冲突解决器 (Conflict Resolver)

解决 AI 预测与网格策略之间的指令冲突，确保策略执行的一致性。
实现双重验证机制：AI 置信度 + 实际指标验证。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from loguru import logger

from valuecell.agents.common.trading.models import (
    GridBias,
    InstrumentRef,
    MarketRegime,
    PredictionResult,
    PriceMode,
    TradeDecisionAction,
    TradeInstruction,
    TradeSide,
    TradingConfig,
)
from valuecell.utils.uuid import generate_uuid


class ConflictResolver:
    """
    冲突解决器 - 结合 AI 置信度和实际指标验证
    
    优先级：AI (验证通过) > 网格
    """
    
    def __init__(self, config: TradingConfig):
        self._config = config
        
        # 可配置的验证阈值
        self._min_confidence = config.ai_min_confidence  # AI 最低置信度
        self._indicator_thresholds = {
            'funding_rate_extreme': 0.015,  # ±1.5%
            'price_deviation_max': 0.05,    # ±5%
            'oi_velocity_min': 0.003,       # 0.3%
        }
        
        # 平仓冷却机制
        self._last_conflict_close_ts = 0  # 上次因方向冲突平仓的时间戳
        self._cooldown_cycles = 3  # 冷却周期数（默认3个周期）
    
    def validate_ai_prediction(
        self, 
        prediction: PredictionResult, 
        indicators: dict
    ) -> Tuple[bool, str]:
        """
        验证 AI 预测是否可信（双重验证：置信度 + 指标）
        
        Args:
            prediction: AI 预测结果
            indicators: 当前市场指标
            
        Returns:
            (is_valid, reason)
        """
        # 1. 置信度检查
        if prediction.confidence < self._min_confidence:
            return False, f"AI confidence too low: {prediction.confidence:.2f} < {self._min_confidence}"
        
        # 2. 指标一致性验证
        regime = prediction.market_regime
        
        # 2.1 趋势预测的验证
        if regime in [MarketRegime.TRENDING_UP, MarketRegime.TRENDING_DOWN]:
            # 检查资金费率是否支持趋势
            funding_rates = indicators.get('funding_rate', {})
            if funding_rates:
                avg_fr = sum(funding_rates.values()) / len(funding_rates)
                if abs(avg_fr) > self._indicator_thresholds['funding_rate_extreme']:
                    return False, f"Funding rate extreme ({avg_fr:.4f}%), rejecting trend prediction"
                
                # 趋势方向与资金费率应一致
                expected_sign = 1 if regime == MarketRegime.TRENDING_UP else -1
                if avg_fr * expected_sign < 0:
                    # 资金费率方向相反，降低信任
                    logger.warning(f"Funding rate direction conflicts with {regime.value}: {avg_fr:.4f}%")
        
        # 2.2 震荡预测的验证
        elif regime == MarketRegime.RANGING:
            # 资金费率应接近中性
            funding_rates = indicators.get('funding_rate', {})
            if funding_rates:
                avg_fr = abs(sum(funding_rates.values()) / len(funding_rates))
                if avg_fr > self._indicator_thresholds['funding_rate_extreme'] / 2:
                    return False, f"Funding rate not neutral ({avg_fr:.4f}%), rejecting ranging prediction"
        
        # 2.3 高风险预测容易通过（谨慎为主）
        elif regime == MarketRegime.HIGH_RISK:
            pass
        
        return True, "Validation passed"
    
    def resolve(
        self,
        ai_prediction: Optional[PredictionResult],
        grid_instructions: List[TradeInstruction],
        current_indicators: dict,
        current_positions: dict,
        is_fresh_prediction: bool = False,
        current_ts: int = 0
    ) -> Tuple[List[TradeInstruction], str]:
        """
        解决 AI 与网格的冲突
        
        Args:
            ai_prediction: AI 预测结果（可能为 None）
            grid_instructions: 网格策略生成的指令
            current_indicators: 当前市场指标
            current_positions: 当前持仓
            
        Returns:
            (final_instructions, resolution_reason)
        """
        # 1. 如果没有 AI 预测，直接使用网格
        if ai_prediction is None:
            return grid_instructions, "No AI prediction, using grid strategy"
        
        # 2. AI验证已在hybrid_composer中完成，这里只处理冲突检测
        # （移除验证逻辑，传入的ai_prediction已经是验证通过的）
        
        # 3. AI 预测通过验证，检查是否需要阻止网格
        regime = ai_prediction.market_regime
        
        # 3.1 高风险模式：仅允许平仓
        if regime == MarketRegime.HIGH_RISK:
            closing_only = [
                inst for inst in grid_instructions 
                if self._is_closing_instruction(inst, current_positions)
            ]
            blocked = len(grid_instructions) - len(closing_only)
            logger.warning(f"⚠️ High risk mode: blocked {blocked} opening instructions")
            return closing_only, f"High risk mode: blocked {blocked} opening instructions"
        
        # 3.2 检查方向冲突 - 基于当前持仓而非网格指令
        ai_bias = ai_prediction.grid_params.bias
        position_bias = self._infer_position_bias(current_positions)
        
        # 建议1修复：不管缓存还是新AI，都要验证并过滤冲突指令
        # 这修复了grid生成BUY平空仓（short bias下）却未被过滤的问题
        
        # 强制验证grid指令与AI bias的对齐性
        if grid_instructions and ai_bias != GridBias.NEUTRAL:
            is_aligned = self._validate_grid_alignment(
                grid_instructions, ai_bias, current_positions
            )
            
            if not is_aligned:
                logger.warning(
                    f"⚠️ Grid instructions NOT aligned with AI bias={ai_bias.value}, filtering... "
                    f"(is_fresh={is_fresh_prediction})"
                )
                # 过滤不对齐的指令
                aligned_instructions = self._filter_misaligned_instructions(
                    grid_instructions, ai_bias, current_positions
                )
                filtered_count = len(grid_instructions) - len(aligned_instructions)
                
                reason_prefix = "Fresh AI" if is_fresh_prediction else "Cached AI"
                return aligned_instructions, f"{reason_prefix}: filtered {filtered_count} misaligned instruction(s)"
            else:
                logger.debug(f"✅ Grid instructions aligned with AI bias={ai_bias.value}")
        
        # 对于缓存预测，通过验证后继续正常流程
        if not is_fresh_prediction:
            logger.info(f"Using cached AI prediction (bias={ai_bias.value}), grid aligned")
            return grid_instructions, f"Cached prediction, grid aligned with AI ({ai_bias.value})"
        
        # 检查冷却期
        decide_interval = self._config.decide_interval
        cooldown_time = self._cooldown_cycles * decide_interval
        if self._last_conflict_close_ts > 0 and current_ts > 0:
            time_since_last_close = current_ts - self._last_conflict_close_ts
            if time_since_last_close < cooldown_time:
                remaining = cooldown_time - time_since_last_close
                logger.info(f"Cooldown active: {remaining}s remaining, skipping conflict check")
                return grid_instructions, f"In cooldown period ({remaining}s), grid aligned with AI"
        
        if ai_bias != GridBias.NEUTRAL and position_bias != GridBias.NEUTRAL and ai_bias != position_bias:
            # 方向冲突：当前持仓方向与AI建议相反
            logger.warning(f"⚠️ Direction conflict: AI={ai_bias.value}, Current Position={position_bias.value}")
            
            # 生成平仓指令
            close_instructions = self._generate_close_instructions(
                current_positions, 
                target_bias=ai_bias
            )
            
            if close_instructions:
                # 记录平仓时间戳
                if current_ts > 0:
                    self._last_conflict_close_ts = current_ts
                    logger.info(f"Recorded conflict close timestamp: {current_ts}")
                return close_instructions, f"Direction conflict: closing {position_bias.value} positions for {ai_bias.value}"
            else:
                # 没有需要平仓的持仓，允许网格执行（但会受 bias 影响）
                return grid_instructions, f"Direction aligned after check: {ai_bias.value}"
        
        # 3.3 方向一致或无冲突，正常执行网格
        logger.info(f"✅ No conflict, executing grid with AI bias={ai_bias.value}")
        return grid_instructions, f"No conflict, grid aligned with AI ({ai_bias.value})"
    
    def _is_closing_instruction(self, inst: TradeInstruction, positions: dict) -> bool:
        """判断指令是否为平仓"""
        symbol = inst.instrument.symbol
        pos = positions.get(symbol)
        if not pos or pos.quantity == 0:
            return False
        
        # 检查方向是否相反
        if pos.quantity > 0 and inst.side == TradeSide.SELL:
            return True
        if pos.quantity < 0 and inst.side == TradeSide.BUY:
            return True
        return False
    
    def _infer_grid_bias(self, instructions: List[TradeInstruction], positions: dict) -> GridBias:
        """推断网格当前倾向"""
        if not instructions:
            return GridBias.NEUTRAL
        
        # 统计开仓方向
        opens = [
            inst for inst in instructions 
            if not self._is_closing_instruction(inst, positions)
        ]
        
        buy_count = sum(1 for inst in opens if inst.side == TradeSide.BUY)
        sell_count = sum(1 for inst in opens if inst.side == TradeSide.SELL)
        
        if buy_count > sell_count:
            return GridBias.LONG
        elif sell_count > buy_count:
            return GridBias.SHORT
        return GridBias.NEUTRAL
    
    def _infer_position_bias(self, positions: dict) -> GridBias:
        """从当前持仓推断整体方向"""
        if not positions:
            return GridBias.NEUTRAL
        
        # 统计多空持仓数量
        total_long_qty = 0.0
        total_short_qty = 0.0
        
        for symbol, pos in positions.items():
            qty = pos.quantity
            if qty > 0:
                total_long_qty += qty
            elif qty < 0:
                total_short_qty += abs(qty)
        
        # 判断整体方向
        if total_long_qty > total_short_qty * 1.2:  # 多头占优(20%阈值)
            return GridBias.LONG
        elif total_short_qty > total_long_qty * 1.2:  # 空头占优
            return GridBias.SHORT
        return GridBias.NEUTRAL
    
    def _generate_close_instructions(
        self,
        current_positions: dict,
        target_bias: GridBias
    ) -> List[TradeInstruction]:
        """
        生成平仓指令（平掉与目标 bias 相反的仓位）
        
        Args:
            current_positions: 当前持仓
            target_bias: 目标偏向（long/short/neutral）
            
        Returns:
            平仓指令列表
        """
        instructions = []
        compose_id = generate_uuid("conflict_close")
        
        for symbol, pos in current_positions.items():
            quantity = pos.quantity
            if quantity == 0:
                continue
            
            # 判断是否需要平仓
            should_close = False
            if target_bias == GridBias.LONG and quantity < 0:
                # 目标偏多，平掉空仓
                should_close = True
            elif target_bias == GridBias.SHORT and quantity > 0:
                # 目标偏空，平掉多仓
                should_close = True
            elif target_bias == GridBias.NEUTRAL:
                # 目标中性，平掉所有
                should_close = True
            
            if should_close:
                side = TradeSide.SELL if quantity > 0 else TradeSide.BUY
                action = (
                    TradeDecisionAction.CLOSE_LONG
                    if quantity > 0
                    else TradeDecisionAction.CLOSE_SHORT
                )
                
                inst = TradeInstruction(
                    instruction_id=generate_uuid("inst"),
                    compose_id=compose_id,
                    instrument=pos.instrument,
                    action=action,
                    side=side,
                    quantity=abs(quantity),
                    price_mode=PriceMode.MARKET,
                    meta={
                        "rationale": f"AI-directed close: switching to {target_bias.value} bias",
                        "reduceOnly": True,
                    },
                )
                instructions.append(inst)
        
        return instructions
    
    def _validate_grid_alignment(
        self, 
        instructions: List[TradeInstruction], 
        ai_bias: GridBias,
        positions: dict
    ) -> bool:
        """
        验证网格指令是否与AI bias对齐
        
        Args:
            instructions: 网格生成的指令列表
            ai_bias: AI预测的bias方向
            positions: 当前持仓
            
        Returns:
            True if all instructions are aligned, False otherwise
        """
        for inst in instructions:
            symbol = inst.instrument.symbol
            pos = positions.get(symbol)
            
            # 检查是否是平仓指令
            is_closing = self._is_closing_instruction(inst, positions)
            
            if is_closing and pos:
                # 平仓指令：检查是否平掉了与AI bias相反的仓位
                if ai_bias == GridBias.SHORT and pos.quantity > 0:
                    # AI建议做空，平多仓 OK
                    continue
                elif ai_bias == GridBias.LONG and pos.quantity < 0:
                    # AI建议做多，平空仓 OK
                    continue
                elif ai_bias == GridBias.SHORT and pos.quantity < 0:
                    # AI建议做空，但在平空仓 NOT OK
                    logger.warning(
                        f"⚠️ Misaligned: trying to close SHORT position while AI bias=SHORT "
                        f"(symbol={symbol}, qty={pos.quantity:.4f})"
                    )
                    return False
                elif ai_bias == GridBias.LONG and pos.quantity > 0:
                    # AI建议做多，但在平多仓 NOT OK
                    logger.warning(
                        f"⚠️ Misaligned: trying to close LONG position while AI bias=LONG "
                        f"(symbol={symbol}, qty={pos.quantity:.4f})"
                    )
                    return False
            elif not is_closing:
                # 开仓指令：检查方向是否与AI bias一致
                if ai_bias == GridBias.SHORT and inst.side == TradeSide.BUY:
                    logger.warning(
                        f"⚠️ Misaligned: trying to open LONG while AI bias=SHORT "
                        f"(symbol={symbol})"
                    )
                    return False
                elif ai_bias == GridBias.LONG and inst.side == TradeSide.SELL:
                    logger.warning(
                        f"⚠️ Misaligned: trying to open SHORT while AI bias=LONG "
                        f"(symbol={symbol})"
                    )
                    return False
        
        return True
    
    def _filter_misaligned_instructions(
        self,
        instructions: List[TradeInstruction],
        ai_bias: GridBias,
        positions: dict
    ) -> List[TradeInstruction]:
        """
        过滤掉与AI bias不对齐的指令
        
        Args:
            instructions: 原始指令列表
            ai_bias: AI预测的bias方向
            positions: 当前持仓
            
        Returns:
            过滤后的指令列表
        """
        aligned = []
        filtered_count = 0
        
        for inst in instructions:
            symbol = inst.instrument.symbol
            pos = positions.get(symbol)
            
            is_closing = self._is_closing_instruction(inst, positions)
            should_keep = False
            
            if is_closing and pos:
                # 允许平掉与AI bias相反的仓位
                if (ai_bias == GridBias.SHORT and pos.quantity > 0) or \
                   (ai_bias == GridBias.LONG and pos.quantity < 0):
                    should_keep = True
                    logger.debug(f"Keeping close instruction: {symbol} {inst.side.value} (aligned with AI bias={ai_bias.value})")
                else:
                    filtered_count += 1
                    logger.info(
                        f"🚫 Filtered misaligned close: {symbol} {inst.side.value} qty={inst.quantity:.4f} "
                        f"(position={pos.quantity:.4f}, AI bias={ai_bias.value})"
                    )
            elif not is_closing:
                # 允许开设与AI bias一致的仓位
                if (ai_bias == GridBias.SHORT and inst.side == TradeSide.SELL) or \
                   (ai_bias == GridBias.LONG and inst.side == TradeSide.BUY):
                    should_keep = True
                    logger.debug(f"Keeping open instruction: {symbol} {inst.side.value} (aligned with AI bias={ai_bias.value})")
                else:
                    filtered_count += 1
                    logger.info(
                        f"🚫 Filtered misaligned open: {symbol} {inst.side.value} qty={inst.quantity:.4f} "
                        f"(AI bias={ai_bias.value})"
                    )
            
            if should_keep:
                aligned.append(inst)
        
        if filtered_count > 0:
            logger.warning(f"⚠️ Filtered {filtered_count} misaligned instruction(s) out of {len(instructions)}")
        
        return aligned
