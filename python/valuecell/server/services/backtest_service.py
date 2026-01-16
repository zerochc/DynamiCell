"""
Backtest Service for Strategy Testing (Binance only).

This service provides backtesting functionality to test trading strategies
against historical market data from Binance.
"""

from __future__ import annotations

import asyncio
import math
import statistics
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import ccxt.pro as ccxtpro
from loguru import logger
from pydantic import BaseModel, Field

from valuecell.agents.common.trading.data.market import SimpleMarketDataSource
from valuecell.agents.common.trading.models import Candle, UserRequest
from valuecell.agents.common.trading.utils import get_exchange_cls, normalize_symbol


class BacktestConfig(BaseModel):
    """Backtest configuration."""

    strategy_id: Optional[str] = Field(None, description="Strategy ID to backtest")
    strategy_config: Optional[dict] = Field(None, description="Strategy config for new backtest")
    start_date: datetime = Field(..., description="Backtest start date")
    end_date: datetime = Field(..., description="Backtest end date")
    initial_capital: float = Field(..., gt=0, description="Initial capital")
    symbols: List[str] = Field(..., description="Trading symbols")
    interval: str = Field("1h", description="Candle interval (e.g., '1h', '1d')")


class BacktestTrade(BaseModel):
    """Backtest trade record."""

    symbol: str = Field(..., description="Trading symbol")
    action: str = Field(..., description="Trade action")
    entry_price: float = Field(..., description="Entry price")
    exit_price: float = Field(..., description="Exit price")
    quantity: float = Field(..., description="Quantity")
    pnl: float = Field(..., description="PnL")
    pnl_pct: float = Field(..., description="PnL percentage")
    entry_time: datetime = Field(..., description="Entry time")
    exit_time: datetime = Field(..., description="Exit time")


class BacktestResult(BaseModel):
    """Backtest result."""

    backtest_id: str = Field(..., description="Backtest ID")
    total_return: float = Field(..., description="Total return")
    total_return_pct: float = Field(..., description="Total return percentage")
    sharpe_ratio: float = Field(..., description="Sharpe ratio")
    max_drawdown: float = Field(..., description="Max drawdown")
    max_drawdown_pct: float = Field(..., description="Max drawdown percentage")
    win_rate: float = Field(..., description="Win rate")
    total_trades: int = Field(..., description="Total number of trades")
    start_date: datetime = Field(..., description="Start date")
    end_date: datetime = Field(..., description="End date")
    equity_curve: List[List[float]] = Field(
        ..., description="Equity curve [[timestamp, equity]]"
    )
    trades: List[BacktestTrade] = Field(..., description="Trade list")


class BinanceBacktestDataSource:
    """Data source for fetching historical data from Binance."""

    def __init__(self):
        """Initialize Binance data source."""
        self.exchange_id = "binance"

    def _normalize_symbol(self, symbol: str) -> str:
        """Normalize symbol for Binance.

        Args:
            symbol: Symbol in format 'BTC-USDT', 'ETH-USDT', etc.

        Returns:
            Normalized Binance symbol (e.g., 'BTC/USDT:USDT')
        """
        base_symbol = symbol.replace("-", "/")
        if ":" not in base_symbol:
            parts = base_symbol.split("/")
            if len(parts) == 2:
                base_symbol = f"{parts[0]}/{parts[1]}:{parts[1]}"
        return base_symbol

    async def fetch_historical_candles(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        interval: str = "1h",
    ) -> List[Candle]:
        """Fetch historical candles from Binance.

        Args:
            symbol: Trading symbol
            start_date: Start date
            end_date: End date
            interval: Candle interval (e.g., '1m', '5m', '1h', '1d')

        Returns:
            List of historical candles
        """
        exchange_cls = get_exchange_cls(self.exchange_id)
        exchange = exchange_cls({"enableRateLimit": True, "newUpdates": False})

        normalized_symbol = self._normalize_symbol(symbol)
        candles: List[Candle] = []

        try:
            # Convert dates to timestamps
            since_ms = int(start_date.timestamp() * 1000)
            end_ms = int(end_date.timestamp() * 1000)

            # Binance has a limit of 1000 candles per request
            # We need to fetch in batches
            current_ms = since_ms
            batch_size = 1000

            while current_ms < end_ms:
                try:
                    raw = await exchange.fetch_ohlcv(
                        normalized_symbol,
                        timeframe=interval,
                        since=current_ms,
                        limit=batch_size,
                    )

                    if not raw:
                        break

                    for row in raw:
                        ts, open_v, high_v, low_v, close_v, vol = row
                        # Stop if we've exceeded end_date
                        if ts > end_ms:
                            break
                        candles.append(
                            Candle(
                                ts=int(ts),
                                instrument={
                                    "symbol": symbol,
                                    "exchange_id": self.exchange_id,
                                },
                                open=float(open_v),
                                high=float(high_v),
                                low=float(low_v),
                                close=float(close_v),
                                volume=float(vol),
                                interval=interval,
                            )
                        )

                    # Move to next batch
                    if len(raw) < batch_size:
                        break
                    current_ms = raw[-1][0] + 1  # Next timestamp after last candle

                except Exception as e:
                    logger.warning(
                        f"Error fetching candles for {symbol} at {current_ms}: {e}"
                    )
                    break
                finally:
                    try:
                        await exchange.close()
                    except Exception:
                        pass

            logger.info(
                f"Fetched {len(candles)} candles for {symbol} from {start_date} to {end_date}"
            )

        except Exception as e:
            logger.exception(f"Failed to fetch historical candles for {symbol}: {e}")

        return candles


class BacktestEngine:
    """Simple backtest engine for strategy testing.

    This is a simplified backtest engine that simulates strategy execution
    on historical data. For full strategy backtesting, you would need to
    integrate with the actual strategy runtime.
    """

    def __init__(self, initial_capital: float):
        """Initialize backtest engine.

        Args:
            initial_capital: Initial capital for backtesting
        """
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.positions: Dict[str, float] = {}  # symbol -> quantity
        self.trades: List[BacktestTrade] = []
        self.equity_curve: List[List[float]] = []  # [[timestamp, equity]]

    def execute_trade(
        self,
        symbol: str,
        action: str,
        price: float,
        quantity: float,
        timestamp: datetime,
    ) -> Optional[BacktestTrade]:
        """Execute a trade in the backtest.

        Args:
            symbol: Trading symbol
            action: Trade action ('open_long', 'close_long', etc.)
            price: Execution price
            quantity: Trade quantity
            timestamp: Trade timestamp

        Returns:
            BacktestTrade if trade was executed, None otherwise
        """
        current_qty = self.positions.get(symbol, 0.0)
        trade_cost = price * quantity
        fee_rate = 0.001  # 0.1% trading fee (Binance typical fee)

        if action in ("open_long", "open_short"):
            # Opening position
            if trade_cost + (trade_cost * fee_rate) > self.cash:
                logger.warning(
                    f"Insufficient cash for {action} on {symbol}: need {trade_cost * (1 + fee_rate)}, have {self.cash}"
                )
                return None

            fee = trade_cost * fee_rate
            self.cash -= (trade_cost + fee)
            self.positions[symbol] = current_qty + (quantity if action == "open_long" else -quantity)

            return BacktestTrade(
                symbol=symbol,
                action=action,
                entry_price=price,
                exit_price=price,  # Will be updated on close
                quantity=quantity,
                pnl=0.0,
                pnl_pct=0.0,
                entry_time=timestamp,
                exit_time=timestamp,
            )

        elif action in ("close_long", "close_short"):
            # Closing position
            if current_qty == 0.0:
                return None  # No position to close

            # Determine if we're closing the right side
            if action == "close_long" and current_qty <= 0:
                return None
            if action == "close_short" and current_qty >= 0:
                return None

            close_qty = min(abs(current_qty), quantity)
            proceeds = price * close_qty
            fee = proceeds * fee_rate
            self.cash += (proceeds - fee)

            # Find corresponding open trade
            entry_price = price  # Simplified: use current price as entry
            pnl = (price - entry_price) * close_qty if current_qty > 0 else (entry_price - price) * close_qty
            pnl_pct = (pnl / (entry_price * close_qty)) * 100 if entry_price > 0 else 0.0

            self.positions[symbol] = current_qty - (close_qty if current_qty > 0 else -close_qty)

            trade = BacktestTrade(
                symbol=symbol,
                action=action,
                entry_price=entry_price,
                exit_price=price,
                quantity=close_qty,
                pnl=pnl,
                pnl_pct=pnl_pct,
                entry_time=timestamp,
                exit_time=timestamp,
            )
            self.trades.append(trade)
            return trade

        return None

    def update_equity(self, prices: Dict[str, float], timestamp: datetime):
        """Update equity curve with current positions.

        Args:
            prices: Current prices for all symbols
            timestamp: Current timestamp
        """
        position_value = sum(
            qty * prices.get(symbol, 0.0) for symbol, qty in self.positions.items() if qty != 0
        )
        equity = self.cash + position_value
        self.equity_curve.append([timestamp.timestamp() * 1000, equity])

    def calculate_metrics(self) -> Dict[str, float]:
        """Calculate backtest performance metrics.

        Returns:
            Dictionary of performance metrics
        """
        if not self.equity_curve:
            return {
                "total_return": 0.0,
                "total_return_pct": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown": 0.0,
                "max_drawdown_pct": 0.0,
                "win_rate": 0.0,
            }

        # Total return
        final_equity = self.equity_curve[-1][1]
        total_return = final_equity - self.initial_capital
        total_return_pct = (total_return / self.initial_capital) * 100 if self.initial_capital > 0 else 0.0

        # Calculate returns for Sharpe ratio
        returns = []
        for i in range(1, len(self.equity_curve)):
            prev_equity = self.equity_curve[i - 1][1]
            curr_equity = self.equity_curve[i][1]
            if prev_equity > 0:
                ret = (curr_equity - prev_equity) / prev_equity
                returns.append(ret)

        # Sharpe ratio (annualized, assuming daily returns)
        sharpe_ratio = 0.0
        if returns and len(returns) > 1:
            mean_return = statistics.mean(returns)
            std_return = statistics.stdev(returns) if len(returns) > 1 else 0.0
            if std_return > 0:
                # Annualize: multiply by sqrt(252) for daily, adjust for interval
                sharpe_ratio = (mean_return / std_return) * math.sqrt(252)

        # Max drawdown
        peak = self.initial_capital
        max_drawdown = 0.0
        max_drawdown_pct = 0.0
        for _, equity in self.equity_curve:
            if equity > peak:
                peak = equity
            drawdown = peak - equity
            if drawdown > max_drawdown:
                max_drawdown = drawdown
                max_drawdown_pct = (drawdown / peak) * 100 if peak > 0 else 0.0

        # Win rate
        winning_trades = [t for t in self.trades if t.pnl > 0]
        win_rate = (len(winning_trades) / len(self.trades)) * 100 if self.trades else 0.0

        return {
            "total_return": total_return,
            "total_return_pct": total_return_pct,
            "sharpe_ratio": sharpe_ratio,
            "max_drawdown": max_drawdown,
            "max_drawdown_pct": max_drawdown_pct,
            "win_rate": win_rate,
        }


class BacktestService:
    """Service for running backtests on Binance historical data."""

    def __init__(self):
        """Initialize the backtest service."""
        self._active_backtests: Dict[str, BacktestConfig] = {}
        self._backtest_results: Dict[str, BacktestResult] = {}
        self._data_source = BinanceBacktestDataSource()

    async def start_backtest(self, config: BacktestConfig) -> str:
        """Start a new backtest.

        Args:
            config: Backtest configuration

        Returns:
            Backtest ID
        """
        backtest_id = str(uuid.uuid4())
        self._active_backtests[backtest_id] = config

        logger.info(
            f"Starting backtest {backtest_id} from {config.start_date} to {config.end_date}"
        )

        # Run backtest in background
        asyncio.create_task(self._run_backtest(backtest_id, config))

        return backtest_id

    async def _run_backtest(self, backtest_id: str, config: BacktestConfig):
        """Run backtest execution.

        Args:
            backtest_id: Backtest ID
            config: Backtest configuration
        """
        try:
            result = await self.run_backtest(config)
            self._backtest_results[backtest_id] = result
            logger.info(f"Backtest {backtest_id} completed successfully")
        except Exception as e:
            logger.exception(f"Backtest {backtest_id} failed: {e}")
            # Create error result
            self._backtest_results[backtest_id] = BacktestResult(
                backtest_id=backtest_id,
                total_return=0.0,
                total_return_pct=0.0,
                sharpe_ratio=0.0,
                max_drawdown=0.0,
                max_drawdown_pct=0.0,
                win_rate=0.0,
                total_trades=0,
                start_date=config.start_date,
                end_date=config.end_date,
                equity_curve=[],
                trades=[],
            )

    async def get_backtest_result(self, backtest_id: str) -> Optional[BacktestResult]:
        """Get backtest result by ID.

        Args:
            backtest_id: Backtest ID

        Returns:
            Backtest result or None if not found
        """
        return self._backtest_results.get(backtest_id)

    async def run_backtest(self, config: BacktestConfig) -> BacktestResult:
        """Run a complete backtest and return results.

        Args:
            config: Backtest configuration

        Returns:
            Backtest result
        """
        backtest_id = str(uuid.uuid4())
        logger.info(
            f"Running backtest {backtest_id} for symbols {config.symbols} "
            f"from {config.start_date} to {config.end_date}"
        )

        # Fetch historical data
        all_candles: Dict[str, List[Candle]] = {}
        for symbol in config.symbols:
            candles = await self._data_source.fetch_historical_candles(
                symbol,
                config.start_date,
                config.end_date,
                config.interval,
            )
            all_candles[symbol] = sorted(candles, key=lambda c: c.ts)

        if not all_candles:
            logger.warning("No historical data fetched for backtest")
            return BacktestResult(
                backtest_id=backtest_id,
                total_return=0.0,
                total_return_pct=0.0,
                sharpe_ratio=0.0,
                max_drawdown=0.0,
                max_drawdown_pct=0.0,
                win_rate=0.0,
                total_trades=0,
                start_date=config.start_date,
                end_date=config.end_date,
                equity_curve=[],
                trades=[],
            )

        # Initialize backtest engine
        engine = BacktestEngine(config.initial_capital)

        # Simple backtest: iterate through candles and simulate trades
        # This is a simplified version - in production, you would integrate
        # with the actual strategy runtime to get real trade decisions
        all_timestamps = set()
        for candles in all_candles.values():
            for candle in candles:
                all_timestamps.add(candle.ts)

        sorted_timestamps = sorted(all_timestamps)

        for ts in sorted_timestamps:
            # Get current prices for all symbols
            current_prices: Dict[str, float] = {}
            for symbol, candles in all_candles.items():
                # Find candle at or before this timestamp
                for candle in reversed(candles):
                    if candle.ts <= ts:
                        current_prices[symbol] = candle.close
                        break

            # Update equity curve
            timestamp = datetime.fromtimestamp(ts / 1000)
            engine.update_equity(current_prices, timestamp)

            # TODO: In production, call strategy runtime here to get trade decisions
            # For now, this is a placeholder that doesn't generate trades
            # You would integrate with the actual strategy decision logic

        # Calculate final metrics
        metrics = engine.calculate_metrics()

        result = BacktestResult(
            backtest_id=backtest_id,
            total_return=metrics["total_return"],
            total_return_pct=metrics["total_return_pct"],
            sharpe_ratio=metrics["sharpe_ratio"],
            max_drawdown=metrics["max_drawdown"],
            max_drawdown_pct=metrics["max_drawdown_pct"],
            win_rate=metrics["win_rate"],
            total_trades=len(engine.trades),
            start_date=config.start_date,
            end_date=config.end_date,
            equity_curve=engine.equity_curve,
            trades=engine.trades,
        )

        logger.info(
            f"Backtest {backtest_id} completed: "
            f"Return: {metrics['total_return_pct']:.2f}%, "
            f"Sharpe: {metrics['sharpe_ratio']:.2f}, "
            f"Trades: {len(engine.trades)}"
        )

        return result
