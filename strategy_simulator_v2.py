#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
完整策略模拟回测引擎 v2.0
真正模拟策略决策，而非replay历史交易
目标：找到盈亏比 >= 2.0 的策略配置
"""
import re
import json
from datetime import datetime
from collections import defaultdict
from dataclasses import dataclass
from typing import List, Dict, Optional
import statistics

LOG_FILE = r"D:\code\DynamiCell\python\valuecell\logs\server.log"
START_TIME = datetime(2026, 2, 4, 7, 52, 0)
END_TIME = datetime(2026, 2, 5, 5, 0, 0)

@dataclass
class StrategyConfig:
    """策略配置"""
    name: str
    # 开仓参数
    open_on_trend_only: bool = False  # 是否只在趋势中开仓
    min_trend_score: float = 20.0     # 最小趋势分数
    # 止盈参数
    take_profit_pct: float = 15.0
    tier1_tp: float = 8.0
    tier2_tp: float = 12.0
    tier3_tp: float = 16.0
    # 止损参数  
    stop_loss_pct: float = -20.0
    max_loss_per_trade: float = -10.0  # 单笔最大亏损
    # 追踪止损
    trailing_stop_enabled: bool = True
    trailing_drawdown: float = 2.0
    min_profit_for_trailing: float = 8.0  # 最小盈利后才启用追踪
    # 加仓控制
    max_add_times: int = 3
    add_threshold_pct: float = -3.0  # 亏损多少加仓
    # 趋势跟随
    close_on_trend_reverse: bool = False  # 趋势反转时平仓
    
class Position:
    """持仓"""
    def __init__(self, entry_price: float, qty: float, entry_time: datetime):
        self.entry_price = entry_price
        self.qty = qty
        self.entry_time = entry_time
        self.add_count = 0
        self.peak_pnl = 0.0
        
    def add_position(self, price: float, add_qty: float):
        """加仓"""
        total_value = self.entry_price * self.qty + price * add_qty
        self.qty += add_qty
        self.entry_price = total_value / self.qty
        self.add_count += 1
    
    def calc_pnl(self, current_price: float, leverage: float = 10.0) -> float:
        """计算盈亏%"""
        direction = 1 if self.qty > 0 else -1
        price_move = (current_price - self.entry_price) / self.entry_price * 100
        return price_move * leverage * direction

class Trade:
    """已完成交易"""
    def __init__(self, entry_time, exit_time, entry_price, exit_price, 
                 pnl_pct, exit_reason, add_count=0):
        self.entry_time = entry_time
        self.exit_time = exit_time
        self.entry_price = entry_price
        self.exit_price = exit_price
        self.pnl_pct = pnl_pct
        self.exit_reason = exit_reason
        self.add_count = add_count

class StrategySimulator:
    """策略模拟器"""
    
    def __init__(self, market_data: List[Dict], config: StrategyConfig):
        self.data = market_data
        self.config = config
        self.position: Optional[Position] = None
        self.trades: List[Trade] = []
        self.leverage = 10.0
        
    def run(self):
        """运行模拟"""
        print(f"\n{'='*70}")
        print(f"策略: {self.config.name}")
        print(f"{'='*70}")
        
        for i, tick in enumerate(self.data):
            current_time = tick['time']
            current_price = tick['price']
            trend_score = tick.get('trend_score', 0)
            regime = tick.get('regime', 'ranging')
            
            # 有持仓时检查平仓条件
            if self.position:
                exit_reason = self._check_exit(current_price, trend_score, regime)
                if exit_reason:
                    self._close_position(current_price, current_time, exit_reason)
                    continue
                
                # 检查加仓条件
                if self._should_add_position(current_price):
                    self._add_position(current_price)
            
            # 无持仓时检查开仓条件
            else:
                if self._should_open_position(current_price, trend_score, regime, i):
                    self._open_position(current_price, current_time, regime)
        
        # 计算并返回结果
        return self._calculate_metrics()
    
    def _should_open_position(self, price, trend_score, regime, index) -> bool:
        """判断是否开仓"""
        # 策略1：只在趋势中开仓
        if self.config.open_on_trend_only:
            if abs(trend_score) < self.config.min_trend_score:
                return False
        
        # 需要价格波动触发（简化：每隔一定周期检查）
        if index % 30 == 0:  # 约30分钟检查一次
            return True
        
        return False
    
    def _should_add_position(self, current_price) -> bool:
        """判断是否加仓"""
        if not self.position:
            return False
        
        if self.position.add_count >= self.config.max_add_times:
            return False
        
        pnl = self.position.calc_pnl(current_price, self.leverage)
        if pnl <= self.config.add_threshold_pct:
            return True
        
        return False
    
    def _check_exit(self, price, trend_score, regime) -> Optional[str]:
        """检查平仓条件"""
        if not self.position:
            return None
        
        pnl = self.position.calc_pnl(price, self.leverage)
        
        # 更新峰值
        if pnl > self.position.peak_pnl:
            self.position.peak_pnl = pnl
        
        # 1. 硬止损
        if pnl <= self.config.stop_loss_pct:
            return 'hard_stop_loss'
        
        # 2. 单笔最大亏损保护
        if pnl <= self.config.max_loss_per_trade:
            return 'max_loss_protection'
        
        # 3. 分层止盈
        if pnl >= self.config.take_profit_pct:
            return 'full_take_profit'
        
        if pnl >= self.config.tier3_tp:
            return 'tier3_take_profit'
        
        if pnl >= self.config.tier2_tp:
            return 'tier2_take_profit'
        
        if pnl >= self.config.tier1_tp:
            return 'tier1_take_profit'
        
        # 4. 追踪止损
        if self.config.trailing_stop_enabled:
            if self.position.peak_pnl >= self.config.min_profit_for_trailing:
                drawdown = self.position.peak_pnl - pnl
                if drawdown >= self.config.trailing_drawdown:
                    return 'trailing_stop'
        
        # 5. 趋势反转平仓
        if self.config.close_on_trend_reverse:
            # 多头持仓遇到下跌趋势
            if self.position.qty > 0 and regime == 'trending_down':
                return 'trend_reverse'
            # 空头持仓遇到上涨趋势  
            if self.position.qty < 0 and regime == 'trending_up':
                return 'trend_reverse'
        
        return None
    
    def _open_position(self, price, time, regime):
        """开仓"""
        # 根据regime决定方向
        if regime == 'trending_up':
            qty = 1.0  # 做多
        elif regime == 'trending_down':
            qty = -1.0  # 做空
        else:
            qty = 1.0  # 震荡市默认做多
        
        self.position = Position(price, qty, time)
    
    def _add_position(self, price):
        """加仓"""
        if not self.position:
            return
        
        add_qty = abs(self.position.qty) * 0.5  # 加仓50%
        if self.position.qty > 0:
            self.position.add_position(price, add_qty)
        else:
            self.position.add_position(price, -add_qty)
    
    def _close_position(self, price, time, reason):
        """平仓"""
        if not self.position:
            return
        
        pnl = self.position.calc_pnl(price, self.leverage)
        
        trade = Trade(
            entry_time=self.position.entry_time,
            exit_time=time,
            entry_price=self.position.entry_price,
            exit_price=price,
            pnl_pct=pnl,
            exit_reason=reason,
            add_count=self.position.add_count
        )
        
        self.trades.append(trade)
        self.position = None
    
    def _calculate_metrics(self) -> Dict:
        """计算指标"""
        if not self.trades:
            return {
                'config_name': self.config.name,
                'total_trades': 0,
                'win_trades': 0,
                'loss_trades': 0,
                'win_rate': 0,
                'profit_factor': 0,
                'avg_pnl': 0,
                'avg_win': 0,  # 修复：添加
                'avg_loss': 0,  # 修复：添加
                'max_pnl': 0,
                'min_pnl': 0,
                'total_pnl': 0
            }
        
        pnls = [t.pnl_pct for t in self.trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        
        total_profit = sum(wins)
        total_loss = abs(sum(losses))
        profit_factor = (total_profit / total_loss) if total_loss > 0 else float('inf')
        
        return {
            'config_name': self.config.name,
            'total_trades': len(self.trades),
            'win_trades': len(wins),
            'loss_trades': len(losses),
            'win_rate': len(wins) / len(self.trades) * 100,
            'profit_factor': profit_factor,
            'avg_pnl': sum(pnls) / len(pnls),
            'avg_win': sum(wins) / len(wins) if wins else 0,
            'avg_loss': sum(losses) / len(losses) if losses else 0,
            'max_pnl': max(pnls),
            'min_pnl': min(pnls),
            'total_pnl': sum(pnls)
        }

def load_market_data() -> List[Dict]:
    """从日志加载市场数据"""
    print("加载市场数据...")
    data = []
    
    with open(LOG_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            ts_match = re.match(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
            if not ts_match:
                continue
            
            ts = datetime.strptime(ts_match.group(1), '%Y-%m-%d %H:%M:%S')
            if ts < START_TIME or ts > END_TIME:
                continue
            
            # 提取价格
            price_match = re.search(r'mark_px=([\d\.]+)', line)
            if not price_match:
                continue
            
            # 提取趋势数据
            trend_score = 0
            regime = 'ranging'
            if 'TrendAnalyzer:' in line:
                score_match = re.search(r'smoothed=([\-\d\.]+)', line)
                regime_match = re.search(r'regime=(\w+)', line)
                if score_match:
                    trend_score = float(score_match.group(1))
                if regime_match:
                    regime = regime_match.group(1)
            
            data.append({
                'time': ts,
                'price': float(price_match.group(1)),
                'trend_score': trend_score,
                'regime': regime
            })
    
    # 填充趋势数据（用前一个值）
    last_trend = 0
    last_regime = 'ranging'
    for i, tick in enumerate(data):
        if tick['trend_score'] != 0:
            last_trend = tick['trend_score']
            last_regime = tick['regime']
        else:
            data[i]['trend_score'] = last_trend
            data[i]['regime'] = last_regime
    
    print(f"加载完成: {len(data)} 个数据点")
    return data

def main():
    """主函数"""
    print("\n" + "="*80)
    print(" "*25 + "策略优化 v2.0 - 寻找盈亏比2+方案")
    print("="*80 + "\n")
    
    # 加载数据
    data = load_market_data()
    
    # 定义多种策略配置
    configs = [
        # 基准：当前策略
        StrategyConfig(
            name="基准策略",
            take_profit_pct=15.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-20.0,
            trailing_drawdown=1.5,
            min_profit_for_trailing=5.0
        ),
        
        # 策略1：严格止损，早期止盈
        StrategyConfig(
            name="策略1-严格止损",
            take_profit_pct=12.0,
            tier1_tp=6.0,
            tier2_tp=9.0,
            tier3_tp=12.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-8.0,  # 严格！
            trailing_drawdown=1.5,
            min_profit_for_trailing=6.0
        ),
        
        # 策略2：让利润奔跑
        StrategyConfig(
            name="策略2-利润奔跑",
            take_profit_pct=25.0,
            tier1_tp=10.0,
            tier2_tp=15.0,
            tier3_tp=20.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-12.0,
            trailing_drawdown=3.0,  # 更大容忍
            min_profit_for_trailing=10.0  # 更高门槛
        ),
        
        # 策略3：只做趋势
        StrategyConfig(
            name="策略3-纯趋势",
            open_on_trend_only=True,
            min_trend_score=25.0,
            take_profit_pct=20.0,
            tier1_tp=8.0,
            tier2_tp=12.0,
            tier3_tp=16.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-10.0,
            trailing_drawdown=2.5,
            min_profit_for_trailing=8.0,
            close_on_trend_reverse=True  # 趋势反转平仓
        ),
        
        # 策略4：快进快出
        StrategyConfig(
            name="策略4-快进快出",
            take_profit_pct=8.0,
            tier1_tp=4.0,
            tier2_tp=6.0,
            tier3_tp=8.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-6.0,  # 严格止损
            trailing_drawdown=1.0,  # 紧跟
            min_profit_for_trailing=4.0,
            max_add_times=1  # 少加仓
        ),
        
        # 策略5：组合最优
        StrategyConfig(
            name="策略5-组合优化",
            open_on_trend_only=True,
            min_trend_score=20.0,
            take_profit_pct=20.0,
            tier1_tp=10.0,
            tier2_tp=15.0,
            tier3_tp=20.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-10.0,
            trailing_drawdown=2.5,
            min_profit_for_trailing=10.0,
            close_on_trend_reverse=True,
            max_add_times=2
        ),
        
        # 策略6：极致严格止损
        StrategyConfig(
            name="策略6-极致止损",
            take_profit_pct=15.0,
            tier1_tp=8.0,
            tier2_tp=12.0,
            tier3_tp=15.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-7.0,  # 极致严格！
            trailing_drawdown=2.0,
            min_profit_for_trailing=8.0,
            max_add_times=1  # 少加仓
        ),
        
        # 策略7：高盈亏比优化
        StrategyConfig(
            name="策略7-高盈亏比",
            take_profit_pct=18.0,
            tier1_tp=9.0,
            tier2_tp=13.0,
            tier3_tp=18.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-8.5,  # 严格控制亏损
            trailing_drawdown=2.2,
            min_profit_for_trailing=9.0,
            max_add_times=2
        ),
        
        # 策略9：趋势+严格止损
        StrategyConfig(
            name="策略9-趋势严控",
            open_on_trend_only=True,
            min_trend_score=18.0,
            take_profit_pct=16.0,
            tier1_tp=8.0,
            tier2_tp=12.0,
            tier3_tp=16.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-8.0,
            trailing_drawdown=2.0,
            min_profit_for_trailing=8.0,
            close_on_trend_reverse=True,
            max_add_times=2
        ),
    ]
    
    # 运行所有配置
    results = []
    for config in configs:
        simulator = StrategySimulator(data, config)
        result = simulator.run()
        results.append(result)
        
        # 打印结果
        print(f"\n📊 {result['config_name']}")
        print(f"  总交易: {result['total_trades']}")
        print(f"  胜率: {result['win_rate']:.1f}%")
        print(f"  盈亏比: {result['profit_factor']:.2f}")
        print(f"  平均盈利: {result['avg_win']:.2f}%")
        print(f"  平均亏损: {result['avg_loss']:.2f}%")
        print(f"  总盈亏: {result['total_pnl']:.2f}%")
    
    # 对比报告
    print("\n" + "="*80)
    print("策略对比报告")
    print("="*80)
    print(f"\n{'策略':<20} {'交易数':<8} {'胜率':<10} {'盈亏比':<10} {'平均盈亏':<12} {'总盈亏':<10}")
    print("-" * 80)
    
    best_pf = None
    best_result = None
    
    for r in results:
        print(f"{r['config_name']:<20} {r['total_trades']:<8} "
              f"{r['win_rate']:>8.1f}% {r['profit_factor']:>8.2f} "
              f"{r['avg_pnl']:>10.2f}% {r['total_pnl']:>8.2f}%")
        
        if r['profit_factor'] > 0 and (best_pf is None or r['profit_factor'] > best_pf):
            best_pf = r['profit_factor']
            best_result = r
    
    # 最优策略
    print("\n" + "="*80)
    if best_result and best_result['profit_factor'] >= 2.0:
        print("🎉 找到盈亏比 >= 2.0 的策略！")
        print("="*80)
        print(f"\n策略: {best_result['config_name']}")
        print(f"盈亏比: {best_result['profit_factor']:.2f}")
        print(f"胜率: {best_result['win_rate']:.1f}%")
        print(f"平均盈利: {best_result['avg_win']:.2f}%")
        print(f"平均亏损: {best_result['avg_loss']:.2f}%")
        print(f"总盈亏: {best_result['total_pnl']:.2f}%")
    elif best_result:
        print(f"⚠️ 最优策略盈亏比为 {best_result['profit_factor']:.2f}，未达到2.0目标")
        print("="*80)
        print(f"\n策略: {best_result['config_name']}")
        print(f"建议: 需要进一步优化或考虑市场环境不适合当前策略")
    else:
        print("❌ 所有策略均未盈利")
    
    # 保存结果
    with open('D:\\code\\DynamiCell\\strategy_simulation_v2.json', 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)
    
    print(f"\n结果已保存到: D:\\code\\DynamiCell\\strategy_simulation_v2.json")

if __name__ == "__main__":
    main()
