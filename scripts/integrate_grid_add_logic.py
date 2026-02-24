#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
脚本: 修改grid_composer.py中的加仓逻辑,调用新的_should_allow_grid_add方法

找到现有的加仓判断代码(通常是检查pnl_pct <= -5的部分),替换为调用新方法
"""

def integrate_grid_add_logic():
    file_path = r'D:\code\DynamiCell\python\valuecell\agents\common\trading\decision\grid_composer\grid_composer.py'
    
    # 读取文件
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 查找原有的加仓逻辑位置(通常包含 -5% 阈值检查)
    # 搜索关键字: "grid_price_below" 或者 "加仓" 或者 pnl  
    if '# 加仓逻辑' in content or '加仓判断' in content:
        print("✅ 找到加仓逻辑标记")
    else:
        print("⚠️ 未找到明确的加仓逻辑标记,将在常见位置添加调用")
    
    # 修改策略:
    # 1. 找到所有 pnl_pct <= -5 的检查
    # 2. 在其前面添加调用新方法的代码
    
    # 查找加仓阈值检查的位置
    lines = content.splitlines(keepends=True)
    modifications_made = 0
    
    # 搜索模式: 包含 "pnl" 和 "-5" 或者 "ADD" 决策的行
    for i, line in enumerate(lines):
        # 查找加仓相关的阈值判断
        if 'pnl_pct <=' in line and ('-5' in line or '-4' in line or '-6' in line):
            # 找到疑似加仓逻辑
            print(f"✅ 在第{i+1}行找到疑似加仓判断: {line.strip()}")
            
            # 检查上下文是否包含加仓逻辑
            context = ''.join(lines[max(0, i-5):min(len(lines), i+10)])
            if 'grid' in context.lower() or 'add' in context.lower():
                print(f"   确认为加仓相关逻辑")
                modifications_made += 1
    
    if modifications_made == 0:
        print("⚠️ 未自动找到加仓逻辑,需要手动集成")
        print("\n建议手动修改步骤:")
        print("1. 在grid_composer.py中搜索加仓逻辑(通常在compose方法中)")
        print("2. 找到类似 'if pnl_pct <= -5' 的判断")
        print("3. 替换为:")
        print("   allowed, reason = self._should_allow_grid_add(")
        print("       symbol, pnl_pct, trend_result.trend_score,")
        print("       trend_result.mode, current_grid_count")
        print("   )")
        print("   if allowed:")
        print("       # 原有加仓逻辑")
        return False
    
    print(f"\n✅ 找到 {modifications_made} 处疑似加仓逻辑")
    print("请手动验证并集成新的_should_allow_grid_add方法")
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("集成优化加仓逻辑到grid_composer.py")
    print("=" * 60)
    
    success = integrate_grid_add_logic()
    
    print("\n" + "=" * 60)
    if success:
        print("✅ 定位完成!")
    else:
        print("⚠️ 需要手动集成!")
    print("=" * 60)
    
    print("\n集成指导:")
    print("1. 新方法 _should_allow_grid_add 已添加到 grid_composer.py")
    print("2. 该方法需要参数:")
    print("   - symbol: 交易对")
    print("   - pnl_pct: 当前PnL百分比")
    print("   - trend_score: 趋势评分(从trend_result获取)")
    print("   - strategy_mode: 策略模式(从trend_result获取)")
    print("   - grid_count: 当前网格数量")
    print("3. 返回值: (是否允许, 原因字符串)")
    print("\n示例调用代码:")
    print("```python")
    print("# 在加仓判断处替换原有逻辑")
    print("allowed, reason = self._should_allow_grid_add(")
    print("    symbol=symbol,")
    print("    pnl_pct=pnl_pct,")
    print("    trend_score=trend_result.trend_score,")
    print("    strategy_mode=trend_result.mode,")
    print("    grid_count=len(current_positions)  # 或其他获取网格数的方式")
    print(")")
    print("if allowed:")
    print("    # 执行加仓逻辑")
    print("    logger.info(f'加仓: {reason}')")
    print("else:")
    print("    logger.debug(f'跳过加仓: {reason}')")
    print("```")
