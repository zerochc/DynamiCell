#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
最终优化 - 微调策略1参数，目标突破盈亏比2.0
"""
import sys
sys.path.append('.')
from strategy_simulator_v2 import *

def main():
    print("\n" + "="*80)
    print(" "*22 + "最终微调 - 目标盈亏比 >= 2.0")
    print("="*80 + "\n")
    
    # 加载数据
    data = load_market_data()
    
    # 基于策略1（盈亏比1.87）进行微调
    # 策略1参数：max_loss=-8%, tier1_tp=6%, trailing=1.5%, min_profit=6%
    
    configs = [
        # 原策略1
        StrategyConfig(
            name="原策略1 (PF=1.87)",
            take_profit_pct=12.0,
            tier1_tp=6.0,
            tier2_tp=9.0,
            tier3_tp=12.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-8.0,
            trailing_drawdown=1.5,
            min_profit_for_trailing=6.0
        ),
        
        # 微调1: max_loss更严格
        StrategyConfig(
            name="微调1-更严止损(7.5%)",
            take_profit_pct=12.0,
            tier1_tp=6.0,
            tier2_tp=9.0,
            tier3_tp=12.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-7.5,  # -8 → -7.5
            trailing_drawdown=1.5,
            min_profit_for_trailing=6.0
        ),
        
        # 微调2: max_loss更严格 + 提高止盈
        StrategyConfig(
            name="微调2-严控+高盈(7.5%)",
            take_profit_pct=14.0,  # 12 → 14
            tier1_tp=7.0,   # 6 → 7
            tier2_tp=10.0,  # 9 → 10
            tier3_tp=14.0,  # 12 → 14
            stop_loss_pct=-20.0,
            max_loss_per_trade=-7.5,
            trailing_drawdown=1.8,  # 1.5 → 1.8
            min_profit_for_trailing=7.0  # 6 → 7
        ),
        
        # 微调3: 极致严格止损
        StrategyConfig(
            name="微调3-极致(7%)",
            take_profit_pct=12.0,
            tier1_tp=6.0,
            tier2_tp=9.0,
            tier3_tp=12.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-7.0,  # -8 → -7
            trailing_drawdown=1.5,
            min_profit_for_trailing=6.0
        ),
        
        # 微调4: 极致 + 放宽追踪
        StrategyConfig(
            name="微调4-极致+宽追(7%)",
            take_profit_pct=14.0,
            tier1_tp=7.0,
            tier2_tp=10.0,
            tier3_tp=14.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-7.0,
            trailing_drawdown=2.0,  # 放宽让盈利跑更远
            min_profit_for_trailing=7.0
        ),
        
        # 微调5: 平衡方案
        StrategyConfig(
            name="微调5-平衡(7.8%)",
            take_profit_pct=13.0,
            tier1_tp=6.5,
            tier2_tp=9.5,
            tier3_tp=13.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-7.8,
            trailing_drawdown=1.6,
            min_profit_for_trailing=6.5
        ),
        
        # 微调6: 最激进
        StrategyConfig(
            name="微调6-最激进(6.5%)",
            take_profit_pct=15.0,
            tier1_tp=8.0,
            tier2_tp=11.0,
            tier3_tp=15.0,
            stop_loss_pct=-20.0,
            max_loss_per_trade=-6.5,  # 非常严格！
            trailing_drawdown=2.0,
            min_profit_for_trailing=8.0
        ),
    ]
    
    # 运行所有配置
    results = []
    for config in configs:
        simulator = StrategySimulator(data, config)
        result = simulator.run()
        results.append(result)
        
        # 简要打印
        pf = result['profit_factor']
        pf_color = "🎯" if pf >= 2.0 else "📊"
        print(f"{pf_color} {result['config_name']:<25} PF={pf:.2f} 胜率={result['win_rate']:.1f}% 总盈亏={result['total_pnl']:.2f}%")
    
    # 找出最优
    print("\n" + "="*80)
    best = max(results, key=lambda x: x['profit_factor'])
    
    if best['profit_factor'] >= 2.0:
        print("🎉🎉🎉 成功！找到盈亏比 >= 2.0 的策略！")
        print("="*80)
        print(f"\n✨ {best['config_name']}")
        print(f"   盈亏比: {best['profit_factor']:.2f}")
        print(f"   胜率: {best['win_rate']:.1f}%")
        print(f"   总交易: {best['total_trades']}")
        print(f"   平均盈利: {best['avg_win']:.2f}%")
        print(f"   平均亏损: {best['avg_loss']:.2f}%")
        print(f"   总盈亏: {best['total_pnl']:.2f}%")
    else:
        print(f"⚠️ 最优盈亏比: {best['profit_factor']:.2f}（未达2.0）")
        print("="*80)
        print(f"\n📊 {best['config_name']}")
        print(f"   盈亏比: {best['profit_factor']:.2f}")
        print(f"   胜率: {best['win_rate']:.1f}%")
        print(f"   建议: 当前市场环境下盈亏比1.87-{best['profit_factor']:.2f}已是较优水平")
    
    # 保存
    with open('D:\\code\\DynamiCell\\final_optimization.json', 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)
    
    return results

if __name__ == "__main__":
    main()
