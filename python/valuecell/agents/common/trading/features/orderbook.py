"""
订单簿特征计算器 (Orderbook Feature Computer)

计算订单簿相关的特征，用于 AI 趋势预测和市场微观结构分析。
"""

from __future__ import annotations

from typing import Dict, List

from loguru import logger

from valuecell.agents.common.trading.constants import FEATURE_GROUP_BY_KEY
from valuecell.agents.common.trading.models import FeatureVector, InstrumentRef
from valuecell.utils.ts import get_current_timestamp_ms


class OrderbookFeatureComputer:
    """订单簿特征计算器"""
    
    def compute_obp(self, orderbook: dict) -> float:
        """
        计算订单簿压力指数 (Order Book Pressure Index)
        
        OBP = (买盘量 - 卖盘量) / (买盘量 + 卖盘量)
        
        Args:
            orderbook: 订单簿数据，格式: {'bids': [[price, amount], ...], 'asks': [[price, amount], ...]}
            
        Returns:
            OBP 值，范围 [-1, 1]
            - > 0: 买盘压力大（看涨）
            - < 0: 卖盘压力大（看跌）
            - ~0: 多空平衡
        """
        bids = orderbook.get('bids', [])
        asks = orderbook.get('asks', [])
        
        if not bids or not asks:
            return 0.0
        
        # 计算买盘和卖盘的总量
        buy_vol = sum(bid[1] for bid in bids)
        sell_vol = sum(ask[1] for ask in asks)
        
        if buy_vol + sell_vol == 0:
            return 0.0
        
        obp = (buy_vol - sell_vol) / (buy_vol + sell_vol)
        return obp
    
    def compute_features(
        self, 
        orderbook_snapshot: Dict[str, dict],
        exchange_id: str
    ) -> List[FeatureVector]:
        """
        计算所有 symbol 的订单簿特征
        
        Args:
            orderbook_snapshot: 订单簿快照，格式: {symbol: orderbook_data}
            exchange_id: 交易所ID
            
        Returns:
            特征向量列表
        """
        features = []
        ts = get_current_timestamp_ms()
        
        for symbol, orderbook in orderbook_snapshot.items():
            obp = self.compute_obp(orderbook)
            
            # 订单簿失衡度
            bids = orderbook.get('bids', [])
            asks = orderbook.get('asks', [])
            
            bid_depth = len(bids)
            ask_depth = len(asks)
            
            # 前3档价差（买卖价差）
            if bids and asks:
                spread = asks[0][0] - bids[0][0]
                mid_price = (asks[0][0] + bids[0][0]) / 2
                spread_pct = (spread / mid_price * 100) if mid_price > 0 else 0
            else:
                spread_pct = 0
            
            # 买卖盘总量（用于衡量流动性）
            buy_vol = sum(bid[1] for bid in bids)
            sell_vol = sum(ask[1] for ask in asks)
            total_vol = buy_vol + sell_vol
            
            fv = FeatureVector(
                ts=orderbook.get('timestamp', ts),
                instrument=InstrumentRef(symbol=symbol, exchange_id=exchange_id),
                values={
                    'orderbook.pressure': obp,  # 订单簿压力指数 [-1, 1]
                    'orderbook.bid_depth': bid_depth,  # 买盘深度
                    'orderbook.ask_depth': ask_depth,  # 卖盘深度
                    'orderbook.spread_pct': spread_pct,  # 买卖价差百分比
                    'orderbook.total_volume': total_vol,  # 总挂单量
                    'orderbook.buy_volume': buy_vol,  # 买盘总量
                    'orderbook.sell_volume': sell_vol,  # 卖盘总量
                },
                meta={
                    FEATURE_GROUP_BY_KEY: 'orderbook_snapshot',
                }
            )
            features.append(fv)
            
            logger.debug(
                f"Orderbook features for {symbol}: "
                f"OBP={obp:.3f}, spread={spread_pct:.3f}%, "
                f"depth={bid_depth}/{ask_depth}"
            )
        
        return features
