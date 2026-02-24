#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
日志分析脚本 - 提取交易相关信息
"""
import re
from datetime import datetime
from collections import defaultdict

LOG_FILE = r"D:\code\DynamiCell\python\valuecell\logs\server.log"
OUTPUT_FILE = r"D:\code\DynamiCell\trade_analysis.txt"

# 时间范围：2026-02-04 15:52:00 (UTC+8) = 2026-02-04 07:52:00 (UTC) 到现在
START_TIME = datetime(2026, 2, 4, 7, 52, 0)  # UTC时间
END_TIME = datetime(2026, 2, 5, 13, 0, 0)  # 当前时间对应的UTC

def parse_timestamp(line):
    """从日志行中提取时间戳"""
    match = re.match(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
    if match:
        try:
            # 日志时间是UTC时间
            return datetime.strptime(match.group(1), '%Y-%m-%d %H:%M:%S')
        except:
            return None
    return None

def main():
    print("开始分析日志...")
    
    # 存储关键信息
    trend_analysis = []
    position_info = []
    execution_results = []
    price_data = []
    stop_loss_events = []
    
    with open(LOG_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            ts = parse_timestamp(line)
            if ts is None:
                continue
            
            # 只处理时间范围内的日志
            if ts < START_TIME:
                continue
            if ts > END_TIME:
                break
            
            # 提取趋势分析
            if 'TrendAnalyzer:' in line and ('raw=' in line or 'smoothed=' in line):
                trend_analysis.append(line.strip())
            
            # 提取持仓信息
            if 'Position' in line and 'qty=' in line:
                position_info.append(line.strip())
            
            # 提取盈亏检查
            if 'mark_px=' in line and 'pnl=' in line:
                price_data.append(line.strip())
            
            # 提取止损止盈事件
            if any(keyword in line for keyword in ['TRAILING', 'STOP LOSS', 'TAKE PROFIT']):
                stop_loss_events.append(line.strip())
            
            # 提取执行结果
            if 'ExecutionGateway returned' in line:
                execution_results.append(line.strip())
    
    # 输出到文件
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        f.write("=" * 80 + "\n")
        f.write("交易日志分析报告\n")
        f.write(f"时间范围: 2026-02-04 15:52 (UTC+8) 至 2026-02-05 13:00 (UTC+8)\n")
        f.write("=" * 80 + "\n\n")
        
        f.write(f"\n{'='*80}\n")
        f.write(f"1. 趋势分析记录 (共{len(trend_analysis)}条)\n")
        f.write(f"{'='*80}\n")
        for item in trend_analysis:
            f.write(item + "\n")
        
        f.write(f"\n{'='*80}\n")
        f.write(f"2. 持仓信息 (共{len(position_info)}条)\n")
        f.write(f"{'='*80}\n")
        for item in position_info:
            f.write(item + "\n")
        
        f.write(f"\n{'='*80}\n")
        f.write(f"3. 价格与盈亏数据 (共{len(price_data)}条)\n")
        f.write(f"{'='*80}\n")
        for item in price_data:
            f.write(item + "\n")
        
        f.write(f"\n{'='*80}\n")
        f.write(f"4. 止损止盈事件 (共{len(stop_loss_events)}条)\n")
        f.write(f"{'='*80}\n")
        for item in stop_loss_events:
            f.write(item + "\n")
        
        f.write(f"\n{'='*80}\n")
        f.write(f"5. 交易执行结果 (共{len(execution_results)}条)\n")
        f.write(f"{'='*80}\n")
        for item in execution_results:
            f.write(item + "\n")
    
    print(f"分析完成！")
    print(f"- 趋势分析: {len(trend_analysis)}条")
    print(f"- 持仓信息: {len(position_info)}条")
    print(f"- 价格与盈亏: {len(price_data)}条")
    print(f"- 止损止盈事件: {len(stop_loss_events)}条")
    print(f"- 交易执行: {len(execution_results)}条")
    print(f"\n结果已保存到: {OUTPUT_FILE}")

if __name__ == "__main__":
    main()
