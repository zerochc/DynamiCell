#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
市场状态量化器 (Market Profiler)
将市场状态量化为标准化指标向量
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from typing import List, Dict, Optional
import numpy as np
import hashlib
import json

from .config import TREND_RANGES, VOLATILITY_RANGES, RSI_RANGES


@dataclass
class MarketProfile:
    """市场状态画像"""
    
    # 时间范围
    period_start: datetime
    period_end: datetime
    
    # === 趋势特征 ===
    trend_score: float          # 趋势评分 (-100~100)
    trend_direction: str        # 'up'/'down'/'ranging'
    trend_strength: float       # ADX (0~100)
    trend_consistency: float    # 趋势一致性 (0~1)
    
    # === 波动率特征 ===
    volatility_atr_pct: float   # ATR百分比 (0~5%)
    volatility_level: str       # 'low'/'medium'/'high'
    price_range_pct: float      # 价格区间 (高低点差异%)
    
    # === 资金流向特征 ===
    funding_rate_avg: float     # 平均资金费率
    oi_change_pct: float        # OI变化百分比
    capital_flow_score: float   # 资金流向评分 (-100~100)
    
    # === 技术指标特征 ===
    rsi_avg: float              # 平均RSI (0~100)
    macd_histogram_avg: float   # 平均MACD柱
    ema_alignment: str          # EMA排列 'bullish'/'bearish'/'neutral'
    
    # === 交易行为特征 ===
    avg_trade_per_day: float    # 平均每日交易次数
    avg_holding_hours: float    # 平均持仓小时数
    win_rate: float             # 胜率
    
    # === 综合评分 ===
    market_regime: str          # 'strong_trend'/'weak_trend'/'ranging'/'high_risk'
    similarity_hash: str        # 用于快速匹配的哈希值
    
    def to_dict(self) -> Dict:
        """转换为字典"""
        d = asdict(self)
        d['period_start'] = self.period_start.isoformat()
        d['period_end'] = self.period_end.isoformat()
        return d
    
    @classmethod
    def from_dict(cls, data: Dict) -> MarketProfile:
        """从字典创建"""
        data['period_start'] = datetime.fromisoformat(data['period_start'])
        data['period_end'] = datetime.fromisoformat(data['period_end'])
        return cls(**data)


class MarketProfiler:
    """市场状态量化器"""
    
    def profile_market(
        self, 
        data: List[Dict], 
        trades: List[Dict]
    ) -> MarketProfile:
        """
        分析市场数据，生成市场状态画像
        
        Args:
            data: 价格和指标数据 [{time, price, trend_score, rsi, ...}, ...]
            trades: 交易记录 [{entry_time, exit_time, pnl_pct, ...}, ...]
        
        Returns:
            MarketProfile对象
        """
        if not data:
            raise ValueError("Market data is empty")
        
        # 1. 时间范围
        period_start = data[0]['time']
        period_end = data[-1]['time']
        
        # 2. 趋势特征
        trend_scores = [d.get('trend_score', 0) for d in data]
        trend_score_avg = np.mean(trend_scores)
        trend_consistency = self._calculate_trend_consistency(trend_scores)
        trend_direction = self._determine_trend_direction(trend_score_avg)
        
        # ADX (如果有)
        adx_values = [d.get('adx', 0) for d in data if 'adx' in d]
        trend_strength = np.mean(adx_values) if adx_values else abs(trend_score_avg) / 2
        
        # 3. 波动率特征
        prices = [d['price'] for d in data]
        atr_values = [d.get('atr', 0) for d in data if 'atr' in d]
        
        if atr_values and prices:
            avg_price = np.mean(prices)
            volatility_atr_pct = (np.mean(atr_values) / avg_price) * 100 if avg_price > 0 else 0
        else:
            # 估算波动率
            volatility_atr_pct = (np.std(prices) / np.mean(prices)) * 100 if prices else 0
        
        volatility_level = self._classify_volatility(volatility_atr_pct)
        price_range_pct = ((max(prices) - min(prices)) / min(prices)) * 100 if prices else 0
        
        # 4. 资金流向
        funding_rates = [d.get('funding_rate', 0) for d in data if 'funding_rate' in d]
        funding_rate_avg = np.mean(funding_rates) if funding_rates else 0
        
        oi_velocities = [d.get('oi_velocity', 0) for d in data if 'oi_velocity' in d]
        oi_change_pct = np.mean(oi_velocities) if oi_velocities else 0
        
        capital_flow_scores = [d.get('capital_flow_score', 0) for d in data if 'capital_flow_score' in d]
        capital_flow_score = np.mean(capital_flow_scores) if capital_flow_scores else 0
        
        # 5. 技术指标
        rsi_values = [d.get('rsi', 50) for d in data if 'rsi' in d]
        rsi_avg = np.mean(rsi_values) if rsi_values else 50.0
        
        macd_hists = [d.get('macd_histogram', 0) for d in data if 'macd_histogram' in d]
        macd_histogram_avg = np.mean(macd_hists) if macd_hists else 0
        
        ema_alignment = self._determine_ema_alignment(data)
        
        # 6. 交易行为统计
        if trades:
            period_days = (period_end - period_start).total_seconds() / 86400
            avg_trade_per_day = len(trades) / period_days if period_days > 0 else 0
            
            holding_durations = []
            win_count = 0
            for t in trades:
                if t.get('exit_time') and t.get('entry_time'):
                    duration = (t['exit_time'] - t['entry_time']).total_seconds() / 3600
                    holding_durations.append(duration)
                if t.get('pnl_pct', 0) > 0:
                    win_count += 1
            
            avg_holding_hours = np.mean(holding_durations) if holding_durations else 0
            win_rate = (win_count / len(trades)) * 100 if trades else 0
        else:
            avg_trade_per_day = 0
            avg_holding_hours = 0
            win_rate = 0
        
        # 7. 确定市场regime
        market_regime = self._determine_regime(
            trend_score_avg, volatility_atr_pct, trend_consistency
        )
        
        # 8. 生成相似度哈希
        similarity_hash = self._generate_hash(
            trend_score_avg, volatility_atr_pct, market_regime
        )
        
        return MarketProfile(
            period_start=period_start,
            period_end=period_end,
            trend_score=round(float(trend_score_avg), 2),
            trend_direction=trend_direction,
            trend_strength=round(float(trend_strength), 2),
            trend_consistency=round(float(trend_consistency), 3),
            volatility_atr_pct=round(float(volatility_atr_pct), 3),
            volatility_level=volatility_level,
            price_range_pct=round(float(price_range_pct), 2),
            funding_rate_avg=round(float(funding_rate_avg), 6),
            oi_change_pct=round(float(oi_change_pct), 2),
            capital_flow_score=round(float(capital_flow_score), 2),
            rsi_avg=round(float(rsi_avg), 1),
            macd_histogram_avg=round(float(macd_histogram_avg), 4),
            ema_alignment=ema_alignment,
            avg_trade_per_day=round(float(avg_trade_per_day), 2),
            avg_holding_hours=round(float(avg_holding_hours), 2),
            win_rate=round(float(win_rate), 1),
            market_regime=market_regime,
            similarity_hash=similarity_hash
        )
    
    def _calculate_trend_consistency(self, trend_scores: List[float]) -> float:
        """计算趋势一致性 (0~1)"""
        if len(trend_scores) < 2:
            return 0.0
        
        # 计算趋势方向的一致性
        positive_count = sum(1 for s in trend_scores if s > 20)
        negative_count = sum(1 for s in trend_scores if s < -20)
        
        max_count = max(positive_count, negative_count)
        consistency = max_count / len(trend_scores)
        
        return consistency
    
    def _determine_trend_direction(self, trend_score: float) -> str:
        """确定趋势方向"""
        if trend_score > 20:
            return 'up'
        elif trend_score < -20:
            return 'down'
        else:
            return 'ranging'
    
    def _classify_volatility(self, atr_pct: float) -> str:
        """分类波动率"""
        for level, (low, high) in VOLATILITY_RANGES.items():
            if low <= atr_pct < high:
                return level
        return 'high'
    
    def _determine_ema_alignment(self, data: List[Dict]) -> str:
        """确定EMA排列"""
        # 统计多头/空头排列的次数
        bullish_count = 0
        bearish_count = 0
        
        for d in data:
            ema12 = d.get('ema_12')
            ema26 = d.get('ema_26')
            ema50 = d.get('ema_50')
            
            if all(v is not None for v in [ema12, ema26, ema50]):
                if ema12 > ema26 > ema50:
                    bullish_count += 1
                elif ema12 < ema26 < ema50:
                    bearish_count += 1
        
        total = bullish_count + bearish_count
        if total == 0:
            return 'neutral'
        
        if bullish_count / total > 0.6:
            return 'bullish'
        elif bearish_count / total > 0.6:
            return 'bearish'
        else:
            return 'neutral'
    
    def _determine_regime(
        self, 
        trend_score: float, 
        volatility_atr_pct: float,
        trend_consistency: float
    ) -> str:
        """确定市场regime"""
        # 高波动率 = 高风险
        if volatility_atr_pct > 3.0:
            return 'high_risk'
        
        # 强趋势
        if abs(trend_score) > 50 and trend_consistency > 0.7:
            return 'strong_trend'
        
        # 弱趋势
        if abs(trend_score) > 20:
            return 'weak_trend'
        
        # 震荡
        return 'ranging'
    
    def _generate_hash(
        self, 
        trend_score: float, 
        volatility: float, 
        regime: str
    ) -> str:
        """生成相似度哈希"""
        # 简化特征用于快速匹配
        features = f"{int(trend_score/10)*10}_{volatility:.1f}_{regime}"
        return hashlib.md5(features.encode()).hexdigest()[:8]
