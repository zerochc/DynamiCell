#!/usr/bin/env python3
"""
分析2026-01-23 21:29以后的频繁开平仓问题
逐个周期分析交易指令
"""

import re
from datetime import datetime
from collections import defaultdict

log_file = r"d:\code\DynamiCell\python\valuecell\logs\server.log"
start_time = "2026-01-23 21:29"
end_time = "2026-01-23 21:40"

# 提取关键信息的正则表达式
patterns = {
    'timestamp': r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})',
    'ai_prediction': r'AI Prediction.*?:(.*?)\(confidence: ([\d.]+)',
    'grid_instructions': r'Grid strategy generated (\d+) instructions',
    'conflict_resolution': r'Conflict Resolution.*?:(.*?)$',
    'instruction': r'Instruction \d+: ([\w/]+) (BUY|SELL) qty=([\d.]+)',
    'position': r'Position ([\w/]+): qty=([-\d.]+), avg_px=([\d.]+)',
    'tp_sl_check': r'TP/SL Check: ([\w/]+) qty=([-\d.]+) mark_px=([\d.]+) avg_px=([\d.]+).*?pnl=([-\d.]+)%',
}

# 按周期组织数据
cycles = defaultdict(lambda: {
    'timestamp': None,
    'ai_prediction': None,
    'position_before': None,
    'tp_sl_check': None,
    'grid_count': 0,
    'conflict_resolution': None,
    'instructions': [],
})

current_cycle_key = None

print(f"分析时间段: {start_time} - {end_time}\n")
print("="*80)

try:
    with open(log_file, 'r', encoding='utf-8') as f:
        for line in f:
            # 提取时间戳
            ts_match = re.search(patterns['timestamp'], line)
            if not ts_match:
                continue
            
            ts = ts_match.group(1)
            
            # 只处理目标时间段
            if ts < start_time or ts > end_time:
                continue
            
            # 使用分钟作为周期key
            cycle_key = ts[:16]  # YYYY-MM-DD HH:MM
            
            if cycle_key not in cycles:
                current_cycle_key = cycle_key
                cycles[cycle_key]['timestamp'] = ts
            
            # 提取AI预测
            if 'AI Prediction' in line:
                match = re.search(patterns['ai_prediction'], line)
                if match:
                    cycles[cycle_key]['ai_prediction'] = {
                        'regime': match.group(1).strip(),
                        'confidence': float(match.group(2))
                    }
            
            # 提取持仓信息
            if 'Position' in line and 'qty=' in line:
                match = re.search(patterns['position'], line)
                if match:
                    cycles[cycle_key]['position_before'] = {
                        'symbol': match.group(1),
                        'qty': float(match.group(2)),
                        'avg_px': float(match.group(3))
                    }
            
            # 提取TP/SL检查
            if 'TP/SL Check:' in line:
                match = re.search(patterns['tp_sl_check'], line)
                if match:
                    cycles[cycle_key]['tp_sl_check'] = {
                        'symbol': match.group(1),
                        'qty': float(match.group(2)),
                        'mark_px': float(match.group(3)),
                        'avg_px': float(match.group(4)),
                        'pnl': float(match.group(5))
                    }
            
            # 提取网格指令数量
            if 'Grid strategy generated' in line:
                match = re.search(patterns['grid_instructions'], line)
                if match:
                    cycles[cycle_key]['grid_count'] = int(match.group(1))
            
            # 提取冲突解决
            if 'Conflict Resolution' in line:
                match = re.search(patterns['conflict_resolution'], line)
                if match:
                    cycles[cycle_key]['conflict_resolution'] = match.group(1).strip()
            
            # 提取具体指令
            if 'Instruction 0:' in line:
                match = re.search(patterns['instruction'], line)
                if match:
                    cycles[cycle_key]['instructions'].append({
                        'symbol': match.group(1),
                        'side': match.group(2),
                        'qty': float(match.group(3))
                    })

    # 按时间排序并输出
    print("\n逐周期分析：\n")
    for cycle_key in sorted(cycles.keys()):
        data = cycles[cycle_key]
        print(f"\n{'='*80}")
        print(f"周期: {cycle_key}")
        print(f"时间: {data['timestamp']}")
        print(f"{'-'*80}")
        
        # AI预测
        if data['ai_prediction']:
            ai = data['ai_prediction']
            print(f"AI预测: {ai['regime']} (置信度: {ai['confidence']:.2f})")
        
        # 持仓状态
        if data['position_before']:
            pos = data['position_before']
            direction = "空仓" if pos['qty'] < 0 else "多仓" if pos['qty'] > 0 else "无仓位"
            print(f"持仓: {pos['symbol']} qty={pos['qty']:.4f} ({direction}) avg_px={pos['avg_px']:.2f}")
        
        # TP/SL检查
        if data['tp_sl_check']:
            tp = data['tp_sl_check']
            print(f"TP/SL: mark_px={tp['mark_px']:.2f} pnl={tp['pnl']:.2f}%")
        
        # 网格和冲突解决
        print(f"网格指令数: {data['grid_count']}")
        if data['conflict_resolution']:
            print(f"冲突解决: {data['conflict_resolution']}")
        
        # 最终指令
        if data['instructions']:
            for inst in data['instructions']:
                action = "平空仓" if inst['side'] == 'BUY' else "开空仓" if inst['side'] == 'SELL' else inst['side']
                print(f"执行指令: {inst['symbol']} {action} qty={inst['qty']:.4f}")
        else:
            print("执行指令: 无")
        
    print(f"\n{'='*80}\n")
    print(f"总共分析了 {len(cycles)} 个周期")
    
except FileNotFoundError:
    print(f"错误: 找不到日志文件 {log_file}")
except Exception as e:
    print(f"错误: {e}")
    import traceback
    traceback.print_exc()
