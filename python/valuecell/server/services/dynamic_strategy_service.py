"""
Dynamic Strategy Scoring Service.

This service evaluates multiple trading strategies and selects the best one
based on real-time market conditions for cryptocurrency trading.
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional

from loguru import logger
from pydantic import BaseModel, Field

from valuecell.agents.common.trading.data.interfaces import BaseMarketDataSource
from valuecell.agents.common.trading.data.market import SimpleMarketDataSource
from valuecell.agents.common.trading.models import UserRequest


class BaseStrategyType(str, Enum):
    """Base strategy types for dynamic selection."""

    TREND = "TREND"  # 趋势动量策略
    GRID = "GRID"  # 均值回归（网格）策略
    BREAKOUT = "BREAKOUT"  # 突破追击策略
    ARBITRAGE = "ARBITRAGE"  # 恐慌/贪婪套利策略


class RiskMode(str, Enum):
    """Risk preference modes."""

    AGGRESSIVE = "AGGRESSIVE"
    NEUTRAL = "NEUTRAL"
    DEFENSIVE = "DEFENSIVE"


class MarketIndicators(BaseModel):
    """Market indicators computed from market data."""

    volatility: float = Field(..., description="Market volatility (0-1)")
    trendStrength: float = Field(..., description="Trend strength (0-1)")
    volumeRatio: float = Field(..., description="Volume ratio vs average (0-1)")
    marketSentiment: float = Field(..., description="Market sentiment (0-1, 0.5=neutral)")


class StrategyScore(BaseModel):
    """Score for a single strategy."""

    name: str = Field(..., description="Strategy name")
    score: float = Field(..., description="Score (0-100)")
    reason: Optional[str] = Field(None, description="Reason for the score")


class MarketStateAndScores(BaseModel):
    """Market state and strategy scores."""

    currentState: str = Field(..., description="Current market state description")
    strategyScores: List[StrategyScore] = Field(..., description="Scores for each strategy")
    recommendedStrategy: str = Field(..., description="Recommended strategy name")
    marketIndicators: MarketIndicators = Field(..., description="Market indicators")


class DynamicStrategyScorer:
    """Dynamic strategy scoring engine.

    Evaluates multiple strategies based on real-time market conditions
    and selects the best one for cryptocurrency trading.
    """

    def __init__(
        self,
        market_data_source: Optional[BaseMarketDataSource] = None,
    ):
        """Initialize the scorer.

        Args:
            market_data_source: Market data source for fetching market data.
                If None, creates a SimpleMarketDataSource.
        """
        self._market_data_source = market_data_source or SimpleMarketDataSource()

    async def calculate_market_indicators(
        self, symbols: List[str], exchange_id: str
    ) -> MarketIndicators:
        """Calculate market indicators from market data.

        Args:
            symbols: List of trading symbols
            exchange_id: Exchange identifier

        Returns:
            MarketIndicators with computed values
        """
        try:
            # Fetch recent candles for volatility and trend calculation
            candles = await self._market_data_source.get_recent_candles(
                symbols, interval="1h", lookback=24
            )
            market_snapshot = await self._market_data_source.get_market_snapshot(symbols)

            if not candles or not market_snapshot:
                logger.warning("Insufficient market data, returning default indicators")
                return MarketIndicators(
                    volatility=0.5,
                    trendStrength=0.5,
                    volumeRatio=0.5,
                    marketSentiment=0.5,
                )

            # Calculate volatility (standard deviation of returns)
            prices = [float(c.close) for c in candles if c.symbol == symbols[0]]
            if len(prices) < 2:
                volatility = 0.5
            else:
                returns = [
                    (prices[i] - prices[i - 1]) / prices[i - 1]
                    for i in range(1, len(prices))
                ]
                import statistics

                volatility = min(1.0, abs(statistics.stdev(returns) if returns else 0.0) * 10)

            # Calculate trend strength (linear regression slope normalized)
            if len(prices) >= 5:
                # Simple linear regression
                n = len(prices)
                x_mean = (n - 1) / 2
                y_mean = sum(prices) / n
                numerator = sum((i - x_mean) * (prices[i] - y_mean) for i in range(n))
                denominator = sum((i - x_mean) ** 2 for i in range(n))
                slope = numerator / denominator if denominator != 0 else 0
                trendStrength = min(1.0, abs(slope / prices[0]) * 1000) if prices[0] else 0.5
            else:
                trendStrength = 0.5

            # Calculate volume ratio (current volume vs average)
            volumes = [float(c.volume) for c in candles if c.symbol == symbols[0] and c.volume]
            if len(volumes) >= 2:
                avg_volume = sum(volumes[:-1]) / (len(volumes) - 1)
                current_volume = volumes[-1] if volumes else avg_volume
                volumeRatio = min(1.0, current_volume / avg_volume if avg_volume > 0 else 0.5)
            else:
                volumeRatio = 0.5

            # Market sentiment (simplified: based on price change and volume)
            # In production, this could call a research agent or external API
            if prices:
                price_change = (prices[-1] - prices[0]) / prices[0] if prices[0] else 0
                # Normalize to 0-1 range: -0.1 (bearish) -> 0.0, +0.1 (bullish) -> 1.0
                marketSentiment = min(1.0, max(0.0, 0.5 + price_change * 5))
            else:
                marketSentiment = 0.5

            return MarketIndicators(
                volatility=volatility,
                trendStrength=trendStrength,
                volumeRatio=volumeRatio,
                marketSentiment=marketSentiment,
            )

        except Exception as e:
            logger.exception("Error calculating market indicators: {}", e)
            return MarketIndicators(
                volatility=0.5,
                trendStrength=0.5,
                volumeRatio=0.5,
                marketSentiment=0.5,
            )

    def calculate_strategy_scores(
        self,
        indicators: MarketIndicators,
        base_strategies: List[BaseStrategyType],
        score_weights: Optional[Dict[str, float]] = None,
    ) -> List[StrategyScore]:
        """Calculate scores for each strategy based on market indicators.

        Args:
            indicators: Market indicators
            base_strategies: List of base strategies to evaluate
            score_weights: Optional weights for different indicators.
                Default: equal weights

        Returns:
            List of strategy scores sorted by score (descending)
        """
        weights = score_weights or {
            "volatility": 0.25,
            "trendStrength": 0.25,
            "volumeRatio": 0.25,
            "marketSentiment": 0.25,
        }

        scores: List[StrategyScore] = []

        # TREND strategy: high score when trend is strong and volatility is moderate
        if BaseStrategyType.TREND in base_strategies:
            trend_score = (
                indicators.trendStrength * 0.7
                + (1 - abs(indicators.volatility - 0.5)) * 0.3
            ) * 100
            scores.append(
                StrategyScore(
                    name="TREND",
                    score=round(trend_score, 2),
                    reason=f"趋势强度: {indicators.trendStrength:.2f}, 波动率: {indicators.volatility:.2f}",
                )
            )

        # GRID strategy: high score when trend is weak and volatility is high
        if BaseStrategyType.GRID in base_strategies:
            grid_score = ((1 - indicators.trendStrength) * 0.6 + indicators.volatility * 0.4) * 100
            scores.append(
                StrategyScore(
                    name="GRID",
                    score=round(grid_score, 2),
                    reason=f"趋势强度: {indicators.trendStrength:.2f} (低), 波动率: {indicators.volatility:.2f} (高)",
                )
            )

        # BREAKOUT strategy: high score when price is near key levels and volume is high
        if BaseStrategyType.BREAKOUT in base_strategies:
            # Simplified: high volume + moderate trend = breakout potential
            breakout_score = (
                indicators.volumeRatio * 0.5 + indicators.trendStrength * 0.3 + (1 - indicators.volatility) * 0.2
            ) * 100
            scores.append(
                StrategyScore(
                    name="BREAKOUT",
                    score=round(breakout_score, 2),
                    reason=f"成交量比率: {indicators.volumeRatio:.2f}, 趋势强度: {indicators.trendStrength:.2f}",
                )
            )

        # ARBITRAGE strategy: high score when sentiment is extreme
        if BaseStrategyType.ARBITRAGE in base_strategies:
            # Score higher when sentiment is far from neutral (0.5)
            arbitrage_score = abs(indicators.marketSentiment - 0.5) * 2 * 100
            scores.append(
                StrategyScore(
                    name="ARBITRAGE",
                    score=round(arbitrage_score, 2),
                    reason=f"市场情绪: {indicators.marketSentiment:.2f} (偏离中性)",
                )
            )

        # Sort by score descending
        scores.sort(key=lambda x: x.score, reverse=True)
        return scores

    def select_strategy(
        self, scores: List[StrategyScore], risk_mode: RiskMode
    ) -> str:
        """Select the best strategy based on scores and risk mode.

        Args:
            scores: List of strategy scores
            risk_mode: Risk preference mode

        Returns:
            Selected strategy name
        """
        if not scores:
            return "TREND"  # Default fallback

        if risk_mode == RiskMode.DEFENSIVE:
            # In defensive mode, prefer lower-risk strategies (GRID, ARBITRAGE)
            defensive_candidates = [
                s for s in scores if s.name in ["GRID", "ARBITRAGE"]
            ]
            if defensive_candidates:
                return defensive_candidates[0].name

        # For aggressive or neutral, select highest score
        return scores[0].name

    async def get_market_state_and_scores(
        self,
        symbols: List[str],
        exchange_id: str,
        base_strategies: List[BaseStrategyType],
        risk_mode: RiskMode = RiskMode.NEUTRAL,
        score_weights: Optional[Dict[str, float]] = None,
    ) -> MarketStateAndScores:
        """Get market state and strategy scores.

        Args:
            symbols: Trading symbols
            exchange_id: Exchange identifier
            base_strategies: List of base strategies to evaluate
            risk_mode: Risk preference mode
            score_weights: Optional weights for indicators

        Returns:
            MarketStateAndScores with recommendations
        """
        # Calculate market indicators
        indicators = await self.calculate_market_indicators(symbols, exchange_id)

        # Calculate strategy scores
        scores = self.calculate_strategy_scores(indicators, base_strategies, score_weights)

        # Select best strategy
        recommended = self.select_strategy(scores, risk_mode)

        # Generate market state description
        state_parts = []
        if indicators.trendStrength > 0.7:
            state_parts.append("强趋势")
        elif indicators.trendStrength < 0.3:
            state_parts.append("弱趋势/震荡")
        if indicators.volatility > 0.7:
            state_parts.append("高波动")
        elif indicators.volatility < 0.3:
            state_parts.append("低波动")
        if indicators.volumeRatio > 1.2:
            state_parts.append("成交量放大")
        if indicators.marketSentiment > 0.7:
            state_parts.append("情绪极度贪婪")
        elif indicators.marketSentiment < 0.3:
            state_parts.append("情绪极度恐惧")

        current_state = "、".join(state_parts) if state_parts else "市场状态中性"

        return MarketStateAndScores(
            currentState=current_state,
            strategyScores=scores,
            recommendedStrategy=recommended,
            marketIndicators=indicators,
        )
