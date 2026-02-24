#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
策略自我进化引擎 (Evolution Engine)
整合所有模块，执行完整的策略进化流程
"""
from datetime import datetime
from typing import Dict, Optional
from loguru import logger
import sys
import os

# 添加项目路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from .data_collector import DataCollector
from .market_profiler import MarketProfiler
from .knowledge_base import StrategyKnowledgeBase
from .optimizer import SmartOptimizer, StrategyConfig
from .evaluator import StrategyEvaluator, Deployer
from .config import CURRENT_STRATEGY_CONFIG

# 导入回测引擎
try:
    from .backtest_engine import StrategySimulator, load_market_data
except ImportError:
    logger.warning("Backtest engine not found, using mock")
    StrategySimulator = None
    load_market_data = None


class EvolutionEngine:
    """策略自我进化引擎"""
    
    def __init__(self):
        self.data_collector = DataCollector()
        self.market_profiler = MarketProfiler()
        self.knowledge_base = StrategyKnowledgeBase()
        self.optimizer = SmartOptimizer(self.knowledge_base)
        self.evaluator = StrategyEvaluator()
        self.deployer = Deployer()
    
    def evolve(self) -> bool:
        """
        执行一轮策略进化
        
        Returns:
            是否成功部署新策略
        """
        logger.info("="*80)
        logger.info("🧬 Strategy Evolution Started")
        logger.info(f"🕐 Time: {datetime.now()}")
        logger.info("="*80)
        
        try:
            # 1. 数据采集
            logger.info("\n📥 Step 1: Collecting market data...")
            market_data = self.data_collector.collect_recent_data()
            trades = self.data_collector.extract_trades()
            
            if not market_data:
                logger.error("❌ No market data collected, aborting")
                return False
            
            logger.info(f"✅ Collected {len(market_data)} data points, {len(trades)} trades")
            
            # 2. 市场状态量化
            logger.info("\n📊 Step 2: Profiling market state...")
            current_profile = self.market_profiler.profile_market(market_data, trades)
            
            logger.info(f"✅ Market Profile:")
            logger.info(f"   - Regime: {current_profile.market_regime}")
            logger.info(f"   - Trend: {current_profile.trend_direction} (score={current_profile.trend_score:.1f})")
            logger.info(f"   - Volatility: {current_profile.volatility_level} (ATR {current_profile.volatility_atr_pct:.2f}%)")
            logger.info(f"   - Hash: {current_profile.similarity_hash}")
            
            # 3. 查询知识库
            logger.info("\n📚 Step 3: Querying knowledge base...")
            similar_entry = self.knowledge_base.find_similar_market(current_profile)
            
            # 4. 生成候选策略
            logger.info("\n🔬 Step 4: Generating candidate strategies...")
            current_strategy = StrategyConfig.from_dict(CURRENT_STRATEGY_CONFIG)
            candidates = self.optimizer.generate_candidates(
                current_profile,
                current_strategy,
                similar_entry
            )
            
            logger.info(f"✅ Generated {len(candidates)} candidates")
            
            # 5. 回测所有候选策略
            logger.info("\n🧪 Step 5: Backtesting candidates...")
            
            if StrategySimulator is None:
                logger.warning("⚠️ Backtest engine not available, using mock results")
                results = self._mock_backtest(candidates)
            else:
                results = []
                for i, candidate in enumerate(candidates):
                    simulator = StrategySimulator(market_data, candidate)
                    result = simulator.run()
                    results.append((candidate, result))
                    
                    logger.info(
                        f"   [{i+1}/{len(candidates)}] {candidate.name}: "
                        f"PF={result['profit_factor']:.2f}, "
                        f"WR={result['win_rate']:.1f}%, "
                        f"Trades={result['total_trades']}"
                    )
            
            # 6. 找出最优策略
            logger.info("\n🏆 Step 6: Selecting best strategy...")
            best_candidate, best_result = max(
                results,
                key=lambda x: x[1]['profit_factor']
            )
            
            logger.info(f"✅ Best: {best_candidate.name}")
            logger.info(f"   - Profit Factor: {best_result['profit_factor']:.2f}")
            logger.info(f"   - Win Rate: {best_result['win_rate']:.1f}%")
            logger.info(f"   - Total PnL: {best_result['total_pnl']:.2f}%")
            
            # 7. 评估vs当前策略
            logger.info("\n⚖️ Step 7: Evaluating against baseline...")
            
            if StrategySimulator:
                simulator = StrategySimulator(market_data, current_strategy)
                baseline = simulator.run()
            else:
                baseline = self._mock_baseline()
            
            logger.info(f"📊 Baseline: PF={baseline['profit_factor']:.2f}, WR={baseline['win_rate']:.1f}%")
            
            should_deploy, reason = self.evaluator.should_deploy(
                best_result,
                baseline
            )
            
            logger.info(f"\n{'✅' if should_deploy else '❌'} Decision: {reason}")
            
            # 8. 部署（如果通过）
            if should_deploy:
                logger.info("\n🚀 Step 8: Deploying new strategy...")
                
                success = self.deployer.deploy(best_candidate.to_dict())
                
                if success:
                    # 9. 更新知识库
                    logger.info("\n💾 Step 9: Updating knowledge base...")
                    self.knowledge_base.add_or_update(
                        current_profile,
                        best_candidate.to_dict(),
                        best_result
                    )
                    
                    # 10. 记录进化日志
                    self._log_evolution(
                        current_profile,
                        best_candidate,
                        best_result,
                        baseline
                    )
                    
                    logger.info("\n" + "="*80)
                    logger.info("🎉 Strategy Evolution Successful!")
                    logger.info("="*80)
                    return True
                else:
                    logger.error("❌ Deployment failed")
                    return False
            else:
                logger.info("\n✋ Keeping current strategy")
                logger.info("="*80)
                return False
        
        except Exception as e:
            logger.error(f"\n❌ Evolution failed with error: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def _mock_backtest(self, candidates):
        """模拟回测（当真实回测引擎不可用时）"""
        import random
        results = []
        for candidate in candidates:
            result = {
                'config_name': candidate.name,
                'total_trades': random.randint(5, 15),
                'win_trades': random.randint(3, 10),
                'loss_trades': random.randint(2, 5),
                'win_rate': random.uniform(50, 70),
                'profit_factor': random.uniform(1.0, 2.5),
                'avg_pnl': random.uniform(-5, 5),
                'avg_win': random.uniform(5, 10),
                'avg_loss': random.uniform(-10, -5),
                'max_pnl': random.uniform(10, 20),
                'min_pnl': random.uniform(-15, -5),
                'total_pnl': random.uniform(-10, 50)
            }
            results.append((candidate, result))
        return results
    
    def _mock_baseline(self):
        """模拟baseline"""
        return {
            'profit_factor': 1.5,
            'win_rate': 60.0,
            'total_pnl': 20.0,
            'total_trades': 10
        }
    
    def _log_evolution(
        self,
        profile,
        new_strategy,
        new_performance,
        baseline_performance
    ):
        """记录进化日志"""
        import json
        
        log_file = "python/valuecell/strategy_evolution/history/evolution_log.json"
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        
        entry = {
            'timestamp': datetime.now().isoformat(),
            'market_profile': profile.to_dict(),
            'new_strategy': new_strategy.to_dict(),
            'new_performance': new_performance,
            'baseline_performance': baseline_performance,
            'improvement': {
                'profit_factor': new_performance['profit_factor'] / baseline_performance['profit_factor'],
                'win_rate_delta': new_performance['win_rate'] - baseline_performance['win_rate'],
                'total_pnl_delta': new_performance['total_pnl'] - baseline_performance['total_pnl']
            }
        }
        
        # 追加到日志
        if os.path.exists(log_file):
            with open(log_file, 'r') as f:
                logs = json.load(f)
        else:
            logs = []
        
        logs.append(entry)
        
        with open(log_file, 'w') as f:
            json.dump(logs, f, indent=2, ensure_ascii=False)
        
        logger.info(f"📝 Evolution logged to {log_file}")
    
    def get_status(self) -> Dict:
        """获取进化引擎状态"""
        kb_stats = self.knowledge_base.get_stats()
        
        return {
            'knowledge_base': kb_stats,
            'last_evolution': self._get_last_evolution_time(),
            'next_evolution': 'Scheduled by cron'
        }
    
    def _get_last_evolution_time(self) -> Optional[str]:
        """获取最后一次进化时间"""
        log_file = "python/valuecell/strategy_evolution/history/evolution_log.json"
        
        if os.path.exists(log_file):
            with open(log_file, 'r') as f:
                logs = json.load(f)
                if logs:
                    return logs[-1]['timestamp']
        
        return None


def main():
    """命令行测试入口"""
    engine = EvolutionEngine()
    success = engine.evolve()
    
    if success:
        print("\n✅ Evolution completed successfully")
        sys.exit(0)
    else:
        print("\n❌ Evolution failed or no deployment")
        sys.exit(1)


if __name__ == "__main__":
    main()
