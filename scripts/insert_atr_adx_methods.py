#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
脚本: 向trend_analyzer.py添加ATR和ADX分析方法

此脚本会在_check_high_risk方法之前插入两个新方法:
1. _analyze_volatility - ATR波动率分析
2. _analyze_trend_strength - ADX趋势强度分析
"""

def insert_atr_adx_methods():
    file_path = r'D:\code\DynamiCell\python\valuecell\agents\common\trading\decision\trend_analyzer.py'
    
    # 读取文件
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    # 找到_check_high_risk方法的位置
    insert_line = None
    for i, line in enumerate(lines):
        if 'def _check_high_risk' in line:
            insert_line = i
            break
    
    if insert_line is None:
        print("❌ 找不到_check_high_risk方法")
        return False
    
    print(f"✅ 找到_check_high_risk方法在第{insert_line + 1}行")
    
    # 准备要插入的代码
    new_methods = '''    def _analyze_volatility(self, indicators: Dict) -> Tuple[float, str]:
        """
        ATR波动率分析
        
        规则:
        - ATR过低(<0.5%) → 盘整期,避免开仓
        - ATR适中(0.5-2%) → 正常波动,适合交易
        - ATR过高(>3%) → 高风险,谨慎交易
        
        Returns:
            (评分 -50~+20, 理由)
        """
        scores = []
        reasons = []
        
        atr_data = indicators.get("atr", {})
        price_data = indicators.get("price", {})
        
        for symbol, atr_value in atr_data.items():
            price_info = price_data.get(symbol, {})
            price = price_info.get("last", 0) if isinstance(price_info, dict) else 0
            if price == 0:
                continue
                
            atr_pct = (float(atr_value) / price) * 100
            
            if atr_pct < 0.5:
                # 低波动率,盘整期
                scores.append(-50)  # 负分降低交易意愿
                reasons.append(f"ATR={atr_pct:.2f}%(盘整)")
            elif atr_pct > 3:
                # 高波动率,高风险
                scores.append(-30)
                reasons.append(f"ATR={atr_pct:.2f}%(高风险)")
            else:
                # 正常波动率
                scores.append(20)
                reasons.append(f"ATR={atr_pct:.2f}%(正常)")
        
        avg_score = sum(scores) / len(scores) if scores else 0
        reason = "; ".join(reasons) if reasons else "ATR数据不足"
        return avg_score, reason
    
    def _analyze_trend_strength(self, indicators: Dict) -> Tuple[float, str]:
        """
        ADX趋势强度分析
        
        规则:
        - ADX < 20 → 无趋势/弱趋势
        - 20 <= ADX < 40 → 中等趋势
        - ADX >= 40 → 强趋势
        
        Returns:
            (评分 0~100, 理由)
        """
        scores = []
        reasons = []
        
        adx_data = indicators.get("adx", {})
        
        for symbol, adx_value in adx_data.items():
            adx = float(adx_value)
            
            if adx < 20:
                # 无趋势
                scores.append(0)
                reasons.append(f"ADX={adx:.1f}(无趋势)")
            elif adx < 40:
                # 中等趋势
                score = (adx - 20) * 2.5  # 20->0, 40->50
                scores.append(score)
                reasons.append(f"ADX={adx:.1f}(中等)")
            else:
                # 强趋势
                score = min(100, 50 + (adx - 40) * 2)
                scores.append(score)
                reasons.append(f"ADX={adx:.1f}(强势)")
        
        avg_score = sum(scores) / len(scores) if scores else 0
        reason = "; ".join(reasons) if reasons else "ADX数据不足"
        return avg_score, reason
    
'''
    
    # 插入代码
    lines.insert(insert_line, new_methods)
    
    # 写回文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    
    print(f"✅ 成功插入ATR和ADX方法")
    print(f"   插入位置: 第{insert_line}行之前")
    print(f"   新增行数: {len(new_methods.splitlines())}")
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("向trend_analyzer.py添加ATR和ADX分析方法")
    print("=" * 60)
    
    success = insert_atr_adx_methods()
    
    if success:
        print("\n" + "=" * 60)
        print("✅ 修改完成!")
        print("=" * 60)
    else:
        print("\n" + "=" * 60)
        print("❌ 修改失败!")
        print("=" * 60)
