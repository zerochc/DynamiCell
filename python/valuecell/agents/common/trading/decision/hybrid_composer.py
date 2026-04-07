"""
混合编排器 (Hybrid Composer)

协调 AI 预测和网格策略，实现基于成功周期计数的混合决策模式。
核心特性：
- 每 N 个成功周期调用一次 AI 预测
- 网格策略日常执行
- 冲突解决确保策略一致性
"""

from __future__ import annotations

from typing import List, Optional

from loguru import logger

from valuecell.agents.common.trading.constants import (
    FEATURE_GROUP_BY_KEY,
    FEATURE_GROUP_BY_MARKET_SNAPSHOT,
)
from valuecell.agents.common.trading.decision.conflict_resolver import ConflictResolver
from valuecell.agents.common.trading.decision.grid_composer.grid_composer import (
    GridComposer,
)
from valuecell.agents.common.trading.decision.interfaces import BaseComposer
from valuecell.agents.common.trading.decision.trend_analyzer import TrendAnalyzer, TrendResult
from valuecell.agents.common.trading.decision.trend_predictor import TrendPredictor
from valuecell.agents.common.trading.models import (
    ComposeContext,
    ComposeResult,
    FeatureVector,
    PredictionResult,
    StrategyMode,
    TradeDecisionAction,
    UserRequest,
)
from valuecell.agents.common.trading.retry import RetryContext, retry_with_backoff


class HybridComposer(BaseComposer):
    """
    混合编排器 - 协调 AI 预测和网格策略
    
    核心逻辑：
    1. 每 N 个成功周期调用一次 AI 预测（N = AI间隔 / 决策间隔）
    2. 常规周期执行网格策略
    3. 使用冲突解决器确保 AI 和网格指令一致
    """
    
    def __init__(self, request: UserRequest):
        super().__init__(request)
        
        # 数据驱动趋势分析器（新）
        self._trend_analyzer = TrendAnalyzer(request)
        
        # AI 预测器（保留用于配置切换）
        self._trend_predictor = TrendPredictor(request)
        
        # 网格编排器
        self._grid_composer = GridComposer(request)
        
        # 冲突解决器
        self._conflict_resolver = ConflictResolver(request.trading_config)
        
        # 是否使用数据驱动趋势分析（默认True，设为False则回退到LLM）
        self._use_data_driven_trend = True
        
        # 当前趋势分析结果（缓存）
        self._current_trend_result: Optional[TrendResult] = None
        
        # 周期计数（基于成功执行的周期数）- 仅在使用LLM时有效
        self._successful_cycles_since_ai = 0
        
        # 当前AI预测结果（缓存）- 仅在使用LLM时有效
        self._current_prediction: Optional[PredictionResult] = None
        
        # 辅助：时间戳追踪（仅用于日志）
        self._last_ai_prediction_ts = 0
        
        # 重试上下文（用于 AI 预测失败重试）
        self._ai_retry_context = RetryContext()
        
        # 平仓后开仓冷却机制（防止平仓后立即开仓）
        self._last_close_ts = 0
        self._close_cooldown_cycles = 3  # 平仓后等待3个周期再开仓
    
    def reload_params(self, params: dict) -> dict:
        """
        热重载策略参数（无需重启引擎）
        
        从优化器读取最新参数后调用此方法，更新 GridComposer 的所有关键参数。
        这样模拟盘和实盘都能在下一周期立即使用最新参数。
        
        Args:
            params: 从 current_strategy_params.json 读取的参数字典
            
        Returns:
            实际更新的字段列表
        """
        from ..models import TradingConfig
        
        tc = self._grid_composer._request.trading_config
        
        # TradingConfig 字段映射: optimizer_key -> (config_key, validator_fn)
        PARAM_MAP = {
            'tier1_tp_threshold_pct': ('tier1_tp_threshold_pct', float),
            'tier2_tp_threshold_pct': ('tier2_tp_threshold_pct', float),
            'tier3_tp_threshold_pct': ('tier3_tp_threshold_pct', float),
            'tier4_tp_threshold_pct': ('tier4_tp_threshold_pct', float),
            'trailing_stop_drawdown_pct': ('trailing_stop_drawdown_pct', float),
            'min_profit_for_trailing_pct': ('min_profit_for_trailing_pct', float),
            'stop_loss_pct': ('stop_loss_pct', float),
            'take_profit_pct': ('take_profit_pct', float),
        }
        
        updated = []
        for optimizer_key, (config_key, validator) in PARAM_MAP.items():
            if optimizer_key in params:
                old_val = getattr(tc, config_key, None)
                new_val = validator(params[optimizer_key])
                if old_val is not None and abs(old_val - new_val) > 1e-9:
                    setattr(tc, config_key, new_val)
                    updated.append((config_key, old_val, new_val))
        
        # 同步 GridComposer 的实例属性（有些逻辑直接读实例属性）
        gc = self._grid_composer
        if 'max_loss_per_trade_pct' in params or 'max_loss_per_trade' in params:
            key = 'max_loss_per_trade_pct' if 'max_loss_per_trade_pct' in params else 'max_loss_per_trade'
            old_val = gc._max_loss_per_trade_pct
            new_val = float(params[key])
            if abs(old_val - new_val) > 1e-9:
                gc._max_loss_per_trade_pct = new_val
                updated.append(('_max_loss_per_trade_pct', old_val, new_val))
        
        if updated:
            logger.info(
                f"  [HybridComposer] 热重载 {len(updated)} 个参数: "
                + ", ".join(f"{k}={old}->{new}" for k, old, new in updated)
            )
        
        return updated
    
    async def compose(self, context: ComposeContext) -> ComposeResult:
        """
        执行混合策略决策
        
        Args:
            context: 决策上下文（包含特征、持仓、摘要等）
            
        Returns:
            决策结果（包含交易指令、理由、停止信号）
        """
        # 根据配置选择趋势判断方式
        if self._use_data_driven_trend:
            return await self._compose_with_data_driven_trend(context)
        else:
            return await self._compose_with_llm_prediction(context)
    
    async def _compose_with_data_driven_trend(self, context: ComposeContext) -> ComposeResult:
        """
        使用数据驱动趋势分析进行决策（每周期执行）
        """
        # 1. 执行数据驱动趋势分析
        trend_result = self._trend_analyzer.analyze(context)
        self._current_trend_result = trend_result
        
        logger.info(
            f"📊 Data-Driven Trend: score={trend_result.trend_score:.1f}, "
            f"regime={trend_result.market_regime.value}, "
            f"mode={trend_result.strategy_mode.value}, "
            f"bias={trend_result.bias.value}"
        )
        
        # 2. 将趋势结果传递给网格编排器
        grid_result = await self._grid_composer.compose(
            context, 
            trend_bias=trend_result.bias,
            strategy_mode=trend_result.strategy_mode,
            trend_score=trend_result.trend_score
        )
        grid_instructions = grid_result.instructions
        
        logger.info(f"📊 Grid strategy generated {len(grid_instructions)} instructions")
        
        # 3. 提取当前指标（用于冲突检测）
        current_indicators = self._extract_indicators(context.features)
        current_positions = context.portfolio.positions
        
        # 4. 简化冲突检查（数据驱动模式下不需要复杂的AI冲突检测）
        final_instructions = grid_instructions
        resolution_reason = f"Data-driven trend: {trend_result.market_regime.value}, bias={trend_result.bias.value}"
        
        # 5. 检查是否需要暂停开仓（高风险或PAUSE模式）
        if trend_result.strategy_mode == StrategyMode.PAUSE:
            # 只保留平仓指令，过滤开仓指令
            open_actions = {TradeDecisionAction.OPEN_LONG, TradeDecisionAction.OPEN_SHORT}
            final_instructions = [
                inst for inst in grid_instructions 
                if inst.action not in open_actions
            ]
            resolution_reason = f"HIGH_RISK: Paused opening, kept {len(final_instructions)} close instructions"
            logger.warning(f"⚠️ {resolution_reason}")
        
        # 5.5 检查平仓后开仓冷却期
        if self._is_in_close_cooldown(context.ts):
            open_actions = {TradeDecisionAction.OPEN_LONG, TradeDecisionAction.OPEN_SHORT}
            before_count = len(final_instructions)
            final_instructions = [
                inst for inst in final_instructions
                if inst.action not in open_actions
            ]
            filtered_count = before_count - len(final_instructions)
            if filtered_count > 0:
                remaining_cooldown = self._get_remaining_cooldown(context.ts)
                logger.info(
                    f"⏳ Close cooldown active: filtered {filtered_count} opening instruction(s), "
                    f"{remaining_cooldown:.0f}s remaining"
                )
                resolution_reason = f"Close cooldown: filtered {filtered_count} opens, {remaining_cooldown:.0f}s remaining"
        
        # 5.6 记录平仓时间戳（用于冷却期计算）
        close_actions = {TradeDecisionAction.CLOSE_LONG, TradeDecisionAction.CLOSE_SHORT}
        has_close_instruction = any(inst.action in close_actions for inst in final_instructions)
        
        # ✅ 修复：只有在确实有持仓且生成平仓指令时才记录cooldown
        has_actual_position = len(context.portfolio.positions) > 0
        
        if has_close_instruction and has_actual_position:
            self._last_close_ts = context.ts
            logger.info(f"📝 Recorded close timestamp for cooldown: {context.ts}")
        elif has_close_instruction and not has_actual_position:
            # 调试日志：检测到虚拟平仓指令
            logger.debug(
                f"🔍 Close instruction generated but no position exists, "
                f"skipping cooldown record"
            )
        
        logger.info(f"📝 Final instructions: {len(final_instructions)}")
        
        # 6. 组合最终结果
        rationale = self._build_data_driven_rationale(
            grid_rationale=grid_result.rationale,
            trend_result=trend_result,
            resolution_reason=resolution_reason,
            final_instruction_count=len(final_instructions)
        )
        
        return ComposeResult(
            instructions=final_instructions,
            rationale=rationale,
            should_stop=grid_result.should_stop
        )
    
    async def _compose_with_llm_prediction(self, context: ComposeContext) -> ComposeResult:
        """
        使用LLM预测进行决策（原有逻辑，作为回退）
        """
        # 读取配置（支持热更新）
        config = self._request.trading_config
        ai_interval_sec = config.ai_prediction_interval_sec  # 300s = 5分钟
        decide_interval_sec = config.decide_interval  # 60s = 1分钟
        
        # 计算需要多少个成功周期才触发 AI
        # 例如：AI间隔300s，决策间隔60s → 每5个成功周期调用一次AI
        cycles_per_ai_call = max(1, round(ai_interval_sec / decide_interval_sec))
        
        logger.debug(
            f"AI prediction cycle: {self._successful_cycles_since_ai}/{cycles_per_ai_call}"
        )
        
        # 判断是否需要调用 AI（基于周期计数）
        should_call_ai = self._successful_cycles_since_ai >= cycles_per_ai_call
        
        if should_call_ai:
            logger.info(
                f"🧠 Triggering AI prediction (after {cycles_per_ai_call} successful cycles)"
            )
            
            # 重置计数器（无论AI预测成功与否，都要等待下一个完整周期）
            self._successful_cycles_since_ai = 0
            
            # 带重试的 AI 预测（重试时间不影响周期计数）
            prediction = await retry_with_backoff(
                self._trend_predictor.predict,
                context,
                previous_prediction=self._current_prediction,
                retry_interval=config.retry_interval_sec,
                retry_context=self._ai_retry_context,
                error_message="AI prediction failed"
            )
            
            if prediction:
                # 在缓存前验证AI预测（避免低置信度预测被缓存）
                current_indicators = self._extract_indicators(context.features)
                is_valid, reason = self._conflict_resolver.validate_ai_prediction(
                    prediction, current_indicators
                )
                
                if is_valid:
                    # 只缓存通过验证的prediction
                    self._current_prediction = prediction
                    self._last_ai_prediction_ts = context.ts
                    
                    logger.info(
                        f"✅ AI Prediction accepted: {prediction.market_regime.value} "
                        f"(confidence: {prediction.confidence:.2f}, "
                        f"mode: {prediction.strategy_mode.value}, "
                        f"bias: {prediction.grid_params.bias.value})"
                    )
                else:
                    # 低置信度预测被拒绝，保持之前的有效prediction或None
                    logger.warning(
                        f"❌ AI prediction rejected: {reason}. "
                        f"Keeping previous valid prediction."
                    )
            else:
                logger.warning("AI prediction failed, will retry in next AI cycle")
        
        # 执行策略逻辑（网格或混合）
        result = await self._execute_strategy(context, self._current_prediction, should_call_ai)
        
        # 只有本次成功完成，才累加周期计数
        # （如果数据获取失败，coordinator 会跳过 compose，所以不会执行到这里）
        self._successful_cycles_since_ai += 1
        
        return result
    
    async def _execute_strategy(
        self, 
        context: ComposeContext,
        ai_prediction: Optional[PredictionResult],
        is_ai_cycle: bool = False
    ) -> ComposeResult:
        """
        执行具体策略逻辑
        
        Args:
            context: 决策上下文
            ai_prediction: AI 预测结果（可能为 None）
            is_ai_cycle: 是否是AI预测周期
            
        Returns:
            决策结果
        """
        # 1. 提取 Bias (如果有)
        trend_bias = None
        if ai_prediction and ai_prediction.grid_params:
            trend_bias = ai_prediction.grid_params.bias
            
        # 2.同样传递给 GridComposer 以便执行顺势逻辑 (Momentum Entry)
        grid_result = await self._grid_composer.compose(context, trend_bias=trend_bias)
        grid_instructions = grid_result.instructions
        
        logger.info(
            f"📊 Grid strategy generated {len(grid_instructions)} instructions"
        )
        
        # 2. 提取当前指标（用于冲突检测）
        current_indicators = self._extract_indicators(context.features)
        current_positions = context.portfolio.positions
        
        # 3. 使用冲突解决器进行检查
        # 判断是否是新的AI预测: 在AI周期且有预测结果
        is_fresh_ai = is_ai_cycle and ai_prediction is not None
        
        final_instructions, resolution_reason = self._conflict_resolver.resolve(
            ai_prediction=ai_prediction,
            grid_instructions=grid_instructions,
            current_indicators=current_indicators,
            current_positions=current_positions,
            is_fresh_prediction=is_fresh_ai,
            current_ts=context.ts
        )
        
        # 日志说明冲突解决结果
        if ai_prediction:
            logger.info(f"🔀 Conflict Resolution (with AI): {resolution_reason}")
        else:
            logger.info(f"🔀 Conflict Resolution (grid only): {resolution_reason}")
        logger.info(f"📝 Final instructions: {len(final_instructions)}")
        
        # 4. 组合最终结果
        rationale = self._build_rationale(
            grid_rationale=grid_result.rationale,
            ai_prediction=ai_prediction,
            resolution_reason=resolution_reason,
            final_instruction_count=len(final_instructions)
        )
        
        return ComposeResult(
            instructions=final_instructions,
            rationale=rationale,
            should_stop=grid_result.should_stop  # 保留止损信号
        )
    
    def _extract_indicators(self, features: List[FeatureVector]) -> dict:
        """从特征向量中提取关键指标"""
        indicators = {
            'funding_rate': {},
            'oi_velocity': {},
            'price_deviation': {},
            'orderbook_pressure': {},
        }
        
        for fv in features:
            symbol = fv.instrument.symbol
            meta = fv.meta or {}
            group = meta.get(FEATURE_GROUP_BY_KEY)
            
            # 市场快照特征
            if group == FEATURE_GROUP_BY_MARKET_SNAPSHOT:
                # 提取资金费率
                fr = fv.values.get('funding.rate')
                if fr is not None:
                    indicators['funding_rate'][symbol] = float(fr)
                
                # TODO: 提取 OI 速率（需要历史数据计算）
            
            # 订单簿特征
            elif group == 'orderbook_snapshot':
                obp = fv.values.get('orderbook.pressure')
                if obp is not None:
                    indicators['orderbook_pressure'][symbol] = float(obp)
        
        return indicators
    
    def _build_rationale(
        self,
        grid_rationale: Optional[str],
        ai_prediction: Optional[PredictionResult],
        resolution_reason: str,
        final_instruction_count: int
    ) -> str:
        """构建最终的决策理由"""
        parts = []
        
        # 基础网格策略说明
        if grid_rationale:
            parts.append(f"**网格策略**: {grid_rationale}")
        
        # AI 预测分析
        if ai_prediction and ai_prediction.rationale:
            parts.append(
                f"\n\n**AI 市场分析**: "
                f"判断为 {ai_prediction.market_regime.value}，"
                f"置信度 {ai_prediction.confidence:.0%}。\n{ai_prediction.rationale}"
            )
        
        # 冲突解决说明
        parts.append(f"\n\n**决策执行**: {resolution_reason}（最终指令数：{final_instruction_count}）")
        
        return "".join(parts)
    
    def _build_data_driven_rationale(
        self,
        grid_rationale: Optional[str],
        trend_result: TrendResult,
        resolution_reason: str,
        final_instruction_count: int
    ) -> str:
        """构建数据驱动趋势分析的决策理由"""
        parts = []
        
        # 基础网格策略说明
        if grid_rationale:
            parts.append(f"**网格策略**: {grid_rationale}")
        
        # 数据驱动趋势分析结果
        parts.append(
            f"\n\n**数据驱动趋势分析**: "
            f"综合评分={trend_result.trend_score:.1f} "
            f"(资金流向={trend_result.capital_flow_score:.1f}, "
            f"趋势方向={trend_result.direction_score:.1f}). "
            f"判断为 {trend_result.market_regime.value}，"
            f"策略模式 {trend_result.strategy_mode.value}，"
            f"偏向 {trend_result.bias.value}，"
            f"置信度 {trend_result.confidence:.0%}。"
        )
        
        # 详细理由
        if trend_result.rationale:
            parts.append(f"\n{trend_result.rationale}")
        
        # 冲突解决说明
        parts.append(f"\n\n**决策执行**: {resolution_reason}（最终指令数：{final_instruction_count}）")
        
        return "".join(parts)
    
    def _is_in_close_cooldown(self, current_ts: int) -> bool:
        """
        检查是否在平仓后的冷却期内
        
        Args:
            current_ts: 当前时间戳（毫秒）
            
        Returns:
            True 表示在冷却期内，应过滤开仓指令
        """
        if self._last_close_ts <= 0:
            return False
        
        decide_interval = self._request.trading_config.decide_interval
        cooldown_ms = self._close_cooldown_cycles * decide_interval * 1000
        elapsed_ms = current_ts - self._last_close_ts
        
        # ✅ 修复：cooldown结束后自动清理时间戳
        if elapsed_ms >= cooldown_ms:
            logger.info(
                f"✅ Close cooldown ended, clearing timestamp "
                f"(elapsed: {elapsed_ms/1000:.0f}s)"
            )
            self._last_close_ts = 0
            return False
        
        return True
    
    def _get_remaining_cooldown(self, current_ts: int) -> float:
        """
        获取剩余冷却时间（秒）
        
        Args:
            current_ts: 当前时间戳（毫秒）
            
        Returns:
            剩余冷却时间（秒），如果不在冷却期则返回0
        """
        if self._last_close_ts <= 0:
            return 0.0
        
        decide_interval = self._request.trading_config.decide_interval
        cooldown_ms = self._close_cooldown_cycles * decide_interval * 1000
        elapsed_ms = current_ts - self._last_close_ts
        remaining_ms = max(0, cooldown_ms - elapsed_ms)
        
        return remaining_ms / 1000.0

