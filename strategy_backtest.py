#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
策略回测框架 - 用于迭代优化
"""
import re
import json
from datetime import datetime, timedelta
from collections import defaultdict
from dataclasses import dataclass
from typing import List, Dict, Optional
import pandas as pd

LOG_FILE = r"D:\code\DynamiCell\python\valuecell\logs\server.log"

# 时间范围
START_TIME = datetime(2026, 2, 4, 7, 52, 0)  # UTC
END_TIME = datetime(2026, 2, 5, 5, 0, 0)  # UTC

@dataclass
class TrendConfig:
    """趋势识别配置"""
    trend_threshold: float = 30.0  # 趋势阈值
    smooth_factor: float = 0.3     # 平滑系数
    cooldown: int = 5               # cooldown周期
    
@dataclass
class StopLossConfig:
    """止损配置"""
    take_profit: float = 15.0       # 止盈阈值 %
    stop_loss: float = -20.0        # 硬止损阈值 %
    trailing_stop_drawdown: float = 1.5  # 追踪止损回撤阈值 %
    enable_loss_stop: bool = False  # 是否启用亏损止损
    loss_stop_threshold: float = -15.0  # 亏损止损阈值 %

@dataclass
class GridConfig:
    """网格配置"""
    counter_trend_threshold: float = 15.0  # 逆势网格启用阈值
    follow_trend_threshold: float = 25.0   # 顺势网格启用阈值
    grid_step: float = 0.02                # 网格间距 %

@dataclass
class StrategyConfig:
    """策略总配置"""
    trend: TrendConfig
    stop_loss: StopLossConfig
    grid: GridConfig
    
class MarketData:
    """市场数据"""
    def __init__(self):
        self.candles = []  # K线数据
        self.prices = []   # 价格序列
        self.timestamps = []
        
    def load_from_log(self, log_file: str, start_time: datetime, end_time: datetime):
        """从日志加载市场数据"""
        print("正在加载市场数据...")
        
        with open(log_file, 'r', encoding='utf-8') as f:
            for line in f:
                ts_match = re.match(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
                if not ts_match:
                    continue
                
                ts = datetime.strptime(ts_match.group(1), '%Y-%m-%d %H:%M:%S')
                if ts < start_time or ts > end_time:
                    continue
                
                # 提取价格数据
                if 'mark_px=' in line:
                    price_match = re.search(r'mark_px=([\d\.]+)', line)
                    if price_match:
                        price = float(price_match.group(1))
                        self.timestamps.append(ts)
                        self.prices.append(price)
        
        print(f"加载完成: {len(self.prices)} 个数据点")
        return self

class BacktestEngine:
    """回测引擎"""
    def __init__(self, config: StrategyConfig, market_data: MarketData):
        self.config = config
        self.market_data = market_data
        self.trades = []
        self.positions = []
        self.pnl_history = []
        
    def calculate_trend_score(self, idx: int) -> float:
        """计算趋势分数"""
        # 简化版趋势计算（实际应该更复杂）
        if idx < 20:
            return 0.0
        
        prices = self.market_data.prices[max(0, idx-20):idx]
        if len(prices) < 2:
            return 0.0
        
        # 简单的动量指标
        momentum = (prices[-1] - prices[0]) / prices[0] * 100
        
        # 平滑处理
        if hasattr(self, '_prev_trend_score'):
            score = self._prev_trend_score * (1 - self.config.trend.smooth_factor) + \
                    momentum * self.config.trend.smooth_factor
        else:
            score = momentum
        
        self._prev_trend_score = score * 10  # 放大系数
        return self._prev_trend_score
    
    def get_regime(self, trend_score: float) -> str:
        """判断市场状态"""
        threshold = self.config.trend.trend_threshold
        if abs(trend_score) < threshold:
            return 'ranging'
        elif trend_score >= threshold:
            return 'trending_up'
        else:
            return 'trending_down'
    
    def check_stop_loss(self, position: Dict, current_price: float) -> Optional[str]:
        """检查止损止盈"""
        if not position:
            return None
        
        entry_price = position['entry_price']
        qty = position['qty']
        leverage = position.get('leverage', 10.0)
        
        # 计算盈亏
        pnl_pct = (current_price - entry_price) / entry_price * 100 * leverage * (1 if qty > 0 else -1)
        
        # 硬止损
        if pnl_pct <= self.config.stop_loss.stop_loss:
            return 'hard_stop_loss'
        
        # 新增：亏损止损
        if self.config.stop_loss.enable_loss_stop and \
           pnl_pct <= self.config.stop_loss.loss_stop_threshold:
            return 'loss_stop'
        
        # 止盈
        if pnl_pct >= self.config.stop_loss.take_profit:
            return 'take_profit'
        
        # 追踪止损
        if 'peak_pnl' not in position:
            position['peak_pnl'] = pnl_pct
        else:
            if pnl_pct > position['peak_pnl']:
                position['peak_pnl'] = pnl_pct
            else:
                drawdown = position['peak_pnl'] - pnl_pct
                if drawdown >= self.config.stop_loss.trailing_stop_drawdown:
                    return 'trailing_stop'
        
        return None
    
    def run(self):
        """运行回测"""
        print("\n开始回测...")
        print(f"配置: {self.config}")
        
        position = None
        total_trades = 0
        win_trades = 0
        
        for idx in range(len(self.market_data.prices)):
            current_price = self.market_data.prices[idx]
            current_time = self.market_data.timestamps[idx]
            
            # 计算趋势
            trend_score = self.calculate_trend_score(idx)
            regime = self.get_regime(trend_score)
            
            # 检查止损止盈
            if position:
                stop_reason = self.check_stop_loss(position, current_price)
                if stop_reason:
                    # 平仓
                    entry_price = position['entry_price']
                    qty = position['qty']
                    leverage = position.get('leverage', 10.0)
                    pnl = (current_price - entry_price) / entry_price * 100 * leverage * (1 if qty > 0 else -1)
                    
                    self.trades.append({
                        'entry_time': position['entry_time'],
                        'exit_time': current_time,
                        'entry_price': entry_price,
                        'exit_price': current_price,
                        'qty': qty,
                        'pnl': pnl,
                        'reason': stop_reason
                    })
                    
                    total_trades += 1
                    if pnl > 0:
                        win_trades += 1
                    
                    position = None
            
            # 简化的开仓逻辑（仅作示例）
            if position is None and idx > 50 and idx % 60 == 0:  # 每小时检查一次
                if regime == 'trending_up':
                    # 顺势做多
                    position = {
                        'entry_time': current_time,
                        'entry_price': current_price,
                        'qty': 1.0,
                        'leverage': 10.0,
                        'direction': 'long'
                    }
                elif regime == 'ranging':
                    # 震荡市可能开逆势单（简化）
                    pass
        
        # 生成报告
        return self.generate_report(total_trades, win_trades)
    
    def generate_report(self, total_trades: int, win_trades: int) -> Dict:
        """生成回测报告"""
        if total_trades == 0:
            win_rate = 0
            avg_pnl = 0
        else:
            win_rate = win_trades / total_trades * 100
            avg_pnl = sum(t['pnl'] for t in self.trades) / total_trades
        
        max_pnl = max([t['pnl'] for t in self.trades], default=0)
        min_pnl = min([t['pnl'] for t in self.trades], default=0)
        
        report = {
            'total_trades': total_trades,
            'win_trades': win_trades,
            'loss_trades': total_trades - win_trades,
            'win_rate': win_rate,
            'avg_pnl': avg_pnl,
            'max_pnl': max_pnl,
            'min_pnl': min_pnl,
            'config': {
                'trend_threshold': self.config.trend.trend_threshold,
                'stop_loss': self.config.stop_loss.stop_loss,
                'take_profit': self.config.stop_loss.take_profit,
                'trailing_stop': self.config.stop_loss.trailing_stop_drawdown,
                'loss_stop_enabled': self.config.stop_loss.enable_loss_stop,
                'loss_stop_threshold': self.config.stop_loss.loss_stop_threshold
            }
        }
        
        return report

def run_backtest_iteration(iteration_name: str, config: StrategyConfig):
    """运行一次回测迭代"""
    print(f"\n{'='*60}")
    print(f"迭代: {iteration_name}")
    print(f"{'='*60}")
    
    # 加载市场数据
    market_data = MarketData().load_from_log(LOG_FILE, START_TIME, END_TIME)
    
    # 创建回测引擎
    engine = BacktestEngine(config, market_data)
    
    # 运行回测
    report = engine.run()
    
    # 打印结果
    print(f"\n回测结果:")
    print(f"  总交易次数: {report['total_trades']}")
    print(f"  盈利次数: {report['win_trades']}")
    print(f"  亏损次数: {report['loss_trades']}")
    print(f"  胜率: {report['win_rate']:.2f}%")
    print(f"  平均盈亏: {report['avg_pnl']:.2f}%")
    print(f"  最大盈利: {report['max_pnl']:.2f}%")
    print(f"  最大亏损: {report['min_pnl']:.2f}%")
    
    return report

def main():
    """主函数 - 执行多轮迭代优化"""
    results = []
    
    # 第一轮：基准测试（当前参数）
    print("\n" + ">"*60)
    print("第一轮：基准测试")
    print(">"*60)
    baseline_config = StrategyConfig(
        trend=TrendConfig(trend_threshold=30.0, smooth_factor=0.3),
        stop_loss=StopLossConfig(
            take_profit=15.0,
            stop_loss=-20.0,
            trailing_stop_drawdown=1.5,
            enable_loss_stop=False
        ),
        grid=GridConfig()
    )
    baseline_report = run_backtest_iteration("基准测试", baseline_config)
    results.append(('基准', baseline_report))
    
    # 第二轮：优化趋势识别
    print("\n" + ">"*60)
    print("第二轮：优化趋势识别")
    print(">"*60)
    trend_opt_config = StrategyConfig(
        trend=TrendConfig(trend_threshold=20.0, smooth_factor=0.2),  # 降低阈值，提高敏感度
        stop_loss=StopLossConfig(
            take_profit=15.0,
            stop_loss=-20.0,
            trailing_stop_drawdown=1.5,
            enable_loss_stop=False
        ),
        grid=GridConfig()
    )
    trend_report = run_backtest_iteration("趋势优化", trend_opt_config)
    results.append(('趋势优化', trend_report))
    
    # 第三轮：添加止损保护
    print("\n" + ">"*60)
    print("第三轮：添加止损保护")
    print(">"*60)
    stoploss_config = StrategyConfig(
        trend=TrendConfig(trend_threshold=20.0, smooth_factor=0.2),
        stop_loss=StopLossConfig(
            take_profit=15.0,
            stop_loss=-20.0,
            trailing_stop_drawdown=2.5,  # 提高追踪止损阈值
            enable_loss_stop=True,        # 启用亏损止损
            loss_stop_threshold=-15.0     # 亏损15%止损
        ),
        grid=GridConfig()
    )
    stoploss_report = run_backtest_iteration("止损优化", stoploss_config)
    results.append(('止损优化', stoploss_report))
    
    # 生成对比报告
    print("\n" + "="*60)
    print("迭代优化对比报告")
    print("="*60)
    print(f"\n{'迭代':<15} {'胜率':<10} {'平均盈亏':<12} {'最大盈利':<12} {'最大亏损':<12}")
    print("-" * 60)
    
    for name, report in results:
        print(f"{name:<15} {report['win_rate']:>8.2f}% {report['avg_pnl']:>10.2f}% "
              f"{report['max_pnl']:>10.2f}% {report['min_pnl']:>10.2f}%")
    
    # 保存详细结果
    with open('D:\\code\\DynamiCell\\backtest_results.json', 'w', encoding='utf-8') as f:
        json.dump({name: report for name, report in results}, f, indent=2, ensure_ascii=False)
    
    print(f"\n详细结果已保存到: D:\\code\\DynamiCell\\backtest_results.json")

if __name__ == "__main__":
    main()
