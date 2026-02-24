#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
策略知识库 (Strategy Knowledge Base)
存储和检索市场模式→最优策略映射
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from typing import List, Optional, Dict
import json
import os
import numpy as np
from loguru import logger

from .market_profiler import MarketProfile
from .config import KNOWLEDGE_BASE_PATH, SIMILARITY_THRESHOLD, SIMILARITY_WEIGHTS


@dataclass
class KnowledgeEntry:
    """知识条目"""
    
    id: str
    created_at: datetime
    market_profile: MarketProfile
    optimal_strategy: Dict  # 策略配置
    performance_metrics: Dict  # 性能指标
    confidence_score: float  # 置信度 (0~1)
    usage_count: int  # 使用次数
    last_used: Optional[datetime] = None
    
    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            'id': self.id,
            'created_at': self.created_at.isoformat(),
            'market_profile': self.market_profile.to_dict(),
            'optimal_strategy':self.optimal_strategy,
            'performance_metrics': self.performance_metrics,
            'confidence_score': self.confidence_score,
            'usage_count': self.usage_count,
            'last_used': self.last_used.isoformat() if self.last_used else None
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> KnowledgeEntry:
        """从字典创建"""
        return cls(
            id=data['id'],
            created_at=datetime.fromisoformat(data['created_at']),
            market_profile=MarketProfile.from_dict(data['market_profile']),
            optimal_strategy=data['optimal_strategy'],
            performance_metrics=data['performance_metrics'],
            confidence_score=data['confidence_score'],
            usage_count=data['usage_count'],
            last_used=datetime.fromisoformat(data['last_used']) if data.get('last_used') else None
        )


class StrategyKnowledgeBase:
    """策略知识库"""
    
    def __init__(self, db_path: str = None):
        self.db_path = db_path or KNOWLEDGE_BASE_PATH
        self.entries: List[KnowledgeEntry] = []
        self.load()
    
    def load(self):
        """加载知识库"""
        if os.path.exists(self.db_path):
            try:
                with open(self.db_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.entries = [KnowledgeEntry.from_dict(e) for e in data.get('entries', [])]
                logger.info(f"📚 Loaded {len(self.entries)} knowledge entries")
            except Exception as e:
                logger.error(f"Failed to load knowledge base: {e}")
                self.entries = []
        else:
            logger.info("Knowledge base not found, creating new one")
            self.entries = []
    
    def save(self):
        """保存知识库"""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
        data = {
            'entries': [e.to_dict() for e in self.entries],
            'last_updated': datetime.now().isoformat(),
            'total_entries': len(self.entries)
        }
        
        with open(self.db_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"💾 Saved knowledge base: {len(self.entries)} entries")
    
    def find_similar_market(
        self, 
        current_profile: MarketProfile, 
        threshold: float = None
    ) -> Optional[KnowledgeEntry]:
        """
        查找相似市场环境
        
        Returns:
            最相似的知识条目，如果相似度<threshold则返回None
        """
        if not self.entries:
            return None
        
        threshold = threshold or SIMILARITY_THRESHOLD
        best_match = None
        best_similarity = 0
        
        for entry in self.entries:
            similarity = self.calculate_similarity(
                current_profile, 
                entry.market_profile
            )
            
            if similarity > best_similarity:
                best_similarity = similarity
                best_match = entry
        
        if best_similarity >= threshold:
            logger.info(
                f"📚 Found similar market: {best_match.id} "
                f"(similarity={best_similarity:.2f}, "
                f"PF={best_match.performance_metrics.get('profit_factor', 0):.2f})"
            )
            # 更新使用记录
            best_match.usage_count += 1
            best_match.last_used = datetime.now()
            return best_match
        
        logger.info(f"🆕 No similar market found (best={best_similarity:.2f} < {threshold})")
        return None
    
    def calculate_similarity(
        self, 
        profile1: MarketProfile, 
        profile2: MarketProfile
    ) -> float:
        """
        计算市场相似度 (0~1)
        
        使用加权欧氏距离 + 分类一致性
        """
        # 1. 数值特征归一化距离
        numerical_features = {
            'trend_score': 100,  # 归一化范围
            'trend_strength': 100,
            'volatility_atr_pct': 5,
            'price_range_pct': 50,
            'capital_flow_score': 100,
            'rsi_avg': 100,
            'funding_rate_avg': 0.005
        }
        
        distance = 0
        for feature, norm_range in numerical_features.items():
            weight = SIMILARITY_WEIGHTS.get(feature, 0.1)
            val1 = getattr(profile1, feature, 0) / norm_range
            val2 = getattr(profile2, feature, 0) / norm_range
            distance += weight * (val1 - val2) ** 2
        
        numerical_similarity = max(0, 1 - np.sqrt(distance))
        
        # 2. 分类特征一致性
        categorical_match = 0
        if profile1.trend_direction == profile2.trend_direction:
            categorical_match += 0.4
        if profile1.volatility_level == profile2.volatility_level:
            categorical_match += 0.3
        if profile1.market_regime == profile2.market_regime:
            categorical_match += 0.3
        
        # 3. 综合相似度
        similarity = numerical_similarity * 0.7 + categorical_match * 0.3
        
        return float(similarity)
    
    def add_or_update(
        self, 
        profile: MarketProfile, 
        strategy: Dict, 
        performance: Dict
    ):
        """
        添加或更新知识条目
        
        如果已有非常相似的条目（>0.90），则更新；否则新增
        """
        # 查找是否已有非常相似的条目
        existing = self.find_similar_market(profile, threshold=0.90)
        
        if existing:
            # 更新：如果新策略表现更好
            old_pf = existing.performance_metrics.get('profit_factor', 0)
            new_pf = performance.get('profit_factor', 0)
            
            if new_pf > old_pf:
                logger.info(
                    f"📈 Updating KB entry {existing.id}: "
                    f"PF {old_pf:.2f} → {new_pf:.2f}"
                )
                existing.optimal_strategy = strategy
                existing.performance_metrics = performance
                existing.usage_count += 1
                existing.confidence_score = min(1.0, existing.confidence_score + 0.05)
                existing.last_used = datetime.now()
            else:
                logger.info(
                    f"Keeping existing strategy (PF {old_pf:.2f} >= {new_pf:.2f})"
                )
        else:
            # 新增
            new_entry = KnowledgeEntry(
                id=f"kb_{datetime.now().strftime('%Y%m%d%H%M%S')}",
                created_at=datetime.now(),
                market_profile=profile,
                optimal_strategy=strategy,
                performance_metrics=performance,
                confidence_score=0.7,  # 初始置信度
                usage_count=1,
                last_used=datetime.now()
            )
            self.entries.append(new_entry)
            logger.info(
                f"✨ Added new KB entry: {new_entry.id} "
                f"(PF={performance.get('profit_factor', 0):.2f})"
            )
        
        self.save()
    
    def get_entry(self, entry_id: str) -> Optional[KnowledgeEntry]:
        """获取指定条目"""
        for entry in self.entries:
            if entry.id == entry_id:
                return entry
        return None
    
    def delete_entry(self, entry_id: str) -> bool:
        """删除指定条目"""
        for i, entry in enumerate(self.entries):
            if entry.id == entry_id:
                del self.entries[i]
                self.save()
                logger.info(f"🗑️ Deleted KB entry: {entry_id}")
                return True
        return False
    
    def get_stats(self) -> Dict:
        """获取知识库统计信息"""
        if not self.entries:
            return {'total_entries': 0}
        
        return {
            'total_entries': len(self.entries),
            'avg_confidence': np.mean([e.confidence_score for e in self.entries]),
            'avg_profit_factor': np.mean([
                e.performance_metrics.get('profit_factor', 0) for e in self.entries
            ]),
            'most_used': max(self.entries, key=lambda e: e.usage_count).id,
            'regimes': {
                regime: len([e for e in self.entries if e.market_profile.market_regime == regime])
                for regime in set(e.market_profile.market_regime for e in self.entries)
            }
        }
