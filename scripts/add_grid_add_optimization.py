#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
脚本: 向grid_composer.py添加优化后的加仓判断方法
"""

def add_grid_add_optimization():
    file_path = r'D:\code\DynamiCell\python\valuecell\agents\common\trading\decision\grid_composer\grid_composer.py'
    
    # 读取文件
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    # 找到compose方法的位置,在其之前添加新方法
    insert_line = None
    for i, line in enumerate(lines):
        if 'async def compose(' in line or 'def compose(' in line:
            insert_line = i
            break
    
    if insert_line is None:
        print("❌ 找不到compose方法")
        return False
    
    print(f"✅ 找到compose方法在第{insert_line + 1}行")
    
    # 准备要插入的代码
    grid_add_method = '''    def _should_allow_grid_add(
        self, 
        symbol: str, 
        pnl_pct: float, 
        trend_score: float,
        strategy_mode,
        grid_count: int
    ) -> Tuple[bool, str]:
        """
        优化后的加仓判断逻辑
        
        规则:
        1. 顺势策略(FOLLOW_TREND_GRID)
           - 趋势强(|trend_score| > 30): 允许加仓至 -8%
           - 趋势中等(20-30): 允许加仓至 -6%
           - 趋势弱(<20): 允许加仓至 -5%
           
        2. 逆势策略(COUNTER_TREND_GRID)
           - 严格限制: 仅在 -3% 以内允许加仓
           
        3. 震荡策略(PAUSE/其他)
           - 中等限制: 仅在 -4% 以内允许加仓
        
        Args:
            symbol: 交易对
            pnl_pct: 当前PnL百分比
            trend_score: 趋势评分
            strategy_mode: 策略模式
            grid_count: 当前网格数量
            
        Returns:
            (是否允许, 原因)
        """
        from valuecell.agents.common.trading.decision.trend_analyzer import StrategyMode
        
        # 检查网格数量限制
        max_grids = 5
        if grid_count >= max_grids:
            return False, f"网格数已达上限({grid_count}/{max_grids})"
        
        # 根据策略模式确定加仓阈值
        if strategy_mode == StrategyMode.FOLLOW_TREND_GRID:
            # 顺势策略: 根据趋势强度动态调整
            abs_trend = abs(trend_score)
            
            if abs_trend > 30:
                # 强趋势: 允许更大回撤加仓
                threshold = -8.0
                reason = f"强趋势({trend_score:.1f})"
            elif abs_trend > 20:
                # 中等趋势
                threshold = -6.0
                reason = f"中趋势({trend_score:.1f})"
            else:
                # 弱趋势
                threshold = -5.0
                reason = f"弱趋势({trend_score:.1f})"
        
        elif strategy_mode == StrategyMode.COUNTER_TREND_GRID:
            # 逆势策略: 严格限制,避免逆势加仓亏损扩大
            threshold = -3.0
            reason = "逆势策略(严格)"
        
        else:
            # 震荡/暂停策略: 中等限制
            threshold = -4.0
            reason = "震荡策略(中等)"
        
        # 判断是否允许加仓
        if pnl_pct >= threshold:
            return True, f"允许加仓({reason}, PnL={pnl_pct:.2f}% >= {threshold}%)"
        else:
            return False, f"禁止加仓({reason}, PnL={pnl_pct:.2f}% < {threshold}%)"
    
'''
    
    # 插入代码
    lines.insert(insert_line, grid_add_method)
    
    # 写回文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    
    print(f"✅ 成功添加加仓优化方法")
    print(f"   插入位置: 第{insert_line}行之前(compose方法前)")
    print(f"   新增行数: {len(grid_add_method.splitlines())}")
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("添加优化加仓判断方法到grid_composer.py")
    print("=" * 60)
    
    success = add_grid_add_optimization()
    
    if success:
        print("\n" + "=" * 60)
        print("✅ 修改完成!")
        print("=" * 60)
        print("\n加仓阈值说明:")
        print("  顺势策略:")
        print("    - 强趋势(>30): -8%")
        print("    - 中趋势(20-30): -6%")
        print("    - 弱趋势(<20): -5%")
        print("  逆势策略: -3% (严格)")
        print("  震荡策略: -4% (中等)")
    else:
        print("\n" + "=" * 60)
        print("❌ 修改失败!")
        print("=" * 60)
