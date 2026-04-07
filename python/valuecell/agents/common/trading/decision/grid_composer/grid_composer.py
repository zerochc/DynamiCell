from __future__ import annotations

import math
from typing import List, Optional, Tuple

from loguru import logger

from valuecell.agents.common.trading.constants import (
    FEATURE_GROUP_BY_KEY,
    FEATURE_GROUP_BY_MARKET_SNAPSHOT,
)

from ...models import (
    ComposeContext,
    ComposeResult,
    GridBias,
    InstrumentRef,
    MarketType,
    StrategyMode,
    TradeDecisionAction,
    TradeDecisionItem,
    TradePlanProposal,
    UserRequest,
)
from ..interfaces import BaseComposer
from .llm_param_advisor import GridParamAdvisor


class GridComposer(BaseComposer):
    """Rule-based grid strategy composer.

    Goal: avoid LLM usage by applying simple mean-reversion grid rules to
    produce an `TradePlanProposal`, then reuse the parent normalization and
    risk controls (`_normalize_plan`) to output executable `TradeInstruction`s.

    Key rules:
    - Define grid step with `step_pct` (e.g., 0.5%).
    - With positions: price falling ≥ 1 step vs average adds; rising ≥ 1 step
      reduces (max `max_steps` per cycle).
    - Without positions: use recent change percent (prefer 1m feature) to
      trigger open; spot opens long only, perps can open both directions.
    - Base size is `equity * base_fraction / price`; `_normalize_plan` later
      clamps by filters and buying power.
    """

    def __init__(
        self,
        request: UserRequest,
        *,
        step_pct: float = 0.005,
        max_steps: int = 3,
        base_fraction: float = 0.08,
        use_llm_params: bool = False,
        default_slippage_bps: int = 25,
        quantity_precision: float = 1e-9,
        max_loss_per_trade_pct: float = -3.0,  # 单笔最大亏损百分比（v1调优: -4.0%→-3.0%，更快止损减少单次大亏）
        max_concurrent_positions: int = 3,  # 最大同时持仓数（风控：防止持仓累积）
        min_open_interval_sec: int = 300,  # 最小开仓间隔秒数（风控：防止频繁开仓）
    ) -> None:
        super().__init__(
            request,
            default_slippage_bps=default_slippage_bps,
            quantity_precision=quantity_precision,
        )
        # 风控参数
        self._max_concurrent_positions = max_concurrent_positions
        self._min_open_interval_ms = min_open_interval_sec * 1000
        self._last_open_ts: int = 0  # 最后开仓时间戳
        self._step_pct = float(step_pct)
        self._max_steps = int(max_steps)
        self._base_fraction = float(base_fraction)
        self._use_llm_params = bool(use_llm_params)
        self._llm_params_applied = False
        # Optional grid zone and discretization
        self._grid_lower_pct: Optional[float] = None
        self._grid_upper_pct: Optional[float] = None
        self._grid_count: Optional[int] = None
        # Dynamic LLM advice refresh control
        self._last_llm_advice_ts: Optional[int] = None
        self._llm_advice_refresh_sec: int = 300
        self._llm_advice_rationale: Optional[str] = None
        # Apply stability: do not change params frequently unless market clearly shifts
        self._market_change_threshold_pct: float = (
            0.01  # 1% absolute change triggers update
        )
        # Minimum grid zone bounds (relative to avg price) to ensure clear trading window
        self._min_grid_zone_pct: float = 0.10  # at least ±10%
        # Limit per-update grid_count change to avoid oscillation
        self._max_grid_count_delta: int = 2
        
        # Track symbols that have hit Stop Loss and should not be traded anymore
        self._stopped_symbols: set[str] = set()
        
        # 新增: stopped_symbols自动恢复机制
        self._stopped_timestamps: dict[str, int] = {}  # {symbol: stop_timestamp}
        self._stopped_cooldown_cycles: dict[str, int] = {}  # {symbol: elapsed_cycles}
        self.STOP_LOSS_COOLDOWN_CYCLES = 30  # v1调优: 20→30, 止损后更长冷却，避免连续亏损
        
        # 新增：冷却期满后等待趋势确认的symbols（不直接恢复完全开仓权限）
        # symbol从_stopped_symbols移出后先进入此集合，需趋势方向确认才真正允许开新仓
        self._post_sl_symbols: set[str] = set()
        # 趋势确认阈值：开空需trend_score < -阈值，开多需trend_score > +阈值
        self._sl_trend_confirm_threshold: float = 3.0
        
        # 新增：追踪每个symbol实际加仓层数 {symbol: grid_count}
        # 用于_should_allow_grid_add方法的网格数量上限校验
        self._position_grid_counts: dict[str, int] = {}
        
        # 新增：post_sl趋势确认等待周期计数，防止盘整行情中永久防入场
        # 最大等待60个周期（约70*60s＝70分钟）后强制入场
        self._post_sl_pending_cycles: dict[str, int] = {}  # {symbol: waited_cycles}
        self.POST_SL_MAX_WAIT_CYCLES = 40  # v1调优: 60→40, 减少盲目强制恢复风险
        
        # Tiered take-profit tracking: {symbol: {partial_closed: bool, peak_pnl: float}}
        self._tp_tracking: dict[str, dict] = {}
        
        # 单笔最大亏损保护参数
        self._max_loss_per_trade_pct = float(max_loss_per_trade_pct)

    def _max_abs_change_pct(self, context: ComposeContext) -> Optional[float]:
        symbols = list(self._request.trading_config.symbols or [])
        max_abs: Optional[float] = None
        for fv in context.features or []:
            try:
                sym = str(getattr(fv.instrument, "symbol", ""))
                if sym not in symbols:
                    continue
                change = fv.values.get("change_pct")
                if change is None:
                    change = fv.values.get("price.change_pct")
                if change is None:
                    last_px = fv.values.get("price.last") or fv.values.get(
                        "price.close"
                    )
                    open_px = fv.values.get("price.open")
                    if last_px is not None and open_px is not None:
                        try:
                            change = (float(last_px) - float(open_px)) / float(open_px)
                        except Exception:
                            change = None
                if change is None:
                    continue
                val = abs(float(change))
                if (max_abs is None) or (val > max_abs):
                    max_abs = val
            except Exception:
                continue
        return max_abs

    def _has_clear_market_change(self, context: ComposeContext) -> bool:
        try:
            max_abs = self._max_abs_change_pct(context)
            if max_abs is None:
                return False
            return max_abs >= float(self._market_change_threshold_pct)
        except Exception:
            return False

    def _zone_suffix(self, context: ComposeContext) -> str:
        """Return a concise zone description suffix for rationales.
        Prefer price ranges based on positions' avg_price; fall back to pct.
        """
        if (self._grid_lower_pct is None) and (self._grid_upper_pct is None):
            return ""
        try:
            zone_entries = []
            positions = getattr(context.portfolio, "positions", None) or {}
            for sym, pos in positions.items():
                avg_px = getattr(pos, "avg_price", None)
                if avg_px is None or float(avg_px) <= 0.0:
                    continue
                lower_bound = float(avg_px) * (1.0 - float(self._grid_lower_pct or 0.0))
                upper_bound = float(avg_px) * (1.0 + float(self._grid_upper_pct or 0.0))
                zone_entries.append(f"{sym}=[{lower_bound:.4f}, {upper_bound:.4f}]")
            if zone_entries:
                return " — zone_prices(" + "; ".join(zone_entries) + ")"
        except Exception:
            pass
        return f" — zone_pct=[-{float(self._grid_lower_pct or 0.0):.4f}, +{float(self._grid_upper_pct or 0.0):.4f}]"

    def _should_allow_grid_add(
        self, 
        symbol: str, 
        pnl_pct: float, 
        trend_score: float,
        strategy_mode,
        grid_count: int,
        position_side: str = "long",  # 当前持仓方向: 'long' 或 'short'
    ) -> Tuple[bool, str]:
        """
        优化后的加仓判断逻辑
        
        规则:
        1. 顺势策略(FOLLOW_TREND_GRID)
           - 持仓方向与趋势方向必须一致（多头要求trend>0，空头要求trend<0）
           - 趋势强(|trend_score| > 30): 允许加仓至 -8%
           - 趋势中等(20-30): 允许加仓至 -6%
           - 趋势弱(<20): 允许加仓至 -5%
           
        2. 逆势策略(COUNTER_TREND_GRID)
           - trend_score <= -5 时禁止逆势多头加仓
           - trend_score >= +5 时禁止逆势空头加仓
           - 严格限制: 仅在 -3% 以内允许加仓
           
        3. 震荡策略(PAUSE/其他)
           - 中等限制: 仅在 -4% 以内允许加仓
        
        Args:
            symbol: 交易对
            pnl_pct: 当前PnL百分比
            trend_score: 趋势评分
            strategy_mode: 策略模式
            grid_count: 当前网格数量
            position_side: 持仓方向 'long' 或 'short'
            
        Returns:
            (是否允许, 原因)
        """
        from valuecell.agents.common.trading.decision.trend_analyzer import StrategyMode
        
        # 检查网格数量限制
        max_grids = 5
        if grid_count >= max_grids:
            return False, f"网格数已达上限({grid_count}/{max_grids})"
        
        # 根据策略模式确定加仓阈值
        if strategy_mode == StrategyMode.FOLLOW_TREND_GRID:
            # 顺势策略：持仓方向必须与趋势方向一致才允许加仓
            # 多头仓位要求 trend_score > 0（上行趋势），空头仓位要求 trend_score < 0（下行趋势）
            if position_side == "long" and trend_score <= 0:
                return False, (
                    f"顺势策略-方向校验: 持多头但trend_score={trend_score:.1f} <= 0，"
                    f"趋势已转向，禁止顺势多头加仓（防止趋势反转后继续做多）"
                )
            if position_side == "short" and trend_score >= 0:
                return False, (
                    f"顺势策略-方向校验: 持空头但trend_score={trend_score:.1f} >= 0，"
                    f"趋势已转向，禁止顺势空头加仓（防止趋势反转后继续做空）"
                )
            # 根据趋势强度动态调整加仓亏损容忍阈值
            abs_trend = abs(trend_score)
            if abs_trend > 30:
                # 强趋势: 允许更大回撤加仓
                threshold = -8.0
                reason = f"强趋势({trend_score:.1f})"
            elif abs_trend > 20:
                # 中等趋势
                threshold = -6.0
                reason = f"中趋势({trend_score:.1f})"
            else:
                # 弱趋势
                threshold = -5.0
                reason = f"弱趋势({trend_score:.1f})"
        
        elif strategy_mode == StrategyMode.COUNTER_TREND_GRID:
            # 逆势策略: 严格限制，避免逆势加仓亏损扩大
            # 趋势过滤：明显趋势行情下禁止逆势加仓（阈值±15，防止单边行情中持续被砸）
            TREND_SCORE_LONG_BLOCK_THRESHOLD = -15.0   # trend_score <= -15 禁止逆势多头加仓
            TREND_SCORE_SHORT_BLOCK_THRESHOLD = 15.0   # trend_score >= +15 禁止逆势空头加仓
            if trend_score <= TREND_SCORE_LONG_BLOCK_THRESHOLD:
                return False, (
                    f"逆势策略-趋势过滤: trend_score={trend_score:.1f} <= {TREND_SCORE_LONG_BLOCK_THRESHOLD:.1f}，"
                    f"市场处于强势下行（单边），禁止逆势多头加仓（防止单边下跌中仓位无限累积）"
                )
            if trend_score >= TREND_SCORE_SHORT_BLOCK_THRESHOLD:
                return False, (
                    f"逆势策略-趋势过滤: trend_score={trend_score:.1f} >= {TREND_SCORE_SHORT_BLOCK_THRESHOLD:.1f}，"
                    f"市场处于强势上行（单边），禁止逆势空头加仓（防止单边上涨中空仓无限累积）"
                )
            threshold = -3.0
            reason = "逆势策略(严格)"
        
        else:
            # 震荡/暂停策略: 中等限制
            threshold = -4.0
            reason = "震荡策略(中等)"
        
        # 判断是否允许加仓
        if pnl_pct >= threshold:
            return True, f"允许加仓({reason}, PnL={pnl_pct:.2f}% >= {threshold}%)"
        else:
            return False, f"禁止加仓({reason}, PnL={pnl_pct:.2f}% < {threshold}%)"
    
    async def compose(
        self, 
        context: ComposeContext, 
        trend_bias: Optional[GridBias] = None,
        strategy_mode: Optional[StrategyMode] = None,
        trend_score: float = 0.0
    ) -> ComposeResult:
        ts = int(context.ts)
        # 保存strategy_mode和trend_score供后续开仓决策使用
        self._current_strategy_mode = strategy_mode or StrategyMode.COUNTER_TREND_GRID
        self._current_trend_score = trend_score
        # Define symbols early for use in TP/SL and param logic
        symbols = list(dict.fromkeys(self._request.trading_config.symbols))
        
        # ========== 检查stopped_symbols自动恢复条件 ==========
        symbols_to_resume = []
        for symbol in list(self._stopped_symbols):  # 使用list()避免迭代时修改集合
            if symbol not in self._stopped_cooldown_cycles:
                # 异常情况：在stopped_symbols中但没有cooldown计数，初始化为0
                self._stopped_cooldown_cycles[symbol] = 0
                logger.warning(
                    f"⚠️ {symbol} in stopped_symbols but missing cooldown counter, resetting to 0"
                )
                continue
            
            # 增加冷却周期计数
            self._stopped_cooldown_cycles[symbol] += 1
            elapsed_cycles = self._stopped_cooldown_cycles[symbol]
            
            logger.debug(
                f"⏳ {symbol} stop-loss cooldown: {elapsed_cycles}/{self.STOP_LOSS_COOLDOWN_CYCLES} cycles"
            )
            
            # 检查是否满足恢复条件（冷却期满）
            if elapsed_cycles >= self.STOP_LOSS_COOLDOWN_CYCLES:
                # 额外检查: 持仓已清零才能恢复
                pos = context.portfolio.positions.get(symbol)
                qty = float(getattr(pos, "quantity", 0.0) or 0.0)
                
                if abs(qty) <= self._quantity_precision:
                    symbols_to_resume.append(symbol)
                else:
                    # 仓位未清零：重置计数器到 STOP_LOSS_COOLDOWN_CYCLES - 1，
                    # 使下一个周期再次触发此检查，而不是无限累加超过分母
                    self._stopped_cooldown_cycles[symbol] = self.STOP_LOSS_COOLDOWN_CYCLES - 1
                    logger.warning(
                        f"⚠️ {symbol} cooldown expired ({elapsed_cycles} cycles) "
                        f"but position not cleared (qty={qty:.4f}). Keeping in stopped list. "
                        f"Resetting counter to {self.STOP_LOSS_COOLDOWN_CYCLES - 1} to re-check next cycle."
                    )
        
        # 批量恢复：从stopped移入post_sl（等待趋势确认）而非直接完全恢复
        for symbol in symbols_to_resume:
            self._stopped_symbols.discard(symbol)
            self._stopped_timestamps.pop(symbol, None)
            self._stopped_cooldown_cycles.pop(symbol, None)
            # 加入"等待趋势确认"集合，不立即允许开仓
            self._post_sl_symbols.add(symbol)
            logger.warning(
                f"♻️ {symbol} 冷却期满({self.STOP_LOSS_COOLDOWN_CYCLES}周期)，"
                f"进入趋势确认等待期(需 trend_score > +{self._sl_trend_confirm_threshold} 开多 "
                f"或 < -{self._sl_trend_confirm_threshold} 开空才允许入场)"
            )
        # ========== 恢复检查结束 ==========


        # 0) Quick pre-check: Skip LLM if no buying power and no positions to close
        # This saves expensive LLM calls when we can't trade anyway
        has_positions = any(
            context.portfolio.positions.get(sym) and 
            context.portfolio.positions[sym].quantity != 0
            for sym in symbols
        )
        buying_power = float(context.portfolio.buying_power or 0.0)
        min_required_bp = 1.0  # Minimum $1 to consider trading
        
        if not has_positions and buying_power < min_required_bp:
            logger.warning(
                f"⚠️ Skipping compose: No positions and insufficient buying power "
                f"(${buying_power:.2f} < ${min_required_bp:.2f}). "
                f"Skipping LLM call to save costs."
            )
            return ComposeResult(
                instructions=[],
                rationale=f"No action: Insufficient buying power (${buying_power:.2f}) and no positions to manage."
            )

        # 1) Refresh interval is internal (no user-configurable grid_* fields)

        # 2) User grid overrides removed — parameters decided by the model only


        # 3) Refresh LLM advice periodically (temporarily disabled per user request)
        # 禁用LLM动态参数调整，使用固定网格参数
        try:
            source_is_llm = False  # 改为False禁用LLM参数调整
            should_refresh = (
                (self._last_llm_advice_ts is None)
                or (
                    (ts - int(self._last_llm_advice_ts))
                    >= int(self._llm_advice_refresh_sec * 1000)  # Convert seconds to milliseconds
                )
                or (not self._llm_params_applied)
            )
            if source_is_llm and should_refresh:
                prev_params = {
                    "grid_step_pct": self._step_pct,
                    "grid_max_steps": self._max_steps,
                    "grid_base_fraction": self._base_fraction,
                    "grid_lower_pct": self._grid_lower_pct,
                    "grid_upper_pct": self._grid_upper_pct,
                    "grid_count": self._grid_count,
                }
                advisor = GridParamAdvisor(self._request, prev_params=prev_params)
                advice = await advisor.advise(context)
                if advice:
                    # Decide whether to apply new params based on market change
                    apply_new = (
                        not self._llm_params_applied
                    ) or self._has_clear_market_change(context)
                    if apply_new:
                        # Apply advised params with sanity clamps — model decides dynamically
                        self._step_pct = max(0.003, float(advice.grid_step_pct))  # Minimum 0.3%
                        self._max_steps = max(1, int(advice.grid_max_steps))
                        self._base_fraction = max(
                            1e-6, float(advice.grid_base_fraction)
                        )
                        # Optional zone and grid discretization with minimum ±10% bounds
                        if getattr(advice, "grid_lower_pct", None) is not None:
                            proposed_lower = max(0.0, float(advice.grid_lower_pct))
                        else:
                            proposed_lower = self._min_grid_zone_pct
                        if getattr(advice, "grid_upper_pct", None) is not None:
                            proposed_upper = max(0.0, float(advice.grid_upper_pct))
                        else:
                            proposed_upper = self._min_grid_zone_pct
                        # Enforce minimum zone widths
                        self._grid_lower_pct = max(
                            self._min_grid_zone_pct, proposed_lower
                        )
                        self._grid_upper_pct = max(
                            self._min_grid_zone_pct, proposed_upper
                        )
                        if getattr(advice, "grid_count", None) is not None:
                            proposed_count = max(1, int(advice.grid_count))
                            if self._grid_count is not None:
                                # Clamp change to avoid abrupt jumps (±self._max_grid_count_delta)
                                lower_bound = max(
                                    1,
                                    int(self._grid_count)
                                    - int(self._max_grid_count_delta),
                                )
                                upper_bound = int(self._grid_count) + int(
                                    self._max_grid_count_delta
                                )
                                self._grid_count = max(
                                    lower_bound, min(upper_bound, proposed_count)
                                )
                            else:
                                self._grid_count = proposed_count
                            total_span = (self._grid_lower_pct or 0.0) + (
                                self._grid_upper_pct or 0.0
                            )
                            if total_span > 0.0:
                                self._step_pct = max(
                                    1e-6, total_span / float(self._grid_count)
                                )
                                self._max_steps = max(1, int(self._grid_count))
                        self._llm_params_applied = True
                        logger.info(
                            "Applied dynamic LLM grid params: step_pct={}, max_steps={}, base_fraction={}, lower={}, upper={}, count={}",
                            self._step_pct,
                            self._max_steps,
                            self._base_fraction,
                            self._grid_lower_pct,
                            self._grid_upper_pct,
                            self._grid_count,
                        )
                    else:
                        logger.info(
                            "Suppressed grid param update due to stable market (threshold={}): keeping step_pct={}, max_steps={}, base_fraction={}",
                            self._market_change_threshold_pct,
                            self._step_pct,
                            self._max_steps,
                            self._base_fraction,
                        )
                    # Capture advisor rationale when available
                    try:
                        self._llm_advice_rationale = getattr(
                            advice, "advisor_rationale", None
                        )
                    except Exception:
                        self._llm_advice_rationale = None
                    self._last_llm_advice_ts = ts
        except Exception:
            # Non-fatal; continue with configured defaults
            pass

        # 3) Check Take Profit and Stop Loss - read from config (supports runtime changes)
        tp_pct_threshold = float(
            getattr(self._request.trading_config, 'take_profit_pct', 22.0)
        )
        sl_pct_threshold = float(
            getattr(self._request.trading_config, 'stop_loss_pct', -20.0)
        )
        logger.info(
            f"⚙️ TP/SL Config: Take Profit={tp_pct_threshold:.1f}%, Stop Loss={sl_pct_threshold:.1f}%"
        )
        items: List[TradeDecisionItem] = []
        noop_reasons: List[str] = []
        should_stop_strategy = False
        
        # 🔍 DEBUG: Log current positions at compose start
        position_symbols = list(context.portfolio.positions.keys())
        logger.info(f"📦 Compose start - Portfolio has {len(position_symbols)} positions: {position_symbols}")
        for sym in position_symbols:
            pos = context.portfolio.positions.get(sym)
            if pos and pos.quantity != 0:
                logger.info(f"  📊 Position {sym}: qty={pos.quantity:.4f}, avg_px={pos.avg_price:.4f}")

        # Helper to snapshot buy/sell ranges near current price
        def ranges_near(curr_px: float):
            pass  # Placeholder, not used in TP/SL check
        
        # Prepare buying power/constraints/price map, then generate plan and reuse parent normalization
        equity, allowed_lev, constraints, _projected_gross, price_map = (
            self._init_buying_power_context(context)
        )

        # Helper to resolve prev/curr prices for grid logic
        def resolve_prev_curr_prices(symbol: str) -> Optional[Tuple[float, float]]:
            # Prefer 1m change_pct from market snapshot
            for fv in context.features or []:
                if getattr(fv.instrument, "symbol", "") != symbol:
                    continue
                meta = fv.meta or {}
                group_key = meta.get(FEATURE_GROUP_BY_KEY)
                if group_key == FEATURE_GROUP_BY_MARKET_SNAPSHOT:
                    curr_px = fv.values.get("price.last")
                    prev_px = fv.values.get("price.open")  # Use open as previous
                    if curr_px is not None and prev_px is not None:
                        return float(prev_px), float(curr_px)
            # Fallback to current price and a synthetic previous price based on step_pct
            curr_px = float(price_map.get(symbol) or 0.0)
            if curr_px > 0:
                # If no historical data, assume previous price was within one step
                return curr_px * (1.0 - self._step_pct / 2), curr_px
            return None

        # Helper for debug info when price is missing
        def snapshot_price_debug(symbol: str) -> str:
            for fv in context.features or []:
                if getattr(fv.instrument, "symbol", "") != symbol:
                    continue
                meta = fv.meta or {}
                group_key = meta.get(FEATURE_GROUP_BY_KEY)
                if group_key == FEATURE_GROUP_BY_MARKET_SNAPSHOT:
                    return f"snapshot_price.last={fv.values.get('price.last')}, snapshot_price.open={fv.values.get('price.open')}"
            return "no market snapshot"

        # Determine market type once
        is_spot = self._request.exchange_config.market_type == MarketType.SPOT

        # 🔍 DEBUG: Log TP/SL check loop start
        logger.info(f"🎯 Starting TP/SL checks for {len(symbols)} symbols: {symbols}")
        
        for symbol in symbols:
            # If symbol is already stopped (hit SL previously), don't process it unless we still have position to close
            if symbol in self._stopped_symbols:
               # We might want to check here if position remains and retry close, otherwise skip
               elapsed = self._stopped_cooldown_cycles.get(symbol, 0)
               remaining = max(0, self.STOP_LOSS_COOLDOWN_CYCLES - elapsed)
               logger.debug(
                   f"⏭️ Skipping {symbol}: stopped due to SL "
                   f"(cooldown: {elapsed}/{self.STOP_LOSS_COOLDOWN_CYCLES}, "
                   f"resume in {remaining} cycles)"
               )
               pass

            pos = context.portfolio.positions.get(symbol)
            if not pos:
                logger.debug(f"⏭️ Skipping {symbol}: no position found in portfolio")
                continue

            quantity = float(pos.quantity or 0.0)
            if quantity == 0.0:
                logger.debug(f"⏭️ Skipping {symbol}: position quantity is 0")
                continue
            
            logger.info(f"✅ Checking TP/SL for {symbol} with position qty={quantity:.4f}")

            # Calculate unrealized PnL % using reliable mark price
            mark_px = float(price_map.get(symbol) or pos.mark_price or 0.0)
            avg_px = float(pos.avg_price or 0.0)
            entry_ts = getattr(pos, "entry_ts", 0)

            if mark_px > 0 and avg_px > 0:
                # Calculate price movement percentage (without leverage)
                price_move_pct = 0.0
                if quantity > 0:
                    price_move_pct = (mark_px - avg_px) / avg_px * 100.0
                else:
                    price_move_pct = (avg_px - mark_px) / avg_px * 100.0
                
                # Get actual leverage from position (populated by exchange sync)
                actual_leverage = float(getattr(pos, 'leverage', 1.0) or 1.0)
                
                # DEBUG: Log if leverage seems wrong
                if actual_leverage == 1.0 and abs(price_move_pct) > 1.0:
                    logger.warning(
                        f"⚠️ {symbol}: leverage=1.0 but price moved {price_move_pct:.2f}%. "
                        f"Leverage might not be synced correctly from exchange!"
                    )
                
                # Real PnL considering leverage effect
                # For leveraged positions: actual_pnl% = price_movement% × leverage
                pnl_pct = price_move_pct * actual_leverage
                
                logger.info(
                    f"TP/SL Check: {symbol} qty={quantity:.4f} mark_px={mark_px:.4f} avg_px={avg_px:.4f} "
                    f"price_move={price_move_pct:.2f}% lev={actual_leverage:.1f}x pnl={pnl_pct:.2f}% "
                    f"(TP={tp_pct_threshold}% SL={sl_pct_threshold}%)"
                )
                
                # ================================================
                # 多层分段止盈逻辑 (Multi-tiered Take Profit)
                # ================================================
                tiered_tp_enabled = getattr(self._request.trading_config, 'tiered_tp_enabled', True)
                tier1_threshold = float(getattr(self._request.trading_config, 'tier1_tp_threshold_pct', 4.0))  # 盈亏比优化：7.0 → 4.0
                tier2_threshold = float(getattr(self._request.trading_config, 'tier2_tp_threshold_pct', 6.0))  # 盈亏比优化：10.0 → 6.0
                tier3_threshold = float(getattr(self._request.trading_config, 'tier3_tp_threshold_pct', 9.0))  # 盈亏比优化：14.0 → 9.0
                tier4_threshold = float(getattr(self._request.trading_config, 'tier4_tp_threshold_pct', 12.0))  # 新增：应对高利润场景
                tiered_tp_ratio = float(getattr(self._request.trading_config, 'tiered_tp_close_ratio', 0.25))
                base_trailing_drawdown = float(getattr(self._request.trading_config, 'trailing_stop_drawdown_pct', 1.8))  # 1.5 → 1.8
                min_profit_for_trailing = float(getattr(self._request.trading_config, 'min_profit_for_trailing_pct', 2.5))  # 盈亏比优化：4.0 → 2.5
                
                # 初始化多层止盈跟踪状态
                # tier_closed: 0=未触发, 1=tier1已触发, 2=tier2已触发, 3=tier3已触发, 4=tier4已触发
                if symbol not in self._tp_tracking:
                    self._tp_tracking[symbol] = {
                        'tier_closed': 0,
                        'peak_pnl': pnl_pct,
                        'original_qty': abs(quantity)
                    }
                
                track = self._tp_tracking[symbol]
                # 更新峰值 PnL
                if pnl_pct > track['peak_pnl']:
                    track['peak_pnl'] = pnl_pct
                
                # 计算当前层级的平仓数量
                # 修复：使用当前实际仓位而非original_qty，确保止盈平仓量与实际仓位匹配
                current_qty = abs(quantity)
                close_qty_per_tier = current_qty * tiered_tp_ratio
                
                if tiered_tp_enabled:
                    # Tier 1: 第一层止盈 (默认 +5%)
                    if track['tier_closed'] < 1 and pnl_pct >= tier1_threshold:
                        action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                        close_qty = min(close_qty_per_tier, abs(quantity))
                        logger.warning(
                            f"[TIER 1 TP] {symbol}: pnl={pnl_pct:.2f}% >= {tier1_threshold}%. "
                            f"Closing {tiered_tp_ratio*100:.0f}% ({close_qty:.4f})"
                        )
                        items.append(TradeDecisionItem(
                            instrument=InstrumentRef(symbol=symbol, exchange_id=self._request.exchange_config.exchange_id),
                            action=action, target_qty=close_qty, leverage=actual_leverage, confidence=1.0,
                            rationale=f"Tier 1 TP: pnl={pnl_pct:.2f}% >= {tier1_threshold}%. 平仓{tiered_tp_ratio*100:.0f}%锁定利润."
                        ))
                        track['tier_closed'] = 1
                        track['peak_pnl'] = pnl_pct
                        continue
                    
                    # Tier 2: 第二层止盈 (默认 +8%)
                    if track['tier_closed'] < 2 and track['tier_closed'] >= 1 and pnl_pct >= tier2_threshold:
                        action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                        close_qty = min(close_qty_per_tier, abs(quantity))
                        logger.warning(
                            f"[TIER 2 TP] {symbol}: pnl={pnl_pct:.2f}% >= {tier2_threshold}%. "
                            f"Closing {tiered_tp_ratio*100:.0f}% ({close_qty:.4f})"
                        )
                        items.append(TradeDecisionItem(
                            instrument=InstrumentRef(symbol=symbol, exchange_id=self._request.exchange_config.exchange_id),
                            action=action, target_qty=close_qty, leverage=actual_leverage, confidence=1.0,
                            rationale=f"Tier 2 TP: pnl={pnl_pct:.2f}% >= {tier2_threshold}%. 平仓{tiered_tp_ratio*100:.0f}%锁定利润."
                        ))
                        track['tier_closed'] = 2
                        track['peak_pnl'] = pnl_pct
                        continue
                    
                    # Tier 3: 第三层止盈 (默认 +12%)
                    if track['tier_closed'] < 3 and track['tier_closed'] >= 2 and pnl_pct >= tier3_threshold:
                        action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                        close_qty = min(close_qty_per_tier, abs(quantity))
                        logger.warning(
                            f"[TIER 3 TP] {symbol}: pnl={pnl_pct:.2f}% >= {tier3_threshold}%. "
                            f"Closing {tiered_tp_ratio*100:.0f}% ({close_qty:.4f})"
                        )
                        items.append(TradeDecisionItem(
                            instrument=InstrumentRef(symbol=symbol, exchange_id=self._request.exchange_config.exchange_id),
                            action=action, target_qty=close_qty, leverage=actual_leverage, confidence=1.0,
                            rationale=f"Tier 3 TP: pnl={pnl_pct:.2f}% >= {tier3_threshold}%. 平仓{tiered_tp_ratio*100:.0f}%锁定利润."
                        ))
                        track['tier_closed'] = 3
                        track['peak_pnl'] = pnl_pct
                        continue
                    
                    # Tier 4 TP: 第四层止盈 (新增：应对高利润场景)
                    if track['tier_closed'] == 3 and pnl_pct >= tier4_threshold:
                        close_qty = min(close_qty_per_tier, abs(quantity))
                        action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                        logger.warning(
                            f"[TIER 4 TP] {symbol}: pnl={pnl_pct:.2f}% >= {tier4_threshold}%. "
                            f"Closing {tiered_tp_ratio*100:.0f}% ({close_qty:.4f})"
                        )
                        items.append(TradeDecisionItem(
                            instrument=InstrumentRef(symbol=symbol, exchange_id=self._request.exchange_config.exchange_id),
                            action=action, target_qty=close_qty, leverage=actual_leverage, confidence=1.0,
                            rationale=f"Tier 4 TP: pnl={pnl_pct:.2f}% >= {tier4_threshold}%. 平仓{tiered_tp_ratio*100:.0f}%锁定利润."
                        ))
                        track['tier_closed'] = 4
                        track['peak_pnl'] = pnl_pct
                        continue
                    
                    # ✅ 兜底机制：Tier 4后全量平仓剩余仓位
                    # 防止仓位累积，确保所有仓位最终都会平仓
                    if track['tier_closed'] >= 4 and abs(quantity) > self._quantity_precision:
                        action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                        logger.warning(
                            f"[FULL CLOSE] {symbol}: All tiers completed (tier_closed={track['tier_closed']}), "
                            f"closing remaining position {abs(quantity):.4f}"
                        )
                        items.append(TradeDecisionItem(
                            instrument=InstrumentRef(symbol=symbol, exchange_id=self._request.exchange_config.exchange_id),
                            action=action, target_qty=abs(quantity), leverage=actual_leverage, confidence=1.0,
                            rationale=f"Full close: All 4 tiers completed, ensuring no position accumulation."
                        ))
                        # 重置跟踪状态和加仓计数器（全量平仓）
                        self._tp_tracking[symbol] = {'tier_closed': 0, 'peak_pnl': 0.0, 'original_qty': 0.0}
                        self._position_grid_counts.pop(symbol, None)
                        continue
                    
                    # Trailing Stop: 移动止损保护剩余仓位
                    # 优化：只要达到最小盈利目标即启动回撤保护追踪止损，无需等待层级全平
                    # 动态回撤阈值：根据PnL调整容忍度
                    if track['peak_pnl'] >= min_profit_for_trailing:
                        # 动态计算回撤阈值
                        if pnl_pct >= 20.0:
                            trailing_drawdown = 3.0  # 高利润区，允许更大回撤
                        elif pnl_pct >= 15.0:
                            trailing_drawdown = 2.5
                        elif pnl_pct >= 10.0:
                            trailing_drawdown = 2.0
                        elif pnl_pct >= 7.0:
                            trailing_drawdown = 1.5
                        else:
                            trailing_drawdown = base_trailing_drawdown  # 使用配置值
                        
                        drawdown = track['peak_pnl'] - pnl_pct
                        if drawdown >= trailing_drawdown:
                            action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                            logger.warning(
                                f"[TRAILING STOP] {symbol}: peak={track['peak_pnl']:.2f}% "
                                f"current={pnl_pct:.2f}% drawdown={drawdown:.2f}% >= {trailing_drawdown}%"
                            )
                            items.append(TradeDecisionItem(
                                instrument=InstrumentRef(symbol=symbol, exchange_id=self._request.exchange_config.exchange_id),
                                action=action, target_qty=abs(quantity), leverage=actual_leverage, confidence=1.0,
                                rationale=f"Trailing stop: 从峰值{track['peak_pnl']:.2f}%回撤{drawdown:.2f}%>=阈值{trailing_drawdown}%. 平仓保护利润."
                            ))
                            # 重置跟踪状态和加仓计数器
                            self._tp_tracking[symbol] = {'tier_closed': 0, 'peak_pnl': 0.0, 'original_qty': 0.0}
                            self._position_grid_counts.pop(symbol, None)
                            continue
                
                # Fallback: 全量止盈 (所有层级都触发后的最终保护)
                if pnl_pct >= tp_pct_threshold:
                    action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                    logger.warning(f"[FULL TP] {symbol}: pnl={pnl_pct:.2f}% >= {tp_pct_threshold}%. Closing full position.")
                    items.append(TradeDecisionItem(
                        instrument=InstrumentRef(symbol=symbol, exchange_id=self._request.exchange_config.exchange_id),
                        action=action, target_qty=abs(quantity), leverage=actual_leverage, confidence=1.0,
                        rationale=f"Full TP: pnl={pnl_pct:.2f}% >= {tp_pct_threshold}%. 全部平仓."
                    ))
                    if symbol in self._tp_tracking:
                        self._tp_tracking[symbol] = {'tier_closed': 0, 'peak_pnl': 0.0, 'original_qty': 0.0}
                    # 全量止盈平仓后重置加仓计数器
                    self._position_grid_counts.pop(symbol, None)
                    continue

                # ================================================
                # 单笔最大亏损保护 (优先级最高)
                # ================================================
                base_max_loss = float(
                    getattr(self._request.trading_config, 'max_loss_per_trade_pct', self._max_loss_per_trade_pct)
                )
                # 动态阈值：高波动行情（|trend_score| > 15）时收紧止损，减少跳损风险
                # 正常行情用配置值（默认-4.0%）；强趋势行情用-3.5%（更早出场）
                abs_trend = abs(self._current_trend_score)
                if abs_trend > 15:
                    MAX_LOSS_PER_TRADE = -3.5
                    loss_reason = f"动态止损-高波动(trend={self._current_trend_score:.1f})"
                else:
                    MAX_LOSS_PER_TRADE = base_max_loss
                    loss_reason = f"标准止损(trend={self._current_trend_score:.1f})"
                
                # 检查单笔最大亏损（优先于分层止损）
                if pnl_pct <= MAX_LOSS_PER_TRADE:
                    action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                    logger.error(
                        f"⚠️ MAX LOSS PER TRADE triggered for {symbol}: "
                        f"pnl={pnl_pct:.2f}% <= {MAX_LOSS_PER_TRADE}% [{loss_reason}]. "
                        f"Closing position and entering {self.STOP_LOSS_COOLDOWN_CYCLES}-cycle cooldown to prevent immediate re-entry."
                    )
                    items.append(
                        TradeDecisionItem(
                            instrument=InstrumentRef(
                                symbol=symbol,
                                exchange_id=self._request.exchange_config.exchange_id,
                            ),
                            action=action,
                            target_qty=abs(quantity),
                            leverage=actual_leverage,
                            confidence=1.0,
                            rationale=f"Max Loss Protection [{loss_reason}]: pnl={pnl_pct:.2f}% <= {MAX_LOSS_PER_TRADE}%. 单笔最大亏损保护平仓，进入{self.STOP_LOSS_COOLDOWN_CYCLES}周期冷却。"
                        )
                    )
                    # 止损后加入冷却，防止立即反向开仓
                    self._stopped_symbols.add(symbol)
                    self._stopped_timestamps[symbol] = ts
                    self._stopped_cooldown_cycles[symbol] = 0
                    # 重置加仓计数器（仓位已清零）
                    self._position_grid_counts.pop(symbol, None)
                    # 确保不残留在post_sl集合中（若之前已在趋势确认等待期）
                    self._post_sl_symbols.discard(symbol)
                    self._post_sl_pending_cycles.pop(symbol, None)
                    continue  # 跳过后续止损检查
                
                # ================================================
                # 分批止损逻辑 (Tiered Stop Loss)  
                # ================================================
                # 新增:分层止损,避免一次性全部止损造成巨额亏损
                PARTIAL_STOP_LOSS_THRESHOLD = -15.0  # % 第一层:部分止损
                PARTIAL_STOP_LOSS_RATIO = 0.5  # 平仓50%
                EMERGENCY_STOP_LOSS = -18.0  # % 第二层:紧急全平
                # 原-20%全量止损保留作为最终兜底
                
                # 第一层:-15%部分止损(平50%)
                if pnl_pct <= PARTIAL_STOP_LOSS_THRESHOLD and pnl_pct > EMERGENCY_STOP_LOSS:
                    action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                    close_qty = abs(quantity) * PARTIAL_STOP_LOSS_RATIO
                    logger.error(
                        f"⚠️ PARTIAL STOP LOSS triggered for {symbol}: pnl={pnl_pct:.2f}% <= {PARTIAL_STOP_LOSS_THRESHOLD}%. "
                        f"Closing {PARTIAL_STOP_LOSS_RATIO*100:.0f}% ({close_qty:.4f}) of position."
                    )
                    items.append(
                        TradeDecisionItem(
                            instrument=InstrumentRef(
                                symbol=symbol,
                                exchange_id=self._request.exchange_config.exchange_id,
                            ),
                            action=action,
                            target_qty=close_qty,
                            leverage=actual_leverage,
                            confidence=1.0,
                            rationale=f"Partial Stop Loss: pnl={pnl_pct:.2f}% <= {PARTIAL_STOP_LOSS_THRESHOLD}%. 部分平仓{PARTIAL_STOP_LOSS_RATIO*100:.0f}%减少风险。"
                        )
                    )
                    continue  # 跳过后续止损检查

                # 第二层:-18%紧急全平
                elif pnl_pct <= EMERGENCY_STOP_LOSS and pnl_pct > sl_pct_threshold:
                    action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                    logger.error(
                        f"🔶 EMERGENCY STOP LOSS triggered for {symbol}: pnl={pnl_pct:.2f}% <= {EMERGENCY_STOP_LOSS}%. "
                        f"Closing ALL positions qty={abs(quantity):.4f} and STOPPING {symbol} strategy."
                    )
                    items.append(
                        TradeDecisionItem(
                            instrument=InstrumentRef(
                                symbol=symbol,
                                exchange_id=self._request.exchange_config.exchange_id,
                            ),
                            action=action,
                            target_qty=abs(quantity),  # 全部平仓
                            leverage=actual_leverage,
                            confidence=1.0,
                            rationale=f"Emergency Stop Loss: pnl={pnl_pct:.2f}% <= {EMERGENCY_STOP_LOSS}%. 紧急全部平仓并停止{symbol}策略。"
                        )
                    )
                    self._stopped_symbols.add(symbol)  # 禁止后续交易
                    self._stopped_timestamps[symbol] = ts  # 记录止损时间
                    self._stopped_cooldown_cycles[symbol] = 0  # 初始化冷却周期计数
                    # 重置加仓计数器（仓位已清零）
                    self._position_grid_counts.pop(symbol, None)
                    self._post_sl_symbols.discard(symbol)
                    should_stop_strategy = True
                    continue

                # 第三层:-20%全量止损(原有逻辑,作为兜底) 
                # Check Stop Loss
                if pnl_pct <= sl_pct_threshold:
                    action = TradeDecisionAction.CLOSE_LONG if quantity > 0 else TradeDecisionAction.CLOSE_SHORT
                    logger.error(
                        f"🛑 STOP LOSS triggered for {symbol}: pnl={pnl_pct:.2f}% <= {sl_pct_threshold}%. Closing position qty={abs(quantity):.4f} and STOPPING {symbol} strategy."
                    )
                    items.append(
                        TradeDecisionItem(
                            instrument=InstrumentRef(
                                symbol=symbol,
                                exchange_id=self._request.exchange_config.exchange_id,
                            ),
                            action=action,
                            target_qty=abs(quantity), # Close full position
                            leverage=actual_leverage,
                            confidence=1.0,
                            rationale=f"Stop Loss triggered: pnl={pnl_pct:.2f}% <= {sl_pct_threshold}%. Closing position and STOPPING strategy for {symbol}. (Restart strategy to resume)."
                        )
                    )
                    self._stopped_symbols.add(symbol) # Blacklist this symbol
                    self._stopped_timestamps[symbol] = ts  # 记录止损时间
                    self._stopped_cooldown_cycles[symbol] = 0  # 初始化冷却周期计数
                    # 重置加仓计数器（仓位已清零）
                    self._position_grid_counts.pop(symbol, None)
                    self._post_sl_symbols.discard(symbol)
                    should_stop_strategy = True  # Signal coordinator to stop the strategy
                    continue # Skip grid logic for this symbol

        for symbol in symbols:
            # Skip if we already generated a critical TP/SL action for this symbol
            if any(item.instrument.symbol == symbol for item in items):
                continue
            
            # Skip if symbol is stopped (hit SL)
            if symbol in self._stopped_symbols:
                elapsed = self._stopped_cooldown_cycles.get(symbol, 0)
                remaining = max(0, self.STOP_LOSS_COOLDOWN_CYCLES - elapsed)
                noop_reasons.append(
                    f"{symbol}: STOPPED due to SL (cooldown {elapsed}/{self.STOP_LOSS_COOLDOWN_CYCLES}, "
                    f"auto-resume in {remaining} cycles)"
                )
                continue

            price = float(price_map.get(symbol) or 0.0)
            if price <= 0:
                logger.debug("Skip {} due to missing/invalid price", symbol)
                debug_info = snapshot_price_debug(symbol)
                noop_reasons.append(
                    f"{symbol}: missing or invalid price ({debug_info})"
                )
                continue

            pos = context.portfolio.positions.get(symbol)
            qty = float(getattr(pos, "quantity", 0.0) or 0.0)
            avg_px = float(getattr(pos, "avg_price", 0.0) or 0.0)

            # Base order size per grid: equity fraction converted to quantity; parent applies risk controls
            base_qty = max(0.0, (equity * self._base_fraction) / price)
            
            # Adaptive adjustment: ensure base_qty meets minimum notional requirement
            # Extract min_notional from constraints (could be dict or scalar)
            min_notional_value = None
            if constraints and getattr(constraints, "min_notional", None) is not None:
                min_notional = constraints.min_notional
                if isinstance(min_notional, dict):
                    min_notional_value = min_notional.get(symbol)
                else:
                    min_notional_value = min_notional
            
            # If min_notional check fails, increase base_qty to meet requirement
            if min_notional_value is not None and min_notional_value > 0:
                notional = base_qty * price
                if notional < min_notional_value:
                    # Calculate minimum qty needed
                    min_qty = min_notional_value / price
                    logger.info(
                        f"📊 {symbol}: Adjusting base_qty from {base_qty:.6f} to {min_qty:.6f} "
                        f"(notional {notional:.2f} < min {min_notional_value:.2f})"
                    )
                    base_qty = min_qty
            
            if base_qty <= 0:
                noop_reasons.append(
                    f"{symbol}: base_qty=0 (equity={equity:.4f}, base_fraction={self._base_fraction:.4f}, price={price:.4f})"
                )
                continue

            # Compute steps from average price when holding; without average, trigger one step
            def steps_from_avg(px: float, avg: float) -> int:
                if avg <= 0:
                    return 1
                move_pct = abs(px / avg - 1.0)
                k = int(math.floor(move_pct / max(self._step_pct, 1e-9)))
                return max(0, min(k, self._max_steps))

            # No position: open when current price crosses a grid step from previous price
            if abs(qty) <= self._quantity_precision:
                pair = resolve_prev_curr_prices(symbol)
                if pair is None:
                    noop_reasons.append(
                        f"{symbol}: prev/curr price unavailable; prefer NOOP"
                    )
                    continue
                prev_px, curr_px = pair
                # Compute grid indices around a reference (use curr_px as temporary anchor)
                # For initial opens, direction follows price movement across a step
                moved_down = curr_px <= prev_px * (1.0 - self._step_pct)
                moved_up = curr_px >= prev_px * (1.0 + self._step_pct)
                
                # ==========================================================
                # 开仓逻辑根据 strategy_mode 和 trend_bias 决定
                # ==========================================================
                # 
                # 顺势网格 (FOLLOW_TREND_GRID):
                #   - LONG bias + 价格回调 → 做多 (Buy the Dip)
                #   - SHORT bias + 价格反弹 → 做空 (Sell the Rally)
                #   - 其他情况不开仓
                #
                # 逆势网格 (COUNTER_TREND_GRID):
                #   - 价格下跌 → 做多 (Low Buy)
                #   - 价格上涨 → 做空（非Spot）或不操作（Spot）
                #
                # PAUSE 模式: 不开新仓
                # ==========================================================
                
                current_mode = getattr(self, '_current_strategy_mode', StrategyMode.COUNTER_TREND_GRID)
                
                # PAUSE 模式不开新仓
                if current_mode == StrategyMode.PAUSE:
                    noop_reasons.append(
                        f"{symbol}: PAUSE mode active, skipping new position"
                    )
                    continue
                
                # ✅ 止损后趋势确认检查（冷却期满后进入此检查）
                # 只有趋势方向与目标仓位方向一致才允许开新仓，防止"止损-恢复-再止损"恶性循环
                if symbol in self._post_sl_symbols:
                    # 递增等待周期计数
                    waited = self._post_sl_pending_cycles.get(symbol, 0) + 1
                    self._post_sl_pending_cycles[symbol] = waited
                    
                    # 超时强制恢复：盘整行情中避免永久阻止入场
                    if waited >= self.POST_SL_MAX_WAIT_CYCLES:
                        self._post_sl_symbols.discard(symbol)
                        self._post_sl_pending_cycles.pop(symbol, None)
                        logger.warning(
                            f"⏰ {symbol} 趋势确认等待超时({waited}周期 >= {self.POST_SL_MAX_WAIT_CYCLES})，"
                            f"强制恢复正常开仓权限 trend_score={trend_score:.1f}"
                        )
                        # 超时后不阻止，继续正常开仓逻辑
                    else:
                        # 根据策略模式和价格变动判断期望的开仓方向
                        # FOLLOW_TREND_GRID: 趋势方向决定开仓方向（上涨→多，下跌→空）
                        # COUNTER_TREND_GRID: 逆势操作（下跌→多，上涨→空，非Spot）
                        target_is_long = False
                        target_is_short = False
                        
                        if current_mode == StrategyMode.FOLLOW_TREND_GRID:
                            # 顺势模式：跟随趋势方向
                            if trend_bias == GridBias.LONG:
                                target_is_long = True
                            elif trend_bias == GridBias.SHORT and not is_spot:
                                target_is_short = True
                        else:
                            # 逆势/震荡模式：高抛低吸
                            if moved_down:
                                target_is_long = True  # 下跌时低吸做多
                            elif moved_up and not is_spot:
                                target_is_short = True  # 上涨时高抛做空
                        
                        confirmed = False
                        block_reason = ""
                        
                        if target_is_long:
                            # 开多头需要 trend_score > +threshold（上升趋势确认）
                            if trend_score > self._sl_trend_confirm_threshold:
                                confirmed = True
                                self._post_sl_symbols.discard(symbol)
                                self._post_sl_pending_cycles.pop(symbol, None)
                                logger.warning(
                                    f"✅ {symbol} 趋势确认通过(开多)：trend_score={trend_score:.1f} "
                                    f"> +{self._sl_trend_confirm_threshold:.1f}，允许重新入场做多"
                                )
                            else:
                                block_reason = (
                                    f"止损后等待趋势确认(开多被阻止): trend_score={trend_score:.1f} "
                                    f"需要 > +{self._sl_trend_confirm_threshold:.1f} ({waited}/{self.POST_SL_MAX_WAIT_CYCLES}周期)"
                                )
                        elif target_is_short:
                            # 开空头需要 trend_score < -threshold（下降趋势确认）
                            if trend_score < -self._sl_trend_confirm_threshold:
                                confirmed = True
                                self._post_sl_symbols.discard(symbol)
                                self._post_sl_pending_cycles.pop(symbol, None)
                                logger.warning(
                                    f"✅ {symbol} 趋势确认通过(开空)：trend_score={trend_score:.1f} "
                                    f"< -{self._sl_trend_confirm_threshold:.1f}，允许重新入场做空"
                                )
                            else:
                                block_reason = (
                                    f"止损后等待趋势确认(开空被阻止): trend_score={trend_score:.1f} "
                                    f"需要 < -{self._sl_trend_confirm_threshold:.1f} ({waited}/{self.POST_SL_MAX_WAIT_CYCLES}周期)"
                                )
                        else:
                            # 价格未有效移动或模式不匹配，保持等待状态
                            block_reason = (
                                f"止损后等待趋势确认(无有效价格移动或模式不匹配): trend_score={trend_score:.1f} ({waited}/{self.POST_SL_MAX_WAIT_CYCLES}周期)"
                            )
                        
                        if not confirmed:
                            logger.debug(f"🔒 {symbol}: {block_reason}")
                            noop_reasons.append(f"{symbol}: {block_reason}")
                            continue
                
                # ✅ 风控检查：最大持仓数限制
                current_position_count = sum(
                    1 for s in symbols 
                    if s in context.portfolio.positions 
                    and abs(float(getattr(context.portfolio.positions.get(s), 'quantity', 0.0) or 0.0)) > self._quantity_precision
                )
                if current_position_count >= self._max_concurrent_positions:
                    noop_reasons.append(
                        f"{symbol}: Max concurrent positions ({self._max_concurrent_positions}) reached, "
                        f"current: {current_position_count}"
                    )
                    continue
                
                # ✅ 风控检查：开仓冷却
                if self._last_open_ts > 0:
                    elapsed_ms = ts - self._last_open_ts
                    if elapsed_ms < self._min_open_interval_ms:
                        noop_reasons.append(
                            f"{symbol}: Open cooldown active, "
                            f"elapsed: {elapsed_ms/1000:.0f}s < required: {self._min_open_interval_ms/1000:.0f}s"
                        )
                        continue
                
                action = None
                rationale = ""

                
                if current_mode == StrategyMode.FOLLOW_TREND_GRID:
                    # 顺势网格逻辑
                    if trend_bias == GridBias.LONG and moved_down:
                        # 多头趋势 + 价格回调 → 逢低做多
                        action = TradeDecisionAction.OPEN_LONG
                        rationale = f"Follow-Trend LONG: buy the dip - crossed down ≥1 step from {prev_px:.4f} to {curr_px:.4f}"
                    elif trend_bias == GridBias.SHORT and moved_up and (not is_spot):
                        # 空头趋势 + 价格反弹 → 逢高做空
                        action = TradeDecisionAction.OPEN_SHORT
                        rationale = f"Follow-Trend SHORT: sell the rally - crossed up ≥1 step from {prev_px:.4f} to {curr_px:.4f}"
                    elif trend_bias == GridBias.LONG and moved_up:
                        # 多头趋势 + 价格突破 → 追涨（动量开仓）
                        action = TradeDecisionAction.OPEN_LONG
                        rationale = f"Follow-Trend LONG (Momentum): breakout - crossed up ≥1 step from {prev_px:.4f} to {curr_px:.4f}"
                    elif trend_bias == GridBias.SHORT and moved_down and (not is_spot):
                        # 空头趋势 + 价格破位 → 追空（动量开仓）
                        action = TradeDecisionAction.OPEN_SHORT
                        rationale = f"Follow-Trend SHORT (Momentum): breakdown - crossed down ≥1 step from {prev_px:.4f} to {curr_px:.4f}"
                    else:
                        # 趋势方向与价格运动不匹配，不开仓
                        noop_reasons.append(
                            f"{symbol}: Follow-Trend mode but bias={trend_bias.value if trend_bias else 'None'} not aligned with price move (up={moved_up}, down={moved_down})"
                        )
                        continue
                        
                else:  # COUNTER_TREND_GRID (逆势网格 / 震荡网格)
                    # 逆势网格逻辑：高抛低吸
                    if moved_down:
                        # 新开多头前检查趋势强度
                        # 与加仓阶段一致，强势单边下行（score <= -15）时禁新开逆势多头
                        COUNTER_TREND_LONG_BLOCK = -15.0
                        current_trend = getattr(self, '_current_trend_score', 0.0)
                        if current_trend <= COUNTER_TREND_LONG_BLOCK:
                            noop_reasons.append(
                                f"{symbol}: Counter-Trend LONG blocked — trend_score={current_trend:.1f} <= {COUNTER_TREND_LONG_BLOCK:.1f}，"
                                f"市场处于强势单边下行，禁止逆势新开多头仓"
                            )
                            continue
                        # 价格下跌 → 低吸做多
                        action = TradeDecisionAction.OPEN_LONG
                        rationale = f"Counter-Trend LONG: low buy - crossed down ≥1 step from {prev_px:.4f} to {curr_px:.4f}{self._zone_suffix(context)}"
                    elif moved_up:
                        if is_spot:
                            # Spot 只能做多，价格上涨时不开新仓
                            noop_reasons.append(
                                f"{symbol}: Counter-Trend mode but spot cannot short on up move"
                            )
                            continue
                        else:
                            # 新开空头前检查趋势强度
                            # 与加仓阶段一致，强势单边上涨（score >= +15）时禁新开逆势空头
                            COUNTER_TREND_SHORT_BLOCK = 15.0
                            current_trend = getattr(self, '_current_trend_score', 0.0)
                            if current_trend >= COUNTER_TREND_SHORT_BLOCK:
                                noop_reasons.append(
                                    f"{symbol}: Counter-Trend SHORT blocked — trend_score={current_trend:.1f} >= {COUNTER_TREND_SHORT_BLOCK:.1f}，"
                                    f"市场处于强势单边上涨，禁止逆势新开空头仓"
                                )
                                continue
                            # 合约：价格上涨 → 高抛做空
                            action = TradeDecisionAction.OPEN_SHORT
                            rationale = f"Counter-Trend SHORT: high sell - crossed up ≥1 step from {prev_px:.4f} to {curr_px:.4f}{self._zone_suffix(context)}"
                    else:
                        noop_reasons.append(
                            f"{symbol}: no position — no grid step crossed (prev={prev_px:.4f}, curr={curr_px:.4f})"
                        )
                        continue
                
                if action is None:
                    noop_reasons.append(
                        f"{symbol}: no valid action determined for mode={current_mode.value}"
                    )
                    continue
                
                items.append(
                    TradeDecisionItem(
                        instrument=InstrumentRef(
                            symbol=symbol,
                            exchange_id=self._request.exchange_config.exchange_id,
                        ),
                        action=action,
                        target_qty=base_qty,
                        leverage=(
                            1.0
                            if is_spot
                            else min(
                                float(
                                    self._request.trading_config.max_leverage or 1.0
                                ),
                                float(
                                    constraints.max_leverage
                                    or self._request.trading_config.max_leverage
                                    or 1.0
                                ),
                            )
                        ),
                        confidence=1.0,
                        rationale=rationale,
                    )
                )
                # ✅ 更新开仓时间戳以触发冷却机制，并初始化加仓层数计数为1
                self._last_open_ts = ts
                self._position_grid_counts[symbol] = 1  # 新开仓，层数从1开始
                continue

            # With position: adjust strictly when crossing grid lines from previous to current price
            # 修复：持仓时直接使用 current_price vs avg_price 判断网格触发
            # 这样价格相对于 avg_price 变化超过 step_pct 就会触发
            curr_px = float(price_map.get(symbol) or 0.0)
            if curr_px <= 0 or avg_px <= 0:
                noop_reasons.append(
                    f"{symbol}: missing curr_px or avg_px; cannot evaluate grid crossing"
                )
                continue

            # 计算当前价格相对于 avg_price 的网格偏移
            # grid_index > 0 表示价格高于 avg_price，< 0 表示低于
            def grid_index_from_avg(px: float) -> int:
                return int(math.floor((px / avg_px - 1.0) / max(self._step_pct, 1e-9)))

            gi_curr = grid_index_from_avg(curr_px)
            
            # 添加详细日志帮助诊断
            logger.debug(
                f"{symbol}: grid position check - "
                f"curr_px={curr_px:.4f} avg_px={avg_px:.4f} "
                f"gi_curr={gi_curr} step_pct={self._step_pct:.4f} qty={qty:.4f}"
            )
            
            # 当 gi_curr == 0 时，价格在 avg_price 附近，不触发
            if gi_curr == 0:
                lower = avg_px * (1.0 - self._step_pct)
                upper = avg_px * (1.0 + self._step_pct)
                noop_reasons.append(
                    f"{symbol}: position — price {curr_px:.4f} within grid zone [{lower:.4f}, {upper:.4f}] around avg {avg_px:.4f}"
                )
                continue

            # Optional: enforce configured grid zone around average
            if (avg_px > 0) and (
                (self._grid_lower_pct is not None) or (self._grid_upper_pct is not None)
            ):
                lower_bound = avg_px * (1.0 - float(self._grid_lower_pct or 0.0))
                upper_bound = avg_px * (1.0 + float(self._grid_upper_pct or 0.0))
                if (price < lower_bound) or (price > upper_bound):
                    noop_reasons.append(
                        f"{symbol}: price {price:.4f} outside grid zone [{lower_bound:.4f}, {upper_bound:.4f}]"
                    )
                    continue

            # Long: add on down (gi_curr < 0), reduce on up (gi_curr > 0)
            if qty > 0:
                # gi_curr 表示当前价格相对于 avg_price 偏移了几个 grid
                applied_steps = min(abs(gi_curr), int(self._max_steps))
                if gi_curr < 0:
                    # ===============================================
                    # 动态加仓逻辑：基于趋势强度和策略模式调整阈值
                    # ===============================================
                    # 计算当前pnl
                    pos_for_pnl = context.portfolio.positions.get(symbol)
                    pnl_curr = 0.0
                    if pos_for_pnl:
                        mark_px_curr = float(price_map.get(symbol) or pos_for_pnl.mark_price or 0.0)
                        avg_px_curr = float(pos_for_pnl.avg_price or 0.0)
                        lev_curr = float(getattr(pos_for_pnl, 'leverage', 1.0) or 1.0)
                        if mark_px_curr > 0 and avg_px_curr > 0:
                            pnl_curr = (mark_px_curr - avg_px_curr) / avg_px_curr * 100.0 * lev_curr
                    
                    # 获取趋势评分(从compose参数传入)
                    trend_score_for_check = self._current_trend_score
                    
                    # 读取该symbol实际加仓层数（修复：原硬编码为1）
                    current_grid_count = self._position_grid_counts.get(symbol, 1)
                    
                    # 调用动态加仓判断方法
                    allowed, reason = self._should_allow_grid_add(
                        symbol=symbol,
                        pnl_pct=pnl_curr,
                        trend_score=trend_score_for_check,
                        strategy_mode=self._current_strategy_mode,
                        grid_count=current_grid_count,
                        position_side="long",  # 多头持仓方向
                    )
                    
                    if not allowed:
                        logger.warning(f"⛔ {symbol}: Grid long add BLOCKED - {reason}")
                        noop_reasons.append(f"{symbol}: Grid long add blocked - {reason}")
                        continue
                    else:
                        logger.debug(f"✅ {symbol}: Grid long add allowed - {reason}")
                    
                    # ✅ 风控检查：最大持仓数限制（加仓也需要检查）
                    current_position_count = sum(
                        1 for s in symbols 
                        if s in context.portfolio.positions 
                        and abs(float(getattr(context.portfolio.positions.get(s), 'quantity', 0.0) or 0.0)) > self._quantity_precision
                    )
                    if current_position_count >= self._max_concurrent_positions:
                        noop_reasons.append(
                            f"{symbol}: Max concurrent positions ({self._max_concurrent_positions}) reached (grid add blocked), "
                            f"current: {current_position_count}"
                        )
                        continue
                    
                    # ✅ 风控检查：开仓冷却（加仓也视为开仓）
                    if self._last_open_ts > 0:
                        elapsed_ms = ts - self._last_open_ts
                        if elapsed_ms < self._min_open_interval_ms:
                            noop_reasons.append(
                                f"{symbol}: Open cooldown active (grid add blocked), "
                                f"elapsed: {elapsed_ms/1000:.0f}s < required: {self._min_open_interval_ms/1000:.0f}s"
                            )
                            continue
                    
                    # 价格低于 avg_price，加仓
                    items.append(
                        TradeDecisionItem(
                            instrument=InstrumentRef(
                                symbol=symbol,
                                exchange_id=self._request.exchange_config.exchange_id,
                            ),
                            action=TradeDecisionAction.OPEN_LONG,
                            target_qty=base_qty * applied_steps,
                            leverage=1.0
                            if is_spot
                            else min(
                                float(self._request.trading_config.max_leverage or 1.0),
                                float(
                                    constraints.max_leverage
                                    or self._request.trading_config.max_leverage
                                    or 1.0
                                ),
                            ),
                            confidence=min(1.0, applied_steps / float(self._max_steps)),
                            rationale=f"Grid long add: price {curr_px:.4f} is {abs(gi_curr)} grid(s) below avg {avg_px:.4f}, adding {applied_steps} step(s) [layer={current_grid_count}]{self._zone_suffix(context)}",
                        )
                    )
                    # ✅ 更新开仓时间戳和加仓层数
                    self._last_open_ts = ts
                    self._position_grid_counts[symbol] = current_grid_count + 1
                elif gi_curr > 0:
                    # 价格高于 avg_price，减仓锁定利润
                    pos_for_close = context.portfolio.positions.get(symbol)
                    close_leverage = float(getattr(pos_for_close, 'leverage', 1.0) or 1.0)
                    items.append(
                        TradeDecisionItem(
                            instrument=InstrumentRef(
                                symbol=symbol,
                                exchange_id=self._request.exchange_config.exchange_id,
                            ),
                            action=TradeDecisionAction.CLOSE_LONG,
                            target_qty=min(abs(qty), base_qty * applied_steps),
                            leverage=close_leverage,
                            confidence=min(1.0, applied_steps / float(self._max_steps)),
                            rationale=f"Grid long reduce: price {curr_px:.4f} is {gi_curr} grid(s) above avg {avg_px:.4f}, reducing {applied_steps} step(s){self._zone_suffix(context)}",
                        )
                    )
                continue

            # Short: add on up (gi_curr > 0), cover on down (gi_curr < 0)
            if qty < 0:
                applied_steps = min(abs(gi_curr), int(self._max_steps))
                
                if gi_curr > 0 and (not is_spot):
                    # ===============================================
                    # 动态加仓逻辑：基于趋势强度和策略模式调整阈值
                    # ===============================================
                    # 计算当前pnl（空仓方向相反）
                    pos_for_pnl = context.portfolio.positions.get(symbol)
                    pnl_curr = 0.0
                    if pos_for_pnl:
                        mark_px_curr = float(price_map.get(symbol) or pos_for_pnl.mark_price or 0.0)
                        avg_px_curr = float(pos_for_pnl.avg_price or 0.0)
                        lev_curr = float(getattr(pos_for_pnl, 'leverage', 1.0) or 1.0)
                        if mark_px_curr > 0 and avg_px_curr > 0:
                            # 空仓pnl计算：价格上涨亏损
                            pnl_curr = (avg_px_curr - mark_px_curr) / avg_px_curr * 100.0 * lev_curr
                    
                    # 获取趋势评分(从所属 compose 参数传入)
                    trend_score_for_check = self._current_trend_score
                    
                    # 读取该symbol实际加仓层数（修复：原硬编码为1）
                    current_grid_count = self._position_grid_counts.get(symbol, 1)
                    
                    # 调用动态加仓判断方法
                    allowed, reason = self._should_allow_grid_add(
                        symbol=symbol,
                        pnl_pct=pnl_curr,
                        trend_score=trend_score_for_check,
                        strategy_mode=self._current_strategy_mode,
                        grid_count=current_grid_count,
                        position_side="short",  # 空头持仓方向
                    )
                    
                    if not allowed:
                        logger.warning(f"⛔ {symbol}: Grid short add BLOCKED - {reason}")
                        noop_reasons.append(f"{symbol}: Grid short add blocked - {reason}")
                        continue
                    else:
                        logger.debug(f"✅ {symbol}: Grid short add allowed - {reason}")
                    
                    # ✅ 风控检查：最大持仓数限制（加仓也需要检查）
                    current_position_count = sum(
                        1 for s in symbols 
                        if s in context.portfolio.positions 
                        and abs(float(getattr(context.portfolio.positions.get(s), 'quantity', 0.0) or 0.0)) > self._quantity_precision
                    )
                    if current_position_count >= self._max_concurrent_positions:
                        noop_reasons.append(
                            f"{symbol}: Max concurrent positions ({self._max_concurrent_positions}) reached (grid short add blocked), "
                            f"current: {current_position_count}"
                        )
                        continue
                    
                    # ✅ 风控检查：开仓冷却（加仓也视为开仓）
                    if self._last_open_ts > 0:
                        elapsed_ms = ts - self._last_open_ts
                        if elapsed_ms < self._min_open_interval_ms:
                            noop_reasons.append(
                                f"{symbol}: Open cooldown active (grid short add blocked), "
                                f"elapsed: {elapsed_ms/1000:.0f}s < required: {self._min_open_interval_ms/1000:.0f}s"
                            )
                            continue
                    
                    # 价格高于 avg_price（对空仓不利），加仓摊平成本
                    logger.info(
                        f"{symbol}: Grid short add triggered - price {curr_px:.4f} is {gi_curr} grid(s) above avg {avg_px:.4f}"
                    )
                    items.append(
                        TradeDecisionItem(
                            instrument=InstrumentRef(
                                symbol=symbol,
                                exchange_id=self._request.exchange_config.exchange_id,
                            ),
                            action=TradeDecisionAction.OPEN_SHORT,
                            target_qty=base_qty * applied_steps,
                            leverage=min(
                                float(self._request.trading_config.max_leverage or 1.0),
                                float(
                                    constraints.max_leverage
                                    or self._request.trading_config.max_leverage
                                    or 1.0
                                ),
                            ),
                            confidence=min(1.0, applied_steps / float(self._max_steps)),
                            rationale=f"Grid short add: price {curr_px:.4f} is {gi_curr} grid(s) above avg {avg_px:.4f}, adding {applied_steps} step(s) [layer={current_grid_count}]{self._zone_suffix(context)}",
                        )
                    )
                    # ✅ 更新开仓时间戳和加仓层数
                    self._last_open_ts = ts
                    self._position_grid_counts[symbol] = current_grid_count + 1
                elif gi_curr < 0:
                    # 价格低于 avg_price（对空仓有利），减仓锁定利润
                    # 计算当前盈亏
                    price_move_pct = (curr_px - avg_px) / avg_px
                    pnl_estimate = -price_move_pct * 100  # 对空仓，价格下跌是盈利
                    
                    # 条件：跨越至少 1 个 grid 或 盈利超过 5%
                    should_close = (applied_steps >= 1) or (pnl_estimate >= 5.0)
                    
                    if should_close:
                        pos_for_close = context.portfolio.positions.get(symbol)
                        close_leverage = float(getattr(pos_for_close, 'leverage', 1.0) or 1.0)
                        
                        logger.info(
                            f"{symbol}: Grid short cover - price {curr_px:.4f} is {abs(gi_curr)} grid(s) below avg {avg_px:.4f}, pnl_est={pnl_estimate:.2f}%"
                        )
                        items.append(
                            TradeDecisionItem(
                                instrument=InstrumentRef(
                                    symbol=symbol,
                                    exchange_id=self._request.exchange_config.exchange_id,
                                ),
                                action=TradeDecisionAction.CLOSE_SHORT,
                                target_qty=min(abs(qty), base_qty * applied_steps),
                                leverage=close_leverage,
                                confidence=min(1.0, applied_steps / float(self._max_steps)),
                                rationale=f"Grid short cover: price {curr_px:.4f} is {abs(gi_curr)} grid(s) below avg {avg_px:.4f}, pnl_est={pnl_estimate:.2f}%, reducing {applied_steps} step(s){self._zone_suffix(context)}",
                            )
                        )
                    else:
                        logger.debug(
                            f"{symbol}: Grid short cover skipped - gi_curr={gi_curr} applied_steps={applied_steps} "
                            f"pnl_est={pnl_estimate:.2f}% (need >=1 step or >=5% profit)"
                        )
                continue

        # Build common rationale fragments for transparency
        # Grid parameters always come from the model now
        src = "LLM"
        zone_desc = None
        if (self._grid_lower_pct is not None) or (self._grid_upper_pct is not None):
            # Prefer price-based zone display using current positions' avg_price
            try:
                zone_entries = []
                for sym, pos in (context.portfolio.positions or {}).items():
                    avg_px = getattr(pos, "avg_price", None)
                    if avg_px is None or float(avg_px) <= 0.0:
                        continue
                    lower_bound = float(avg_px) * (
                        1.0 - float(self._grid_lower_pct or 0.0)
                    )
                    upper_bound = float(avg_px) * (
                        1.0 + float(self._grid_upper_pct or 0.0)
                    )
                    zone_entries.append(f"{sym}=[{lower_bound:.4f}, {upper_bound:.4f}]")
                if zone_entries:
                    zone_desc = "zone_prices(" + "; ".join(zone_entries) + ")"
                else:
                    # Fallback to percent display when no avg_price available
                    zone_desc = f"zone_pct=[-{float(self._grid_lower_pct or 0.0):.4f}, +{float(self._grid_upper_pct or 0.0):.4f}]"
            except Exception:
                zone_desc = f"zone_pct=[-{float(self._grid_lower_pct or 0.0):.4f}, +{float(self._grid_upper_pct or 0.0):.4f}]"
        count_desc = (
            f", count={int(self._grid_count)}" if self._grid_count is not None else ""
        )
        params_desc = f"params(source={src}, step_pct={self._step_pct:.4f}, max_steps={self._max_steps}, base_fraction={self._base_fraction:.4f}"
        if zone_desc:
            params_desc += f", {zone_desc}"
        params_desc += f"{count_desc})"
        advisor_desc = (
            f"; advisor_rationale={self._llm_advice_rationale}"
            if self._llm_advice_rationale
            else ""
        )
        
        # Capture stopped symbols in rationale
        stopped_desc = ""
        if self._stopped_symbols:
           stopped_desc = f". STOPPED_SYMBOLS={list(self._stopped_symbols)}"

        if not items:
            logger.debug(
                "GridComposer produced NOOP plan for compose_id={}", context.compose_id
            )
            # Compose a concise rationale summarizing why no actions were emitted
            summary = "; ".join(noop_reasons) if noop_reasons else "no triggers hit"
            rationale = f"Grid NOOP — reasons: {summary}. {params_desc}{advisor_desc}{stopped_desc}"
            return ComposeResult(instructions=[], rationale=rationale, should_stop=False)

        plan = TradePlanProposal(
            ts=ts,
            items=items,
            rationale=f"Grid plan — {params_desc}{advisor_desc}{stopped_desc}",
        )
        # Reuse parent normalization: quantity filters, buying power, cap_factor, reduceOnly, etc.
        normalized = self._normalize_plan(context, plan)
        return ComposeResult(
            instructions=normalized, 
            rationale=plan.rationale,
            should_stop=should_stop_strategy
        )
