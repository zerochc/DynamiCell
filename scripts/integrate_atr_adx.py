#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
脚本: 集成ATR和ADX到_analyze_trend_direction方法

在_analyze_trend_direction方法的末尾(加权平均之前)添加ATR和ADX的调用
"""

def integrate_atr_adx():
    file_path = r'D:\code\DynamiCell\python\valuecell\agents\common\trading\decision\trend_analyzer.py'
    
    # 读取文件
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
        lines = content.splitlines(keepends=True)
    
    # 找到_analyze_trend_direction方法中"# 加权平均"的位置
    insert_line = None
    in_analyze_trend_direction = False
    
    for i, line in enumerate(lines):
        if 'def _analyze_trend_direction' in line:
            in_analyze_trend_direction = True
            print(f"✅ 找到_analyze_trend_direction方法在第{i + 1}行")
        
        if in_analyze_trend_direction and '# 加权平均' in line:
            # 在加权平均之前插入
            insert_line = i
            print(f"✅ 找到插入位置(加权平均前)在第{i + 1}行")
            break
    
    if insert_line is None:
        print("❌ 找不到插入位置")
        return False
    
    # 准备要插入的代码
    integration_code = '''        
        # 5. ATR波动率分析 (新增,权重10%)
        atr_score, atr_reason = self._analyze_volatility(indicators)
        if abs(atr_score) > 0:  # 有ATR数据时才加入
            scores.append(("atr", atr_score, 0.10))
            reasons.append(atr_reason)
        
        # 6. ADX趋势强度分析 (新增,权重10%)  
        adx_score, adx_reason = self._analyze_trend_strength(indicators)
        if abs(adx_score) > 0:  # 有ADX数据时才加入
            scores.append(("adx", adx_score, 0.10))
            reasons.append(adx_reason)
        
'''
    
    # 插入代码
    lines.insert(insert_line, integration_code)
    
    # 写回文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    
    print(f"✅ 成功集成ATR和ADX到_analyze_trend_direction")
    print(f"   插入位置: 第{insert_line}行之前(加权平均前)")
    print(f"   新增行数: {len(integration_code.splitlines())}")
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("集成ATR和ADX到_analyze_trend_direction方法")
    print("=" * 60)
    
    success = integrate_atr_adx()
    
    if success:
        print("\n" + "=" * 60)
        print("✅ 集成完成!")
        print("=" * 60)
        print("\n注意: ATR和ADX各占10%权重")
        print("当前权重分配:")
        print("  - EMA交叉确认: 40%")
        print("  - EMA排列: 20%")
        print("  - MACD: 20%")
        print("  - RSI: 10%")
        print("  - BOLL: 10%")
        print("  - ATR: 10% (新增)")
        print("  - ADX: 10% (新增)")
        print("\n总权重可能超过100%,会在加权平均时自动归一化")
    else:
        print("\n" + "=" * 60)
        print("❌ 集成失败!")
        print("=" * 60)
