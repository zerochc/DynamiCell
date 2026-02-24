"""Feature pipeline abstractions for the strategy agent.

This module encapsulates the data-fetch and feature-computation steps used by
strategy runtimes. Introducing a dedicated pipeline object means the decision
coordinator no longer needs direct access to the market data source or feature
computer—everything is orchestrated by the pipeline.
"""

from __future__ import annotations

import asyncio
import itertools
from typing import List, Optional

from loguru import logger

from valuecell.agents.common.trading.models import (
    CandleConfig,
    FeaturesPipelineResult,
    FeatureVector,
    UserRequest,
)

from ..data.interfaces import BaseMarketDataSource
from ..data.market import SimpleMarketDataSource
from .candle import SimpleCandleFeatureComputer
from .interfaces import (
    BaseFeaturesPipeline,
    CandleBasedFeatureComputer,
)
from .market_snapshot import MarketSnapshotFeatureComputer
from .orderbook import OrderbookFeatureComputer


class DefaultFeaturesPipeline(BaseFeaturesPipeline):
    """Default pipeline using the simple data source and feature computer."""

    def __init__(
        self,
        *,
        request: UserRequest,
        market_data_source: BaseMarketDataSource,
        candle_feature_computer: CandleBasedFeatureComputer,
        market_snapshot_computer: MarketSnapshotFeatureComputer,
        orderbook_computer: Optional[OrderbookFeatureComputer] = None,
        candle_configurations: Optional[List[CandleConfig]] = None,
    ) -> None:
        self._request = request
        self._market_data_source = market_data_source
        self._candle_feature_computer = candle_feature_computer
        self._symbols = list(dict.fromkeys(request.trading_config.symbols))
        self._market_snapshot_computer = market_snapshot_computer
        self._orderbook_computer = orderbook_computer
        self._candle_configurations = candle_configurations
        self._candle_configurations = candle_configurations or [
            CandleConfig(interval="1m", lookback=300),  # Short-term: 5 hours (300 candles)
            CandleConfig(interval="5m", lookback=240),  # Medium-term: 20 hours (240 candles)
        ]

    async def build(self) -> FeaturesPipelineResult:
        """
        Fetch candles and market snapshot, compute feature vectors concurrently,
        and combine results.
        """

        async def _fetch_candles(interval: str, lookback: int) -> List[FeatureVector]:
            """Fetches candles and computes features for a single (interval, lookback) pair."""
            _candles = await self._market_data_source.get_recent_candles(
                self._symbols, interval, lookback
            )
            return self._candle_feature_computer.compute_features(candles=_candles)

        async def _fetch_market_features() -> List[FeatureVector]:
            """Fetches market snapshot for all symbols and computes features."""
            market_snapshot = await self._market_data_source.get_market_snapshot(
                self._symbols
            )
            market_snapshot = market_snapshot or {}
            return self._market_snapshot_computer.build(
                market_snapshot, self._request.exchange_config.exchange_id
            )
        
        async def _fetch_orderbook_features() -> List[FeatureVector]:
            """Fetches orderbook snapshot and computes features (if enabled)."""
            if self._orderbook_computer is None:
                return []
            
            orderbook_snapshot = await self._market_data_source.get_orderbook_snapshot(
                self._symbols, depth=3
            )
            orderbook_snapshot = orderbook_snapshot or {}
            return self._orderbook_computer.compute_features(
                orderbook_snapshot, self._request.exchange_config.exchange_id
            )

        logger.info(
            f"Starting concurrent data fetching for {len(self._candle_configurations)} candle sets and markets snapshot..."
        )
        tasks = [
            _fetch_candles(config.interval, config.lookback)
            for config in self._candle_configurations
        ]
        tasks.append(_fetch_market_features())
        
        # 如果启用了订单簿特征，添加到并发任务中
        if self._orderbook_computer is not None:
            tasks.append(_fetch_orderbook_features())

        # results = [ [candle_features_1], [candle_features_2], ..., [market_features], [orderbook_features?] ]
        results = await asyncio.gather(*tasks)
        logger.info("Concurrent data fetching complete.")

        # 分离订单簿特征（如果存在）
        orderbook_features: List[FeatureVector] = []
        if self._orderbook_computer is not None:
            orderbook_features = results.pop()
        
        market_features: List[FeatureVector] = results.pop()

        # Flatten the list of lists of candle features
        candle_features: List[FeatureVector] = list(
            itertools.chain.from_iterable(results)
        )

        candle_features.extend(market_features)
        candle_features.extend(orderbook_features)

        return FeaturesPipelineResult(features=candle_features)

    @classmethod
    def from_request(cls, request: UserRequest) -> DefaultFeaturesPipeline:
        """Factory creating the default pipeline from a user request."""
        market_data_source = SimpleMarketDataSource(
            exchange_id=request.exchange_config.exchange_id
        )
        candle_feature_computer = SimpleCandleFeatureComputer()
        market_snapshot_computer = MarketSnapshotFeatureComputer()
        
        # 如果启用了混合策略，创建订单簿特征计算器
        orderbook_computer = None
        if request.trading_config.hybrid_strategy_enabled:
            orderbook_computer = OrderbookFeatureComputer()
            logger.info("Hybrid strategy enabled, orderbook features will be computed.")
        
        return cls(
            request=request,
            market_data_source=market_data_source,
            candle_feature_computer=candle_feature_computer,
            market_snapshot_computer=market_snapshot_computer,
            orderbook_computer=orderbook_computer,
        )
