#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
智能参数优化器 (Smart Optimizer)
基于知识库的智能起点选择 + 参数搜索
"""
from typing import List, Dict, Optional
from loguru import logger

from .knowledge_base import StrategyKnowledgeBase, KnowledgeEntry
from .market_profiler import MarketProfile
from .config import (
    MICRO_TUNE_DELTA_RANGE,
    GRID_SEARCH_PARAMS,
    PARAM_BOUNDS,
    CURRENT_STRATEGY_CONFIG
)


class StrategyConfig:
    """策略配置"""
    
    def __init__(self, name: str, **params):
        self.name = name
        # 核心参数
        self.max_loss_per_trade = params.get('max_loss_per_trade', -7.5)
        self.tier1_tp = params.get('tier1_tp', 7.0)
        self.tier2_tp = params.get('tier2_tp', 10.0)
        self.tier3_tp = params.get('tier3_tp', 14.0)
        self.take_profit_pct = params.get('take_profit_pct', 14.0)
        self.stop_loss_pct = params.get('stop_loss_pct', -20.0)
        self.trailing_drawdown = params.get('trailing_drawdown', 1.8)
        self.min_profit_for_trailing = params.get('min_profit_for_trailing', 7.0)
        
        # 其他参数
        self.trailing_stop_enabled = params.get('trailing_stop_enabled', True)
        self.open_on_trend_only = params.get('open_on_trend_only', False)
        self.min_trend_score = params.get('min_trend_score', 20)
        self.max_add_times = params.get('max_add_times', 2)
        self.close_on_trend_reverse = params.get('close_on_trend_reverse', False)
    
    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            'name': self.name,
            'max_loss_per_trade': self.max_loss_per_trade,
            'tier1_tp': self.tier1_tp,
            'tier2_tp': self.tier2_tp,
            'tier3_tp': self.tier3_tp,
            'take_profit_pct': self.take_profit_pct,
            'stop_loss_pct': self.stop_loss_pct,
            'trailing_drawdown': self.trailing_drawdown,
            'min_profit_for_trailing': self.min_profit_for_trailing,
            'trailing_stop_enabled': self.trailing_stop_enabled,
            'open_on_trend_only': self.open_on_trend_only,
            'min_trend_score': self.min_trend_score,
            'max_add_times': self.max_add_times,
            'close_on_trend_reverse': self.close_on_trend_reverse
        }
    
    @ classmethod
    def from_dict(cls, data: Dict) -> 'StrategyConfig':
        """从字典创建"""
        name = data.pop('name', 'Strategy')
        return cls(name=name, **data)
    
    def validate(self) -> bool:
        """验证参数是否在合理范围内"""
        checks = []
        
        for param, (min_val, max_val) in PARAM_BOUNDS.items():
            value = getattr(self, param, None)
            if value is not None:
                if not (min_val <= value <= max_val):
                    logger.warning(
                        f"Parameter {param}={value} out of bounds [{min_val}, {max_val}]"
                    )
                    checks.append(False)
                else:
                    checks.append(True)
        
        return all(checks)


class SmartOptimizer:
    """智能参数优化器"""
    
    def __init__(self, knowledge_base: StrategyKnowledgeBase):
        self.kb = knowledge_base
    
    def generate_candidates(
        self,
        market_profile: MarketProfile,
        current_strategy: StrategyConfig,
        similar_entry: Optional[KnowledgeEntry] = None
    ) -> List[StrategyConfig]:
        """
        生成候选策略配置
        
        Args:
            market_profile: 当前市场状态
            current_strategy: 当前策略
            similar_entry: 相似市场条目（如果有）
        
        Returns:
            候选策略配置列表
        """
        if similar_entry:
            # 找到相似市场，小范围微调
            logger.info(f"📚 Using KB entry {similar_entry.id} as base")
            base_config = StrategyConfig.from_dict(similar_entry.optimal_strategy)
            candidates = self._micro_tune(base_config)
            logger.info(f"🔬 Generated {len(candidates)} micro-tuned candidates")
        else:
            # 全新市场，网格搜索
            logger.info("🆕 No similar market, performing grid search")
            base_config = current_strategy
            candidates = self._grid_search(base_config)
            logger.info(f"🔬 Generated {len(candidates)} grid search candidates")
        
        # 过滤无效配置
        valid_candidates = [c for c in candidates if c.validate()]
        logger.info(f"✅ {len(valid_candidates)}/{len(candidates)} candidates are valid")
        
        return valid_candidates
    
    def _micro_tune(self, base: StrategyConfig) -> List[StrategyConfig]:
        """
        微调：在基础配置周围±10%范围搜索
        
        生成5个候选配置
        """
        candidates = []
        
        for i, delta in enumerate(MICRO_TUNE_DELTA_RANGE):
            config = StrategyConfig(
                name=f"微调-{i+1} ({delta:+.0%})",
                max_loss_per_trade=base.max_loss_per_trade * (1 + delta),
                tier1_tp=base.tier1_tp * (1 + delta),
                tier2_tp=base.tier2_tp * (1 + delta),
                tier3_tp=base.tier3_tp * (1 + delta),
                take_profit_pct=base.take_profit_pct * (1 + delta),
                stop_loss_pct=base.stop_loss_pct,  # 不调整硬止损
                trailing_drawdown=base.trailing_drawdown * (1 + delta * 0.5),  # 小幅调整
                min_profit_for_trailing=base.min_profit_for_trailing * (1 + delta),
                trailing_stop_enabled=base.trailing_stop_enabled,
                open_on_trend_only=base.open_on_trend_only,
                min_trend_score=base.min_trend_score,
                max_add_times=base.max_add_times,
                close_on_trend_reverse=base.close_on_trend_reverse
            )
            candidates.append(config)
        
        return candidates
    
    def _grid_search(self, base: StrategyConfig) -> List[StrategyConfig]:
        """
        网格搜索：大范围参数组合
        
        生成所有参数组合，采样20-30个配置
        """
        import itertools
        import random
        
        # 参数组合空间
        param_combinations = list(itertools.product(
            GRID_SEARCH_PARAMS['max_loss_per_trade'],
            GRID_SEARCH_PARAMS['tier1_tp'],
            GRID_SEARCH_PARAMS['tier2_tp'],
            GRID_SEARCH_PARAMS['tier3_tp'],
            GRID_SEARCH_PARAMS['trailing_drawdown'],
            GRID_SEARCH_PARAMS['min_profit_for_trailing']
        ))
        
        # 随机采样30个组合（如果组合数>30）
        if len(param_combinations) > 30:
            sampled = random.sample(param_combinations, 30)
        else:
            sampled = param_combinations
        
        candidates = []
        for i, (max_loss, tier1, tier2, tier3, trailing, min_profit) in enumerate(sampled):
            # 确保tier顺序正确
            if not (tier1 < tier2 < tier3):
                continue
            
            config = StrategyConfig(
                name=f"搜索-{i+1}",
                max_loss_per_trade=max_loss,
                tier1_tp=tier1,
                tier2_tp=tier2,
                tier3_tp=tier3,
                take_profit_pct=tier3,  # 使用tier3作为全量止盈
                stop_loss_pct=base.stop_loss_pct,
                trailing_drawdown=trailing,
                min_profit_for_trailing=min_profit,
                trailing_stop_enabled=True,
                open_on_trend_only=base.open_on_trend_only,
                min_trend_score=base.min_trend_score,
                max_add_times=base.max_add_times,
                close_on_trend_reverse=base.close_on_trend_reverse
            )
            candidates.append(config)
        
        return candidates
    
    def optimize_for_regime(
        self, 
        market_regime: str,
        base: StrategyConfig
    ) -> StrategyConfig:
        """
        根据市场regime调整策略
        
        不同市场环境下的启发式优化
        """
        if market_regime == 'strong_trend':
            # 强趋势：追求利润最大化
            return StrategyConfig(
                name="强趋势优化",
                max_loss_per_trade=-8.0,  # 稍微放宽
                tier1_tp=8.0,
                tier2_tp=12.0,
                tier3_tp=16.0,
                take_profit_pct=16.0,
                stop_loss_pct=-20.0,
                trailing_drawdown=2.0,  # 放宽追踪
                min_profit_for_trailing=8.0,
                trailing_stop_enabled=True,
                open_on_trend_only=True,  # 只顺趋势开仓
                min_trend_score=30,
                max_add_times=3,
                close_on_trend_reverse=True
            )
        
        elif market_regime == 'ranging':
            # 震荡市：严格止损，快进快出
            return StrategyConfig(
                name="震荡市优化",
                max_loss_per_trade=-6.5,  # 严格止损
                tier1_tp=6.0,
                tier2_tp=9.0,
                tier3_tp=12.0,
                take_profit_pct=12.0,
                stop_loss_pct=-20.0,
                trailing_drawdown=1.5,  # 紧跟止损
                min_profit_for_trailing=6.0,
                trailing_stop_enabled=True,
                open_on_trend_only=False,
                min_trend_score=0,
                max_add_times=2,
                close_on_trend_reverse=False
            )
        
        else:  # weak_trend or high_risk
            # 保守策略
            return StrategyConfig(
                name="保守优化",
                max_loss_per_trade=-7.0,
                tier1_tp=7.0,
                tier2_tp=10.0,
                tier3_tp=14.0,
                take_profit_pct=14.0,
                stop_loss_pct=-20.0,
                trailing_drawdown=1.8,
                min_profit_for_trailing=7.0,
                trailing_stop_enabled=True,
                open_on_trend_only=False,
                min_trend_score=20,
                max_add_times=2,
                close_on_trend_reverse=False
            )
