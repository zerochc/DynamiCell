import re
from datetime import datetime
from collections import defaultdict

# 定义时间范围
start_time = datetime.strptime('2026-02-13 13:00:00', '%Y-%m-%d %H:%M:%S')
end_time = datetime.strptime('2026-02-14 09:57:00', '%Y-%m-%d %H:%M:%S')

# 读取两个日志文件
log_files = [
    r'D:\code\DynamiCell\python\valuecell\logs\temp_extract\server_2026-02-13.log',
    r'D:\code\DynamiCell\python\valuecell\logs\server_2026-02-14.log'
]

all_events = []

for log_file in log_files:
    try:
        with open(log_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        for line in lines:
            # 提取时间戳
            time_match = re.search(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
            if not time_match:
                continue
            
            timestamp_str = time_match.group(1)
            timestamp = datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S')
            
            # 只处理时间范围内的日志
            if timestamp < start_time or timestamp > end_time:
                continue
            
            # 提取关键事件
            if 'TIER' in line and 'TP]' in line:
                tier_match = re.search(r'\[TIER (\d+) TP\]', line)
                pnl_match = re.search(r'pnl=([\d.]+)%', line)
                if tier_match and pnl_match:
                    all_events.append({
                        'time': timestamp_str,
                        'type': f'TIER_{tier_match.group(1)}_TP',
                        'pnl': float(pnl_match.group(1))
                    })
            
            elif 'FULL CLOSE' in line:
                all_events.append({
                    'time': timestamp_str,
                    'type': 'FULL_CLOSE',
                    'detail': 'All tiers completed'
                })
            
            elif 'Max concurrent positions' in line and 'reached' in line:
                count_match = re.search(r'current: (\d+)', line)
                all_events.append({
                    'time': timestamp_str,
                    'type': 'MAX_POSITION_LIMIT',
                    'count': int(count_match.group(1)) if count_match else 0
                })
            
            elif 'Open cooldown active' in line:
                elapsed_match = re.search(r'elapsed: ([\d.]+)s', line)
                all_events.append({
                    'time': timestamp_str,
                    'type': 'OPEN_COOLDOWN',
                    'elapsed': int(float(elapsed_match.group(1))) if elapsed_match else 0
                })
            
            elif 'Created TradeInstruction' in line and 'BUY' in line and 'SELL' not in line:
                all_events.append({
                    'time': timestamp_str,
                    'type': 'OPEN_LONG'
                })
            
            elif 'TRAILING STOP' in line:
                all_events.append({
                    'time': timestamp_str,
                    'type': 'TRAILING_STOP'
                })
    except FileNotFoundError:
        print(f'File not found: {log_file}')
        continue
    except Exception as e:
        print(f'Error reading {log_file}: {e}')
        continue

# 统计
print('===== P0 FIXES PERFORMANCE (2026-02-13 13:00 to 2026-02-14 09:57) =====')
print(f'Total Events: {len(all_events)}')
print()

# 按类型统计
type_counts = defaultdict(int)
for event in all_events:
    type_counts[event['type']] += 1

print('Event Type Distribution:')
for event_type, count in sorted(type_counts.items()):
    print(f'  {event_type}: {count}')

# Tier止盈PnL统计
print()
tier_pnls = defaultdict(list)
for event in all_events:
    if 'TIER' in event['type'] and 'pnl' in event:
        tier_pnls[event['type']].append(event['pnl'])

if tier_pnls:
    print('Tier Take-Profit PnL Details:')
    for tier_type in ['TIER_1_TP', 'TIER_2_TP', 'TIER_3_TP', 'TIER_4_TP']:
        if tier_type in tier_pnls:
            pnls = tier_pnls[tier_type]
            print(f'  {tier_type}:')
            print(f'    Count: {len(pnls)}')
            print(f'    Avg PnL: {sum(pnls)/len(pnls):.2f}%')
            print(f'    Min PnL: {min(pnls):.2f}%')
            print(f'    Max PnL: {max(pnls):.2f}%')

# 风控效果统计
print()
print('Risk Control Triggers:')
print(f'  Full Close (Tier 4+): {type_counts.get("FULL_CLOSE", 0)}')
print(f'  Max Position Limit: {type_counts.get("MAX_POSITION_LIMIT", 0)}')
print(f'  Open Cooldown: {type_counts.get("OPEN_COOLDOWN", 0)}')
print(f'  Trailing Stop: {type_counts.get("TRAILING_STOP", 0)}')

# 开仓次数
open_count = type_counts.get('OPEN_LONG', 0)
close_count = sum(type_counts.get(f'TIER_{i}_TP', 0) for i in range(1, 5)) + type_counts.get('FULL_CLOSE', 0) + type_counts.get('TRAILING_STOP', 0)
print()
print(f'Open/Close Comparison:')
print(f'  Total Opens: {open_count}')
print(f'  Total Closes: {close_count}')
print(f'  Difference: {open_count - close_count}')

# 前5个和后5个事件
if len(all_events) > 0:
    print()
    print('First 5 Events:')
    for event in all_events[:5]:
        print(f'  {event["time"]} - {event["type"]}')

    print()
    print('Last 5 Events:')
    for event in all_events[-5:]:
        print(f'  {event["time"]} - {event["type"]}')
