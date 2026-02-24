import re
from collections import defaultdict
from datetime import datetime

def analyze_trading_log(log_file):
    """分析交易日志文件"""
    
    with open(log_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    tp_events = []
    sl_events = []
    pnl_snapshots = []
    
    for line in lines:
        # 提取止盈事件
        if 'TIER' in line and 'TP]' in line:
            match = re.search(r'pnl=([-\d.]+)%', line)
            tier_match = re.search(r'\[TIER (\d+) TP\]', line)
            time_match = re.search(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
            if match and tier_match:
                tp_events.append({
                    'tier': int(tier_match.group(1)),
                    'pnl': float(match.group(1)),
                    'time': time_match.group(1) if time_match else ''
                })
        
        # 提取止损事件
        if ('STOP LOSS' in line or 'EMERGENCY' in line) and 'triggered' in line.lower():
            match = re.search(r'pnl=([-\d.]+)%', line)
            if match:
                sl_events.append({
                    'pnl': float(match.group(1)),
                    'type': 'EMERGENCY' if 'EMERGENCY' in line else 'STOP_LOSS'
                })
        
        # 提取PnL快照
        if 'pnl=' in line and 'TP/SL Check' in line:
            match = re.search(r'pnl=([-\d.]+)%', line)
            lev_match = re.search(r'lev=([\d.]+)x', line)
            if match:
                pnl_snapshots.append({
                    'pnl': float(match.group(1)),
                    'leverage': float(lev_match.group(1)) if lev_match else 10.0
                })
    
    return tp_events, sl_events, pnl_snapshots


def print_statistics(date_str, tp_events, sl_events, pnl_snapshots):
    """打印统计数据"""
    print(f'\n{"="*60}')
    print(f' {date_str} 交易统计')
    print(f'{"="*60}')
    
    # 止盈统计
    print(f'\n[+] 止盈事件: {len(tp_events)} 次')
    if tp_events:
        tier_counts = defaultdict(int)
        tier_pnls = defaultdict(list)
        for event in tp_events:
            tier_counts[event['tier']] += 1
            tier_pnls[event['tier']].append(event['pnl'])
        
        for tier in sorted(tier_counts.keys()):
            avg_pnl = sum(tier_pnls[tier]) / len(tier_pnls[tier])
            print(f'  Tier {tier}: {tier_counts[tier]}次, 平均PnL: {avg_pnl:+.2f}%')
    
    # 止损统计
    print(f'\n[-] 止损事件: {len(sl_events)} 次')
    if sl_events:
        for i, event in enumerate(sl_events, 1):
            print(f'  SL{i}: {event["type"]} at {event["pnl"]:+.2f}%')
    
    # PnL分析
    print(f'\n[DATA] PnL数据点: {len(pnl_snapshots)} 个')
    if pnl_snapshots:
        pnls = [d['pnl'] for d in pnl_snapshots]
        leverages = [d['leverage'] for d in pnl_snapshots]
        
        print(f'  最大PnL: {max(pnls):+.2f}%')
        print(f'  最小PnL: {min(pnls):+.2f}%')
        print(f'  平均PnL: {sum(pnls)/len(pnls):+.2f}%')
        
        # 杠杆分析
        lev_5x = [d['pnl'] for d in pnl_snapshots if 4.5 <= d['leverage'] <= 5.5]
        lev_10x = [d['pnl'] for d in pnl_snapshots if 9.5 <= d['leverage'] <= 10.5]
        
        if lev_5x:
            print(f'\n  5X杠杆数据点: {len(lev_5x)} 个')
            print(f'    平均PnL: {sum(lev_5x)/len(lev_5x):+.2f}%')
            print(f'    最大PnL: {max(lev_5x):+.2f}%')
        
        if lev_10x:
            print(f'\n  10X杠杆数据点: {len(lev_10x)} 个')
            print(f'    平均PnL: {sum(lev_10x)/len(lev_10x):+.2f}%')
            print(f'    最大PnL: {max(lev_10x):+.2f}%')
    
    # 胜率计算
    print(f'\n[WIN RATE] 胜率分析:')
    wins = len(tp_events)
    losses = len(sl_events)
    total = wins + losses
    
    if total > 0:
        win_rate = wins / total
        print(f'  赢: {wins} 次')
        print(f'  输: {losses} 次')
        print(f'  胜率: {win_rate:.1%}')
    
    # 盈亏比
    if tp_events and sl_events:
        avg_win = sum(e['pnl'] for e in tp_events) / len(tp_events)
        avg_loss = abs(sum(e['pnl'] for e in sl_events) / len(sl_events))
        profit_factor = avg_win / avg_loss if avg_loss > 0 else 0
        
        print(f'\n[PROFIT FACTOR] 盈亏比分析:')
        print(f'  平均盈利: {avg_win:+.2f}%')
        print(f'  平均亏损: {-avg_loss:+.2f}%')
        print(f'  盈亏比: {profit_factor:.2f}')


if __name__ == '__main__':
    log_dir = r'D:\code\DynamiCell\python\valuecell\logs\temp_extract'
    
    # 分析2月9日
    tp_09, sl_09, pnl_09 = analyze_trading_log(f'{log_dir}/server_2026-02-09.log')
    print_statistics('2月9日', tp_09, sl_09, pnl_09)
    
    # 分析2月10日
    tp_10, sl_10, pnl_10 = analyze_trading_log(f'{log_dir}/server_2026-02-10.log')
    print_statistics('2月10日', tp_10, sl_10, pnl_10)
    
    # 分析2月11日（今天）
    tp_11, sl_11, pnl_11 = analyze_trading_log(r'D:\code\DynamiCell\python\valuecell\logs\server.log')
    print_statistics('2月11日', tp_11, sl_11, pnl_11)
    
    # 汇总统计
    print(f'\n{"="*60}')
    print(' 汇总统计 (2月9-11日)')
    print(f'{"="*60}')
    
    all_tp = tp_09 + tp_10 + tp_11
    all_sl = sl_09 + sl_10 + sl_11
    all_pnl = pnl_09 + pnl_10 + pnl_11
    
    wins = len(all_tp)
    losses = len(all_sl)
    total = wins + losses
    
    if total > 0:
        win_rate = wins / total
        print(f'\n总交易次数: {total}')
        print(f'胜: {wins} 次')
        print(f'负: {losses} 次')
        print(f'总胜率: {win_rate:.1%}')
        
        if all_tp and all_sl:
            avg_win = sum(e['pnl'] for e in all_tp) / len(all_tp)
            avg_loss = abs(sum(e['pnl'] for e in all_sl) / len(all_sl))
            profit_factor = avg_win / avg_loss if avg_loss > 0 else 0
            
            print(f'\n平均盈利: {avg_win:+.2f}%')
            print(f'平均亏损: {-avg_loss:+.2f}%')
            print(f'盈亏比: {profit_factor:.2f}')
            
            # 凯利公式计算
            kelly_full = (profit_factor * win_rate - (1 - win_rate)) / profit_factor
            kelly_half = kelly_full * 0.5
            
            print(f'\n[KELLY] 凯利公式建议:')
            print(f'  完整凯利: {kelly_full:.1%}')
            print(f'  半凯利: {kelly_half:.1%}')
            print(f'  是否有利: {"YES" if kelly_full > 0 else "NO"}')
        elif all_tp:
            avg_win = sum(e['pnl'] for e in all_tp) / len(all_tp)
            print(f'\n平均盈利: {avg_win:+.2f}%')
            print(f'提示: 暂无止损数据，无法计算完整盈亏比')
