#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
完整的策略回测工具 - 基于真实日志数据
版本：v1.0
"""
import re
import json
from datetime import datetime
from collections import defaultdict
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple
import statistics

LOG_FILE = r"D:\code\DynamiCell\python\valuecell\logs\server.log"
START_TIME = datetime(2026, 2, 4, 7, 52, 0)  # UTC
END_TIME = datetime(2026, 2, 5, 5, 0, 0)     # UTC

@dataclass
class StrategyParams:
    """策略参数配置"""
    name: str
    trend_threshold: float = 30.0
    smooth_factor: float = 0.3
    take_profit_pct: float = 15.0
    stop_loss_pct: float = -20.0
    trailing_stop_drawdown: float = 1.5
    enable_loss_stop: bool = False
    loss_stop_pct: float = -15.0

@dataclass
class Trade:
    """交易记录"""
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    direction: str  # 'long' or 'short'
    pnl_pct: float
    exit_reason: str
    
@dataclass
class BacktestResult:
    """回测结果"""
    params: StrategyParams
    total_trades: int
    win_trades: int
    loss_trades: int
    win_rate: float
    avg_pnl: float
    median_pnl: float
    max_pnl: float
    min_pnl: float
    max_drawdown: float
    sharpe_ratio: float
    profit_factor: float
    trades: List[Trade]

class LogDataExtractor:
    """从日志提取交易数据"""
    
    def __init__(self, log_file: str):
        self.log_file = log_file
        self.price_data = []
        self.trend_data = []
        self.position_data = []
        
    def extract(self, start_time: datetime, end_time: datetime):
        """提取指定时间段的数据"""
        print(f"正在从日志提取数据...")
        print(f"时间范围: {start_time} 至 {end_time}")
        
        with open(self.log_file, 'r', encoding='utf-8') as f:
            for line in f:
                ts = self._parse_timestamp(line)
                if not ts or ts < start_time or ts > end_time:
                    continue
                
                # 提取价格数据
                if 'mark_px=' in line and 'pnl=' in line:
                    self._extract_price_pnl(line, ts)
                
                # 提取趋势数据
                if 'TrendAnalyzer:' in line and 'regime=' in line:
                    self._extract_trend(line, ts)
                
                # 提取持仓数据
                if 'Position' in line and 'qty=' in line and 'avg_px=' in line:
                    self._extract_position(line, ts)
        
        print(f"提取完成:")
        print(f"  - 价格数据: {len(self.price_data)} 条")
        print(f"  - 趋势数据: {len(self.trend_data)} 条")
        print(f"  - 持仓数据: {len(self.position_data)} 条")
        
        return self
    
    def _parse_timestamp(self, line: str) -> Optional[datetime]:
        match = re.match(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
        if match:
            try:
                return datetime.strptime(match.group(1), '%Y-%m-%d %H:%M:%S')
            except:
                return None
        return None
    
    def _extract_price_pnl(self, line: str, ts: datetime):
        """提取价格和盈亏数据"""
        price_match = re.search(r'mark_px=([\d\.]+)', line)
        pnl_match = re.search(r'pnl=([\-\d\.]+)%', line)
        avg_px_match = re.search(r'avg_px=([\d\.]+)', line)
        qty_match = re.search(r'qty=([\-\d\.]+)', line)
        
        if price_match and pnl_match and avg_px_match:
            self.price_data.append({
                'time': ts,
                'price': float(price_match.group(1)),
                'pnl': float(pnl_match.group(1)),
                'avg_px': float(avg_px_match.group(1)),
                'qty': float(qty_match.group(1)) if qty_match else 0
            })
    
    def _extract_trend(self, line: str, ts: datetime):
        """提取趋势分析数据"""
        raw_match = re.search(r'raw=([\-\d\.]+)', line)
        smoothed_match = re.search(r'smoothed=([\-\d\.]+)', line)
        regime_match = re.search(r'regime=(\w+)', line)
        mode_match = re.search(r'mode=(\w+)', line)
        
        if raw_match and smoothed_match and regime_match:
            self.trend_data.append({
                'time': ts,
                'raw_score': float(raw_match.group(1)),
                'smoothed_score': float(smoothed_match.group(1)),
                'regime': regime_match.group(1),
                'mode': mode_match.group(1) if mode_match else 'unknown'
            })
    
    def _extract_position(self, line: str, ts: datetime):
        """提取持仓数据"""
        qty_match = re.search(r'qty=([\-\d\.]+)', line)
        avg_px_match = re.search(r'avg_px=([\d\.]+)', line)
        
        if qty_match and avg_px_match:
            self.position_data.append({
                'time': ts,
                'qty': float(qty_match.group(1)),
                'avg_px': float(avg_px_match.group(1))
            })

class StrategyBacktester:
    """策略回测引擎"""
    
    def __init__(self, data_extractor: LogDataExtractor):
        self.data = data_extractor
        self.trades = []
        
    def run(self, params: StrategyParams) -> BacktestResult:
        """运行回测"""
        print(f"\n{'='*60}")
        print(f"回测配置: {params.name}")
        print(f"{'='*60}")
        print(f"趋势阈值: {params.trend_threshold}")
        print(f"止盈阈值: {params.take_profit_pct}%")
        print(f"止损阈值: {params.stop_loss_pct}%")
        print(f"追踪止损回撤: {params.trailing_stop_drawdown}%")
        print(f"亏损止损: {'启用' if params.enable_loss_stop else '禁用'} ({params.loss_stop_pct}%)")
        print(f"{'='*60}\n")
        
        self.trades = []
        self._simulate_trading(params)
        
        result = self._calculate_metrics(params)
        self._print_result(result)
        
        return result
    
    def _simulate_trading(self, params: StrategyParams):
        """模拟交易过程"""
        if not self.data.price_data:
            print("警告: 没有价格数据，无法回测")
            return
        
        current_position = None
        peak_pnl = 0
        
        for i, price_record in enumerate(self.data.price_data):
            current_time = price_record['time']
            current_price = price_record['price']
            current_pnl = price_record['pnl']
            qty = price_record['qty']
            avg_px = price_record['avg_px']
            
            # 有持仓时检查止损止盈
            if qty != 0 and current_position is None:
                # 新开仓
                current_position = {
                    'entry_time': current_time,
                    'entry_price': avg_px,
                    'direction': 'long' if qty > 0 else 'short',
                    'peak_pnl': current_pnl
                }
                peak_pnl = current_pnl
            
            elif qty != 0 and current_position is not None:
                # 持仓中，检查止损止盈
                
                # 更新峰值盈利
                if current_pnl > peak_pnl:
                    peak_pnl = current_pnl
                
                exit_reason = None
                
                # 1. 硬止损
                if current_pnl <= params.stop_loss_pct:
                    exit_reason = 'hard_stop_loss'
                
                # 2. 亏损止损（新增）
                elif params.enable_loss_stop and current_pnl <= params.loss_stop_pct:
                    exit_reason = 'loss_stop'
                
                # 3. 止盈
                elif current_pnl >= params.take_profit_pct:
                    exit_reason = 'take_profit'
                
                # 4. 追踪止损
                elif peak_pnl > 0:
                    drawdown = peak_pnl - current_pnl
                    if drawdown >= params.trailing_stop_drawdown:
                        exit_reason = 'trailing_stop'
                
                if exit_reason:
                    # 平仓
                    trade = Trade(
                        entry_time=current_position['entry_time'],
                        exit_time=current_time,
                        entry_price=current_position['entry_price'],
                        exit_price=current_price,
                        direction=current_position['direction'],
                        pnl_pct=current_pnl,
                        exit_reason=exit_reason
                    )
                    self.trades.append(trade)
                    current_position = None
                    peak_pnl = 0
            
            elif qty == 0 and current_position is not None:
                # 持仓被平掉（可能是其他原因）
                trade = Trade(
                    entry_time=current_position['entry_time'],
                    exit_time=current_time,
                    entry_price=current_position['entry_price'],
                    exit_price=current_price,
                    direction=current_position['direction'],
                    pnl_pct=current_pnl,
                    exit_reason='external_close'
                )
                self.trades.append(trade)
                current_position = None
                peak_pnl = 0
    
    def _calculate_metrics(self, params: StrategyParams) -> BacktestResult:
        """计算回测指标"""
        if not self.trades:
            return BacktestResult(
                params=params,
                total_trades=0,
                win_trades=0,
                loss_trades=0,
                win_rate=0,
                avg_pnl=0,
                median_pnl=0,
                max_pnl=0,
                min_pnl=0,
                max_drawdown=0,
                sharpe_ratio=0,
                profit_factor=0,
                trades=[]
            )
        
        pnls = [t.pnl_pct for t in self.trades]
        win_trades = [t for t in self.trades if t.pnl_pct > 0]
        loss_trades = [t for t in self.trades if t.pnl_pct < 0]
        
        total_trades = len(self.trades)
        win_count = len(win_trades)
        loss_count = len(loss_trades)
        win_rate = (win_count / total_trades * 100) if total_trades > 0 else 0
        
        avg_pnl = sum(pnls) / len(pnls)
        median_pnl = statistics.median(pnls)
        max_pnl = max(pnls)
        min_pnl = min(pnls)
        
        # 计算最大回撤
        cumulative_pnl = 0
        peak = 0
        max_dd = 0
        for pnl in pnls:
            cumulative_pnl += pnl
            if cumulative_pnl > peak:
                peak = cumulative_pnl
            dd = peak - cumulative_pnl
            if dd > max_dd:
                max_dd = dd
        
        # 计算Sharpe比率（简化版）
        if len(pnls) > 1:
            std_dev = statistics.stdev(pnls)
            sharpe = (avg_pnl / std_dev) if std_dev > 0 else 0
        else:
            sharpe = 0
        
        # 计算盈亏比
        total_profit = sum(t.pnl_pct for t in win_trades)
        total_loss = abs(sum(t.pnl_pct for t in loss_trades))
        profit_factor = (total_profit / total_loss) if total_loss > 0 else float('inf')
        
        return BacktestResult(
            params=params,
            total_trades=total_trades,
            win_trades=win_count,
            loss_trades=loss_count,
            win_rate=win_rate,
            avg_pnl=avg_pnl,
            median_pnl=median_pnl,
            max_pnl=max_pnl,
            min_pnl=min_pnl,
            max_drawdown=max_dd,
            sharpe_ratio=sharpe,
            profit_factor=profit_factor,
            trades=self.trades
        )
    
    def _print_result(self, result: BacktestResult):
        """打印回测结果"""
        print(f"\n📊 回测结果:")
        print(f"  总交易次数: {result.total_trades}")
        print(f"  盈利次数: {result.win_trades} ({result.win_rate:.1f}%)")
        print(f"  亏损次数: {result.loss_trades}")
        print(f"  平均盈亏: {result.avg_pnl:.2f}%")
        print(f"  中位盈亏: {result.median_pnl:.2f}%")
        print(f"  最大盈利: {result.max_pnl:.2f}%")
        print(f"  最大亏损: {result.min_pnl:.2f}%")
        print(f"  最大回撤: {result.max_drawdown:.2f}%")
        print(f"  Sharpe比率: {result.sharpe_ratio:.2f}")
        print(f"  盈亏比: {result.profit_factor:.2f}")

def main():
    """主函数 - 运行完整优化流程"""
    
    print("\n" + "="*80)
    print(" "*30 + "策略优化回测工具")
    print("="*80 + "\n")
    
    # 第一步：提取数据
    print("第一步：提取历史数据")
    print("-" * 80)
    extractor = LogDataExtractor(LOG_FILE)
    extractor.extract(START_TIME, END_TIME)
    
    # 第二步：创建回测引擎
    backtester = StrategyBacktester(extractor)
    
    # 第三步：定义多个参数配置进行对比
    configs = [
        # 基准配置（当前参数）
        StrategyParams(
            name="基准配置",
            trend_threshold=30.0,
            smooth_factor=0.3,
            take_profit_pct=15.0,
            stop_loss_pct=-20.0,
            trailing_stop_drawdown=1.5,
            enable_loss_stop=False
        ),
        
        # 优化1：降低趋势阈值
        StrategyParams(
            name="优化1-趋势敏感",
            trend_threshold=20.0,
            smooth_factor=0.2,
            take_profit_pct=15.0,
            stop_loss_pct=-20.0,
            trailing_stop_drawdown=1.5,
            enable_loss_stop=False
        ),
        
        # 优化2：添加亏损止损
        StrategyParams(
            name="优化2-亏损保护",
            trend_threshold=30.0,
            smooth_factor=0.3,
            take_profit_pct=15.0,
            stop_loss_pct=-20.0,
            trailing_stop_drawdown=1.5,
            enable_loss_stop=True,
            loss_stop_pct=-15.0
        ),
        
        # 优化3：调整追踪止损
        StrategyParams(
            name="优化3-止损优化",
            trend_threshold=30.0,
            smooth_factor=0.3,
            take_profit_pct=15.0,
            stop_loss_pct=-20.0,
            trailing_stop_drawdown=2.5,
            enable_loss_stop=True,
            loss_stop_pct=-15.0
        ),
        
        # 优化4：综合优化
        StrategyParams(
            name="优化4-综合方案",
            trend_threshold=20.0,
            smooth_factor=0.2,
            take_profit_pct=15.0,
            stop_loss_pct=-20.0,
            trailing_stop_drawdown=2.5,
            enable_loss_stop=True,
            loss_stop_pct=-15.0
        ),
    ]
    
    # 第四步：运行所有配置
    results = []
    for config in configs:
        result = backtester.run(config)
        results.append(result)
    
    # 第五步：生成对比报告
    print("\n" + "="*80)
    print(" "*30 + "优化对比报告")
    print("="*80 + "\n")
    
    print(f"{'配置':<20} {'胜率':<10} {'平均盈亏':<12} {'中位盈亏':<12} {'最大回撤':<12} {'Sharpe':<10} {'盈亏比':<10}")
    print("-" * 100)
    
    best_result = None
    best_score = -float('inf')
    
    for result in results:
        # 综合评分 = 胜率 + 平均盈亏*5 - 最大回撤*2
        score = result.win_rate + result.avg_pnl * 5 - result.max_drawdown * 2
        
        print(f"{result.params.name:<20} "
              f"{result.win_rate:>8.1f}% "
              f"{result.avg_pnl:>10.2f}% "
              f"{result.median_pnl:>10.2f}% "
              f"{result.max_drawdown:>10.2f}% "
              f"{result.sharpe_ratio:>8.2f} "
              f"{result.profit_factor:>8.2f}")
        
        if score > best_score:
            best_score = score
            best_result = result
    
    # 第六步：输出最优配置
    print("\n" + "="*80)
    print("🏆 最优配置")
    print("="*80)
    print(f"\n配置名称: {best_result.params.name}")
    print(f"综合评分: {best_score:.2f}")
    print(f"\n参数:")
    print(f"  - 趋势阈值: {best_result.params.trend_threshold}")
    print(f"  - 平滑系数: {best_result.params.smooth_factor}")
    print(f"  - 止盈阈值: {best_result.params.take_profit_pct}%")
    print(f"  - 止损阈值: {best_result.params.stop_loss_pct}%")
    print(f"  - 追踪止损回撤: {best_result.params.trailing_stop_drawdown}%")
    print(f"  - 亏损止损启用: {best_result.params.enable_loss_stop}")
    print(f"  - 亏损止损阈值: {best_result.params.loss_stop_pct}%")
    
    print(f"\n性能:")
    print(f"  - 胜率: {best_result.win_rate:.1f}%")
    print(f"  - 平均盈亏: {best_result.avg_pnl:.2f}%")
    print(f"  - 盈亏比: {best_result.profit_factor:.2f}")
    
    # 第七步：保存结果
    output_file = 'D:\\code\\DynamiCell\\backtest_optimization_results.json'
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump({
            'results': [
                {
                    'config': asdict(r.params),
                    'metrics': {
                        'total_trades': r.total_trades,
                        'win_rate': r.win_rate,
                        'avg_pnl': r.avg_pnl,
                        'median_pnl': r.median_pnl,
                        'max_pnl': r.max_pnl,
                        'min_pnl': r.min_pnl,
                        'max_drawdown': r.max_drawdown,
                        'sharpe_ratio': r.sharpe_ratio,
                        'profit_factor': r.profit_factor
                    }
                }
                for r in results
            ],
            'best_config': asdict(best_result.params),
            'best_metrics': {
                'win_rate': best_result.win_rate,
                'avg_pnl': best_result.avg_pnl,
                'profit_factor': best_result.profit_factor
            }
        }, f, indent=2, ensure_ascii=False)
    
    print(f"\n详细结果已保存到: {output_file}")
    
    return best_result

if __name__ == "__main__":
    best = main()
