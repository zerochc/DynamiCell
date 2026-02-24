#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
脚本: 修复grid_composer中trend_score传递问题

1. 在compose方法中添加trend_score参数
2. 在__init__中初始化_current_trend_score
3. 在加仓判断处使用实际的trend_score
"""

def fix_trend_score_passing():
    file_path = r'D:\code\DynamiCell\python\valuecell\agents\common\trading\decision\grid_composer\grid_composer.py'
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    modifications = []
    
    # 修改1: 在__init__中添加_current_trend_score初始化
    old_init_end = '''        self._stopped_cooldown_cycles = {}  # 每个symbol的冷却周期计数
        self.STOP_LOSS_COOLDOWN_CYCLES = 5  # 默认冷却周期数'''
    
    new_init_end = '''        self._stopped_cooldown_cycles = {}  # 每个symbol的冷却周期计数
        self.STOP_LOSS_COOLDOWN_CYCLES = 5  # 默认冷却周期数
        
        # 当前趋势评分(从trend_result传入)
        self._current_trend_score = 0.0'''
    
    if old_init_end in content:
        content = content.replace(old_init_end, new_init_end)
        modifications.append("✅ 添加_current_trend_score初始化")
    
    # 修改2: 在compose方法签名中添加trend_score参数
    old_compose_sig = '''    async def compose(
        self, 
        context: ComposeContext, 
        trend_bias: Optional[GridBias] = None,
        strategy_mode: Optional[StrategyMode] = None
    ) -> ComposeResult:'''
    
    new_compose_sig = '''    async def compose(
        self, 
        context: ComposeContext, 
        trend_bias: Optional[GridBias] = None,
        strategy_mode: Optional[StrategyMode] = None,
        trend_score: float = 0.0
    ) -> ComposeResult:'''
    
    if old_compose_sig in content:
        content = content.replace(old_compose_sig, new_compose_sig)
        modifications.append("✅ compose方法添加trend_score参数")
    
    # 修改3: 在compose开始处保存trend_score
    old_compose_start = '''        ts = int(context.ts)
        # 保存strategy_mode供后续开仓决策使用
        self._current_strategy_mode = strategy_mode or StrategyMode.COUNTER_TREND_GRID'''
    
    new_compose_start = '''        ts = int(context.ts)
        # 保存strategy_mode和trend_score供后续开仓决策使用
        self._current_strategy_mode = strategy_mode or StrategyMode.COUNTER_TREND_GRID
        self._current_trend_score = trend_score'''
    
    if old_compose_start in content:
        content = content.replace(old_compose_start, new_compose_start)
        modifications.append("✅ compose开始处保存trend_score")
    
    # 修改4: Long加仓判断处使用实际trend_score
    old_long_trend = '''                    # 获取趋势评分(默认0,表示中性)
                    trend_score_for_check = 0.0
                    
                    # 调用动态加仓判断方法'''
    
    new_long_trend = '''                    # 获取趋势评分(从compose参数传入)
                    trend_score_for_check = self._current_trend_score
                    
                    # 调用动态加仓判断方法'''
    
    if old_long_trend in content:
        content = content.replace(old_long_trend, new_long_trend)
        modifications.append("✅ Long加仓使用实际trend_score")
    
    # 修改5: Short加仓判断处使用实际trend_score
    old_short_trend = '''                    # 获取趋势评分(默认0,表示中性)
                    trend_score_for_check = 0.0
                    
                    # 调用动态加仓判断方法'''
    
    new_short_trend = '''                    # 获取趋势评分(从compose参数传入)
                    trend_score_for_check = self._current_trend_score
                    
                    # 调用动态加仓判断方法'''
    
    if old_short_trend in content:
        content = content.replace(old_short_trend, new_short_trend)
        modifications.append("✅ Short加仓使用实际trend_score")
    
    # 写回文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    return modifications

if __name__ == "__main__":
    print("=" * 60)
    print("修复grid_composer中trend_score传递问题")
    print("=" * 60)
    
    mods = fix_trend_score_passing()
    
    print("\n完成修改:")
    for mod in mods:
        print(f"  {mod}")
    
    print("\n" + "=" * 60)
    if len(mods) >= 4:
        print("✅ 修复完成!")
    else:
        print(f"⚠️ 仅完成{len(mods)}/5项修改")
    print("=" * 60)
