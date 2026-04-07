from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Optional

from loguru import logger

from ..models import (
    ComposeContext,
    ComposeResult,
    Constraints,
    MarketType,
    TradeDecisionAction,
    TradeInstruction,
    TradePlanProposal,
    TradeSide,
    TradingMode,
    UserRequest,
)
from ..utils import extract_price_map

# Contracts for decision making (module-local abstract interfaces).
# Composer hosts the LLM call and guardrails, producing executable instructions.


class BaseComposer(ABC):
    """LLM-driven decision composer with guardrails.

    Input: ComposeContext
    Output: TradeInstruction list
    """

    def __init__(
        self,
        request: UserRequest,
        *,
        default_slippage_bps: int = 25,
        quantity_precision: float = 1e-9,
    ) -> None:
        self._request = request
        self._default_slippage_bps = default_slippage_bps
        self._quantity_precision = quantity_precision

    @abstractmethod
    async def compose(self, context: ComposeContext) -> ComposeResult:
        """Produce normalized trade instructions given the current context.

        This method is async because LLM providers and agent wrappers are often
        asynchronous. Implementations should perform any network/IO and return
        a validated ComposeResult containing instructions and optional rationale.
        """
        raise NotImplementedError

    def _init_buying_power_context(
        self,
        context: ComposeContext,
    ) -> tuple:
        """Initialize buying power tracking context.

        Returns:
            (equity, allowed_lev, constraints, projected_gross, price_map)
        """
        constraints = context.portfolio.constraints or Constraints(
            max_positions=self._request.trading_config.max_positions,
            max_leverage=self._request.trading_config.max_leverage,
        )

        # Compute equity based on market type:
        if self._request.exchange_config.market_type == MarketType.SPOT:
            # Spot: use available account_balance as equity
            equity = float(context.portfolio.account_balance or 0.0)
        else:
            # Derivatives: use portfolio equity (account_balance + net exposure), or total_value if provided
            if getattr(context.portfolio, "total_value", None) is not None:
                equity = float(context.portfolio.total_value or 0.0)
            else:
                account_balance = float(context.portfolio.account_balance or 0.0)
                net = float(context.portfolio.net_exposure or 0.0)
                equity = account_balance + net

        # Market-type leverage policy: SPOT -> 1.0; Derivatives -> constraints
        if self._request.exchange_config.market_type == MarketType.SPOT:
            allowed_lev = 1.0
        else:
            allowed_lev = (
                float(constraints.max_leverage)
                if constraints.max_leverage is not None
                else 1.0
            )

        # Initialize projected gross exposure
        price_map = extract_price_map(context.features)
        if getattr(context.portfolio, "gross_exposure", None) is not None:
            projected_gross = float(context.portfolio.gross_exposure or 0.0)
        else:
            projected_gross = 0.0
            for sym, snap in context.portfolio.positions.items():
                px = float(
                    price_map.get(sym) or getattr(snap, "mark_price", 0.0) or 0.0
                )
                projected_gross += abs(float(snap.quantity)) * px

        return equity, allowed_lev, constraints, projected_gross, price_map

    def _normalize_quantity(
        self,
        symbol: str,
        quantity: float,
        side: TradeSide,
        current_qty: float,
        constraints: Constraints,
        equity: float,
        allowed_lev: float,
        projected_gross: float,
        price_map: Dict[str, float],
        is_close: bool = False,  # 平仓指令豁免min_trade_qty/min_notional过滤
    ) -> tuple:
        """Normalize quantity through all guardrails: filters, caps, and buying power.

        Returns:
            (final_qty, consumed_buying_power_delta)
        """
        qty = quantity

        # Step 1: per-order filters (step size, min notional, max order qty)
        logger.debug(f"_normalize_quantity Step 1: {symbol} qty={qty} before filters")
        qty = self._apply_quantity_filters(
            symbol,
            qty,
            float(constraints.quantity_step or 0.0),
            float(constraints.min_trade_qty or 0.0),
            constraints.max_order_qty,
            constraints.min_notional,
            price_map,
            is_close=is_close,  # 平仓指令豁免min限制
        )
        logger.debug(f"_normalize_quantity Step 1: {symbol} qty={qty} after filters")

        if qty <= self._quantity_precision:
            logger.warning(
                f"Post-filter quantity for {symbol} is {qty} <= precision {self._quantity_precision} -> returning 0"
            )
            return 0.0, 0.0

        # Step 2: notional/leverage cap (Phase 1 rules)
        price = price_map.get(symbol)
        if price is not None and price > 0:
            # cap_factor controls how aggressively we allow position sizing by notional.
            # Make it configurable via trading_config.cap_factor (strategy parameter).
            # Default 3.0 allows grid strategies sufficient room for adding positions
            cap_factor = float(self._request.trading_config.cap_factor or 3.0)
            # Ensure minimum cap_factor for all strategies
            cap_factor = max(cap_factor, 3.0)
            
            # For grid strategies with multiple steps, increase cap_factor further
            # to accommodate full grid depth without premature capping
            if hasattr(self._request.trading_config, 'strategy_type'):
                from ..models import StrategyType
                if self._request.trading_config.strategy_type == StrategyType.GRID:
                    # Allow additional room based on grid depth: base 3.0 + extra per max_steps
                    # This ensures grid strategies can add positions across multiple price levels
                    cap_factor = max(cap_factor, 5.0)

            allowed_lev_cap = (
                allowed_lev if math.isfinite(allowed_lev) else float("inf")
            )
            max_abs_by_factor = (cap_factor * equity) / float(price)
            max_abs_by_lev = (allowed_lev_cap * equity) / float(price)
            max_abs_final = min(max_abs_by_factor, max_abs_by_lev)

            desired_final = current_qty + (qty if side is TradeSide.BUY else -qty)
            if math.isfinite(max_abs_final) and abs(desired_final) > max_abs_final:
                target_abs = max_abs_final
                new_qty = max(0.0, target_abs - abs(current_qty))
                if new_qty < qty:
                    logger.debug(
                        "Capping {} qty due to notional/leverage (price={}, cap_factor={}, old_qty={}, new_qty={})",
                        symbol,
                        price,
                        cap_factor,
                        qty,
                        new_qty,
                    )
                    qty = new_qty

        if qty <= self._quantity_precision:
            logger.debug(
                "Post-cap quantity for {} is {} <= precision {} -> skipping",
                symbol,
                qty,
                self._quantity_precision,
            )
            return 0.0, 0.0

        # Step 2.5: Re-check min_notional after capping
        # The cap might have reduced quantity below min_notional threshold
        # 平仓指令豁免 min_notional 检查
        if not is_close and constraints.min_notional is not None and price is not None and price > 0:
            notional_after_cap = qty * price
            
            # Handle min_notional as either a scalar or a dict (per-symbol)
            if isinstance(constraints.min_notional, dict):
                min_notional_value = constraints.min_notional.get(symbol)
                if min_notional_value is not None and notional_after_cap < float(min_notional_value):
                    logger.warning(
                        "Post-cap notional for {} is {:.4f} < min_notional={} -> skipping",
                        symbol,
                        notional_after_cap,
                        min_notional_value,
                    )
                    return 0.0, 0.0
            else:
                # Scalar min_notional
                if notional_after_cap < float(constraints.min_notional):
                    logger.warning(
                        "Post-cap notional for {} is {:.4f} < min_notional={} -> skipping",
                        symbol,
                        notional_after_cap,
                        constraints.min_notional,
                    )
                    return 0.0, 0.0

        # Step 3: buying power clamp
        px = price_map.get(symbol)
        if px is None or px <= 0:
            # Without a valid price, we cannot safely assess notional or buying power.
            # Allow only de-risking (reductions/closures); block new/exposure-increasing trades.
            is_reduction = (side is TradeSide.BUY and current_qty < 0) or (
                side is TradeSide.SELL and current_qty > 0
            )
            if is_reduction:
                # Clamp to the current absolute position to avoid overshooting zero
                final_qty = min(qty, abs(current_qty))
                logger.warning(
                    "Missing price for {} — allowing reduce-only trade: final_qty={} (current_qty={})",
                    symbol,
                    final_qty,
                    current_qty,
                )
            else:
                logger.warning(
                    "Missing price for {} — blocking exposure-increasing trade (side={}, qty={})",
                    symbol,
                    side,
                    qty,
                )
                return 0.0, 0.0
        else:
            if self._request.exchange_config.market_type == MarketType.SPOT:
                # Spot: cash-only buying power
                avail_bp = max(0.0, equity)
            else:
                # Derivatives: margin-based buying power
                avail_bp = max(0.0, equity * allowed_lev - projected_gross)
            # When buying power is exhausted, we should still allow reductions/closures.
            # Set additional purchasable units to 0 but proceed with piecewise logic
            # so that de-risking trades are not blocked.
            a = abs(current_qty)
            # Conservative buffer for expected slippage: assume execution price may move
            # against us by `self._default_slippage_bps`. Use a higher effective price
            # when computing how many units fit into available buying power so that
            # planned increases don't accidentally exceed real-world costs.
            slip_bps = float(self._default_slippage_bps or 0.0)
            slip = slip_bps / 10000.0
            effective_px = float(px) * (1.0 + slip)
            
            # For derivatives: avail_bp is margin, multiply by leverage to get contract purchasing power
            # For spot: leverage is 1.0, so this formula works for both
            if self._request.exchange_config.market_type == MarketType.SPOT:
                ap_units = (avail_bp / effective_px) if avail_bp > 0 else 0.0
            else:
                # Derivatives: margin × leverage = notional purchasing power
                ap_units = (avail_bp * allowed_lev / effective_px) if avail_bp > 0 else 0.0


            # Piecewise: additional gross consumption must fit into available BP
            if side is TradeSide.BUY:
                if current_qty >= 0:
                    q_allowed = ap_units
                else:
                    if qty <= 2 * a:
                        q_allowed = qty
                    else:
                        q_allowed = 2 * a + ap_units
            else:  # SELL
                if current_qty <= 0:
                    q_allowed = ap_units
                else:
                    if qty <= 2 * a:
                        q_allowed = qty
                    else:
                        q_allowed = 2 * a + ap_units

            final_qty = max(0.0, min(qty, q_allowed))

        if final_qty <= self._quantity_precision:
            logger.debug(
                "Post-buying-power quantity for {} is {} <= precision {} -> skipping",
                symbol,
                final_qty,
                self._quantity_precision,
            )
            return 0.0, 0.0

        # Compute consumed buying power delta
        abs_before = abs(current_qty)
        abs_after = abs(
            current_qty + (final_qty if side is TradeSide.BUY else -final_qty)
        )
        delta_abs = abs_after - abs_before
        # Use effective price (with slippage) for consumed buying power to stay conservative
        # If px was missing, we would have returned earlier for exposure-increasing trades;
        # for reduction-only trades, treat consumed buying power as 0.
        if px is None or px <= 0:
            consumed_bp_delta = 0.0
        else:
            # Recompute effective price consistently with the clamp
            slip_bps = float(self._default_slippage_bps or 0.0)
            slip = slip_bps / 10000.0
            effective_px = float(px) * (1.0 + slip)
            
            # For derivatives, consumed BP is margin = notional / leverage
            # For spot, leverage=1.0, so formula works for both
            if self._request.exchange_config.market_type == MarketType.SPOT:
                consumed_bp_delta = (delta_abs * effective_px) if delta_abs > 0 else 0.0
            else:
                # Derivatives: margin consumed = notional / leverage
                consumed_bp_delta = (delta_abs * effective_px / allowed_lev) if delta_abs > 0 else 0.0


        return final_qty, consumed_bp_delta

    def _normalize_plan(
        self,
        context: ComposeContext,
        plan: TradePlanProposal,
    ) -> List[TradeInstruction]:
        instructions: List[TradeInstruction] = []

        # --- prepare state ---
        projected_positions: Dict[str, float] = {
            symbol: snapshot.quantity
            for symbol, snapshot in context.portfolio.positions.items()
        }

        def _count_active(pos_map: Dict[str, float]) -> int:
            return sum(1 for q in pos_map.values() if abs(q) > self._quantity_precision)

        active_positions = _count_active(projected_positions)

        # Initialize buying power context
        equity, allowed_lev, constraints, projected_gross, price_map = (
            self._init_buying_power_context(context)
        )

        max_positions = constraints.max_positions
        max_position_qty = constraints.max_position_qty

        # --- process each planned item ---
        for idx, item in enumerate(plan.items):
            symbol = item.instrument.symbol
            current_qty = projected_positions.get(symbol, 0.0)

            # determine the intended target quantity (clamped by max_position_qty)
            target_qty = self._resolve_target_quantity(
                item, current_qty, max_position_qty
            )
            # SPOT long-only: do not allow negative target quantities
            if (
                self._request.exchange_config.market_type == MarketType.SPOT
                and target_qty < 0
            ):
                target_qty = 0.0
            # Enforce: single-lot per symbol and no direct flip. If target flips side,
            # split into two sub-steps: first flat to 0, then open to target side.
            sub_targets: List[float] = []
            if current_qty * target_qty < 0:
                sub_targets = [0.0, float(target_qty)]
            else:
                sub_targets = [float(target_qty)]

            local_current = float(current_qty)
            for sub_i, sub_target in enumerate(sub_targets):
                delta = sub_target - local_current

                if abs(delta) <= self._quantity_precision:
                    continue

                is_new_position = (
                    abs(local_current) <= self._quantity_precision
                    and abs(sub_target) > self._quantity_precision
                )
                if (
                    is_new_position
                    and max_positions is not None
                    and active_positions >= int(max_positions)
                ):
                    logger.warning(
                        "Skipping symbol {} due to max_positions constraint (active={} max={})",
                        symbol,
                        active_positions,
                        max_positions,
                    )
                    continue

                side = TradeSide.BUY if delta > 0 else TradeSide.SELL
                # requested leverage (default 1.0), clamped to constraints
                requested_lev = (
                    float(item.leverage)
                    if getattr(item, "leverage", None) is not None
                    else 1.0
                )
                allowed_lev_item = (
                    float(constraints.max_leverage)
                    if constraints.max_leverage is not None
                    else requested_lev
                )
                if self._request.exchange_config.market_type == MarketType.SPOT:
                    # Spot: long-only, no leverage
                    final_leverage = 1.0
                else:
                    final_leverage = max(1.0, min(requested_lev, allowed_lev_item))
                quantity = abs(delta)

                # Normalize quantity through all guardrails
                # 平仓指令豁免min_trade_qty/min_notional过滤，避免残仓被过滤为0导致SKIPPED CLOSE
                is_close_instruction = item.action in (
                    TradeDecisionAction.CLOSE_LONG,
                    TradeDecisionAction.CLOSE_SHORT,
                )
                logger.debug(f"Before normalize: {symbol} quantity={quantity}")
                quantity, consumed_bp = self._normalize_quantity(
                    symbol,
                    quantity,
                    side,
                    local_current,
                    constraints,
                    equity,
                    allowed_lev,
                    projected_gross,
                    price_map,
                    is_close=is_close_instruction,  # 平仓指令豁免min限制
                )
                logger.debug(
                    f"After normalize: {symbol} quantity={quantity}, consumed_bp={consumed_bp}"
                )

                if quantity <= self._quantity_precision:
                    # 判断是否为平仓类指令（CLOSE_LONG / CLOSE_SHORT）
                    is_close_action = item.action in (
                        TradeDecisionAction.CLOSE_LONG,
                        TradeDecisionAction.CLOSE_SHORT,
                    )
                    if is_close_action:
                        # 平仓指令被归一化为0，说明虚拟仓位数量极小但未被清零
                        # 这会导致止盈/止损循环触发但始终无效，是严重状态异常
                        logger.error(
                            f"🚨 SKIPPED CLOSE: {symbol} action={item.action.value} "
                            f"quantity={quantity} <= precision={self._quantity_precision} after normalization. "
                            f"原始请求量={item.target_qty:.6f}, 当前虚拟仓位qty={current_qty:.6f}. "
                            f"虚拟仓位可能处于状态异常（数量极小无法平仓），请检查portfolio同步。"
                        )
                        # P1修复：仅在虚拟盘（VIRTUAL/PAPER）模式下才强制清零
                        # 实盘（LIVE）模式下：不修改本地状态，下一周期会从交易所同步真实持仓
                        # 实盘模式下只记录ERROR，让交易所数据作为最终真相来源
                        is_virtual_mode = (
                            self._request.exchange_config.trading_mode == TradingMode.VIRTUAL
                        )
                        if is_virtual_mode:
                            pos_snap = context.portfolio.positions.get(symbol)
                            if pos_snap is not None and abs(float(pos_snap.quantity or 0.0)) > 0:
                                old_qty = pos_snap.quantity
                                pos_snap.quantity = 0.0
                                pos_snap.unrealized_pnl = 0.0
                                projected_positions[symbol] = 0.0
                                logger.warning(
                                    f"🔧 [VIRTUAL] 强制清零虚拟持仓 {symbol}: qty: {old_qty:.6f} → 0.0 "
                                    f"（平仓归一化为0，持仓残留已自动清除）"
                                )
                        else:
                            # LIVE模式：不强制清零，依赖下一周期的交易所持仓同步来更新本地状态
                            logger.error(
                                f"🚨 [LIVE] SKIPPED CLOSE quantity归零但本地持仓未清零: {symbol} qty={current_qty:.6f}. "
                                f"将依赖下一周期从交易所同步真实持仓状态。"
                            )
                    else:
                        logger.warning(
                            f"SKIPPED: {symbol} quantity={quantity} <= precision={self._quantity_precision} after normalization"
                        )
                    continue


                # Update projected positions for subsequent guardrails
                signed_delta = quantity if side is TradeSide.BUY else -quantity
                projected_positions[symbol] = local_current + signed_delta
                projected_gross += consumed_bp

                # active positions accounting
                if is_new_position:
                    active_positions += 1
                if abs(projected_positions[symbol]) <= self._quantity_precision:
                    active_positions = max(active_positions - 1, 0)

                # Use a stable per-item sub-index to keep instruction ids unique
                instr = self._create_instruction(
                    context,
                    idx * 10 + sub_i,
                    item,
                    symbol,
                    side,
                    quantity,
                    final_leverage,
                    local_current,
                    sub_target,
                )
                instructions.append(instr)

                # advance local_current for the next sub-step
                local_current = projected_positions[symbol]

        return instructions

    def _create_instruction(
        self,
        context: ComposeContext,
        idx: int,
        item,
        symbol: str,
        side: TradeSide,
        quantity: float,
        final_leverage: float,
        current_qty: float,
        target_qty: float,
    ) -> TradeInstruction:
        """Create a normalized TradeInstruction with metadata."""
        final_target = current_qty + (quantity if side is TradeSide.BUY else -quantity)
        meta = {
            "requested_target_qty": target_qty,
            "current_qty": current_qty,
            "final_target_qty": final_target,
            "action": item.action.value,
        }
        if item.confidence is not None:
            meta["confidence"] = item.confidence
        if item.rationale:
            meta["rationale"] = item.rationale

        # For derivatives/perpetual markets, mark reduceOnly when instruction reduces absolute exposure to avoid accidental reverse opens
        # Note: Exchange-specific parameter name normalization (e.g., reduceOnly vs reduce_only) is handled by the execution gateway
        try:
            if self._request.exchange_config.market_type != MarketType.SPOT:
                if abs(final_target) < abs(current_qty):
                    meta["reduceOnly"] = True
        except Exception:
            # Ignore any exception; do not block instruction creation
            pass

        instruction = TradeInstruction(
            instruction_id=f"{context.compose_id}:{symbol}:{idx}",
            compose_id=context.compose_id,
            instrument=item.instrument,
            action=item.action,
            side=side,
            quantity=quantity,
            leverage=final_leverage,
            max_slippage_bps=self._default_slippage_bps,
            meta=meta,
        )
        logger.debug(
            "Created TradeInstruction {} for {} side={} qty={} lev={}",
            instruction.instruction_id,
            symbol,
            instruction.side,
            instruction.quantity,
            final_leverage,
        )
        return instruction

    def _resolve_target_quantity(
        self,
        item,
        current_qty: float,
        max_position_qty: Optional[float],
    ) -> float:
        # NOOP: keep current position
        if item.action == TradeDecisionAction.NOOP:
            return current_qty

        # Interpret target_qty as operation magnitude (not final position), normalized to positive
        mag = abs(float(item.target_qty))
        target = current_qty

        # Compute target position per open/close long/short action
        if item.action == TradeDecisionAction.OPEN_LONG:
            base = current_qty if current_qty > 0 else 0.0
            target = base + mag
        elif item.action == TradeDecisionAction.OPEN_SHORT:
            base = current_qty if current_qty < 0 else 0.0
            target = base - mag
        elif item.action == TradeDecisionAction.CLOSE_LONG:
            if current_qty > 0:
                target = max(current_qty - mag, 0.0)
            else:
                # No long position, keep unchanged
                target = current_qty
        elif item.action == TradeDecisionAction.CLOSE_SHORT:
            if current_qty < 0:
                target = min(current_qty + mag, 0.0)
            else:
                # No short position, keep unchanged
                target = current_qty
        else:
            # Fallback: treat unknown action as NOOP
            target = current_qty

        # Clamp by max_position_qty (symmetric)
        if max_position_qty is not None:
            max_abs = abs(float(max_position_qty))
            target = max(-max_abs, min(max_abs, target))

        return target

    def _apply_quantity_filters(
        self,
        symbol: str,
        quantity: float,
        quantity_step: float,
        min_trade_qty: float,
        max_order_qty: Optional[float],
        min_notional: Optional[float],
        price_map: Dict[str, float],
        is_close: bool = False,  # 平仓指令豁免最小交易量限制
    ) -> float:
        qty = quantity
        logger.debug(f"Filtering {symbol}: initial qty={qty}")

        if max_order_qty is not None:
            qty = min(qty, float(max_order_qty))
            logger.debug(f"After max_order_qty filter: qty={qty}")

        if quantity_step > 0:
            qty = math.floor(qty / quantity_step) * quantity_step
            logger.debug(f"After quantity_step filter: qty={qty}")

        if qty <= 0:
            logger.warning(f"FILTERED: {symbol} qty={qty} <= 0")
            return 0.0

        # 平仓指令豁免 min_trade_qty 和 min_notional 检查
        # 开仓才需要满足最小交易量，平仓需要尽可能完全执行以避免残仓卷入SKIPPED CLOSE循环
        if is_close:
            logger.debug(
                f"{symbol}: CLOSE instruction exempted from min_trade_qty/min_notional check, using qty={qty}"
            )
            return qty

        if qty < min_trade_qty:
            logger.warning(
                f"FILTERED: {symbol} qty={qty} < min_trade_qty={min_trade_qty}"
            )
            return 0.0

        if min_notional is not None:
            price = price_map.get(symbol)
            if price is None:
                logger.warning(f"FILTERED: {symbol} no price reference available")
                return 0.0
            notional = qty * price
            
            # Handle min_notional as either a scalar or a dict (per-symbol)
            if isinstance(min_notional, dict):
                min_notional_value = min_notional.get(symbol)
                if min_notional_value is None:
                    # Symbol not in dict, skip this check
                    logger.debug(f"No min_notional configured for {symbol}, skipping check")
                else:
                    if notional < float(min_notional_value):
                        logger.warning(
                            f"FILTERED: {symbol} notional={notional:.4f} < min_notional={min_notional_value}"
                        )
                        return 0.0
                    logger.debug(
                        f"Passed min_notional check: notional={notional:.4f} >= {min_notional_value}"
                    )
            else:
                # Scalar min_notional
                if notional < float(min_notional):
                    logger.warning(
                        f"FILTERED: {symbol} notional={notional:.4f} < min_notional={min_notional}"
                    )
                    return 0.0
                logger.debug(
                    f"Passed min_notional check: notional={notional:.4f} >= {min_notional}"
                )

        logger.debug(f"Final qty for {symbol}: {qty}")
        return qty
