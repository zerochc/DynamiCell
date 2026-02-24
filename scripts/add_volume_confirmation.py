#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
脚本: 向trend_analyzer.py添加成交量确认方法
"""

def add_volume_confirmation_method():
    file_path = r'D:\code\DynamiCell\python\valuecell\agents\common\trading\decision\trend_analyzer.py'
    
    # 读取文件
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    # 找到_check_high_risk方法的位置(在它之前插入)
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
    volume_method = '''    def _check_volume_confirmation(self, indicators: Dict) -> Tuple[bool, str]:
        """
        成交量确认机制
        
        规则:
        - 突破时成交量放大 > 20% → 有效突破
        - 突破时成交量萎缩 < -10% → 假突破
        
        Returns:
            (是否确认, 原因)
        """
        volume_data = indicators.get("volume", {})
        price_data = indicators.get("price", {})
        
        if not volume_data:
            return True, "成交量数据不足,默认通过"
        
        for symbol in volume_data:
            if isinstance(volume_data[symbol], dict):
                curr_volume = volume_data[symbol].get("current", 0)
                avg_volume = volume_data[symbol].get("avg_20", 0)  # 20周期均量
            else:
                # 如果只有单个值,假设是当前成交量
                curr_volume = float(volume_data[symbol])
                avg_volume = curr_volume  # 没有历史数据,无法判断
                continue
            
            price_info = price_data.get(symbol, {})
            price_change = price_info.get("change_pct", 0) if isinstance(price_info, dict) else 0
            
            if avg_volume == 0:
                continue
                
            volume_ratio = (curr_volume - avg_volume) / avg_volume * 100
            
            # 价格突破方向与成交量变化
            if abs(price_change) > 1:  # 价格变化>1%才检查
                if volume_ratio > 20:
                    return True, f"放量突破(量增{volume_ratio:.1f}%)"
                elif volume_ratio < -10:
                    return False, f"缩量假突破(量减{abs(volume_ratio):.1f}%)"
        
        return True, "成交量正常"
    
'''
    
    # 插入代码
    lines.insert(insert_line, volume_method)
    
    # 写回文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    
    print(f"✅ 成功添加成交量确认方法")
    print(f"   插入位置: 第{insert_line}行之前")
    print(f"   新增行数: {len(volume_method.splitlines())}")
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("添加成交量确认方法到trend_analyzer.py")
    print("=" * 60)
    
    success = add_volume_confirmation_method()
    
    if success:
        print("\n" + "=" * 60)
        print("✅ 修改完成!")
        print("=" * 60)
    else:
        print("\n" + "=" * 60)
        print("❌ 修改失败!")
        print("=" * 60)
