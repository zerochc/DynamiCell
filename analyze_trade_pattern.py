#!/usr/bin/env python3
"""
分析频繁开平仓问题的脚本
提取11:33-11:50时间段的交易记录，分析BUY和SELL模式
"""
import re
from datetime import datetime
from collections import defaultdict

LOG_FILE = r"d:\code\DynamiCell\python\valuecell\logs\server.log"
OUTPUT_FILE = r"C:\Users\huoli\.gemini\antigravity\brain\39bddf2c-f67c-484f-8eea-4cc656ef7121\trade_analysis.md"

def parse_log():
    """解析日志文件，提取交易模式"""
    trades = []
    ai_predictions = []
    conflict_resolutions = []
    
    with open(LOG_FILE, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    # 提取11:33-11:50之间的交易指令
    for i, line in enumerate(lines):
        # 时间过滤：11:33-11:50
        time_match = re.search(r'2026-01-21 11:([3-4]\d):(\d+\.\d+)', line)
        if not time_match:
            continue
        
        minute = int(time_match.group(1))
        if minute < 33 or minute > 50:
            continue
            
        timestamp = time_match.group(0)
        
        # 提取交易指令
        if 'Instruction 0: SOL/USDT' in line:
            match = re.search(r'Instruction 0: SOL/USDT (BUY|SELL) qty=([\d.]+)', line)
            if match:
                trades.append({
                    'timestamp': timestamp,
                    'action': match.group(1),
                    'quantity': float(match.group(2)),
                    'context': []
                })
                
                # 向前查找上下文（最多50行）
                for j in range(max(0, i-50), i):
                    if 'AI Prediction:' in lines[j]:
                        trades[-1]['context'].append(lines[j].strip())
                    if 'rationale' in lines[j].lower():
                        trades[-1]['context'].append(lines[j].strip())
                    if 'Conflict Resolution' in lines[j]:
                        trades[-1]['context'].append(lines[j].strip())
                    if 'Grid strategy generated' in lines[j]:
                        trades[-1]['context'].append(lines[j].strip())
        
        # 提取AI预测
        if 'AI Prediction:' in line:
            match = re.search(r'AI Prediction: (\w+) \(confidence: ([\d.]+), mode: (\w+)\)', line)
            if match:
                ai_predictions.append({
                    'timestamp': timestamp,
                    'prediction': match.group(1),
                    'confidence': float(match.group(2)),
                    'mode': match.group(3)
                })
                
                # 查找rationale
                for j in range(i, min(len(lines), i+5)):
                    if 'Rationale:' in lines[j]:
                        ai_predictions[-1]['rationale'] = lines[j].split('Rationale:')[1].strip()
                        break
        
        # 提取冲突解决信息
        if 'Conflict Resolution' in line:
            conflict_resolutions.append({
                'timestamp': timestamp,
                'resolution': line.strip()
            })
    
    return trades, ai_predictions, conflict_resolutions

def generate_report(trades, ai_predictions, conflict_resolutions):
    """生成分析报告"""
    report = []
    report.append("# 频繁开平仓问题分析报告\n")
    report.append("## 问题概述\n")
    report.append("- **时间段**: 2026-01-21 11:33-11:50")
    report.append("- **交易对**: SOL/USDT")
    report.append(f"- **交易次数**: {len(trades)}")
    report.append(f"- **AI预测次数**: {len(ai_predictions)}\n")
    
    # 统计BUY和SELL
    buy_count = sum(1 for t in trades if t['action'] == 'BUY')
    sell_count = sum(1 for t in trades if t['action'] == 'SELL')
    report.append("## 交易统计\n")
    report.append(f"- **BUY操作**: {buy_count}次")
    report.append(f"- **SELL操作**: {sell_count}次")
    report.append(f"- **BUY/SELL比例**: {buy_count}:{sell_count}\n")
    
    # 分析交易模式
    report.append("## 交易模式分析\n")
    if len(trades) > 0:
        report.append("### 时间序列\n")
        report.append("| 时间 | 操作 | 数量 |")
        report.append("|------|------|------|")
        for t in trades:
            report.append(f"| {t['timestamp']} | {t['action']} | {t['quantity']:.4f} |")
        report.append("\n")
        
        # 检测交替模式
        alternating = True
        for i in range(len(trades) - 1):
            if trades[i]['action'] == trades[i+1]['action']:
                alternating = False
                break
        
        if alternating:
            report.append("⚠️ **发现频繁交替模式**: BUY和SELL操作完全交替出现\n")
        else:
            report.append("✓ 交易模式正常，存在连续的BUY或SELL操作\n")
    
    # AI预测分析
    report.append("## AI决策分析\n")
    if ai_predictions:
        report.append("### AI预测记录\n")
        for pred in ai_predictions:
            report.append(f"**{pred['timestamp']}**")
            report.append(f"- 预测: {pred['prediction']}")
            report.append(f"- 置信度: {pred['confidence']}")
            report.append(f"- 模式: {pred['mode']}")
            if 'rationale' in pred:
                report.append(f"- 理由: {pred['rationale']}")
            report.append("")
    
    # 冲突解决分析
    report.append("## 冲突解决分析\n")
    cached_count = sum(1 for c in conflict_resolutions if 'Cached prediction' in c['resolution'])
    no_conflict_count = sum(1 for c in conflict_resolutions if 'No conflict' in c['resolution'])
    
    report.append(f"- **使用缓存预测**: {cached_count}次")
    report.append(f"- **无冲突**: {no_conflict_count}次")
    report.append(f"- **总计**: {len(conflict_resolutions)}次\n")
    
    if cached_count > 0:
        report.append("### 缓存预测详情\n")
        for c in conflict_resolutions:
            if 'Cached prediction' in c['resolution']:
                report.append(f"- {c['timestamp']}: {c['resolution']}")
        report.append("")
    
    # 详细交易记录
    report.append("## 详细交易记录\n")
    for i, t in enumerate(trades):
        report.append(f"### 交易 #{i+1}: {t['action']}\n")
        report.append(f"- **时间**: {t['timestamp']}")
        report.append(f"- **数量**: {t['quantity']:.10f}")
        if t['context']:
            report.append("- **上下文**:")
            for ctx in t['context']:
                report.append(f"  - {ctx}")
        report.append("")
    
    # 问题诊断
    report.append("## 问题诊断\n")
    
    if len(trades) > 10 and alternating:
        report.append("### 🔴 发现严重问题：频繁开平仓循环\n")
        report.append("**症状**:")
        report.append("1. BUY和SELL操作完全交替")
        report.append("2. 每个周期都在开仓后立即平仓")
        report.append("3. 持续多个周期\n")
        
        report.append("**可能原因**:")
        report.append("1. **网格策略逻辑问题**: 网格可能在每次价格变动时触发反向操作")
        report.append("2. **AI预测与网格冲突**: AI预测方向与网格策略方向不一致")
        report.append("3. **杠杆配置错误**: SELL使用10x杠杆，BUY仅使用1x杠杆")
        
        # 检查杠杆问题
        sell_leverages = []
        buy_leverages = []
        for t in trades:
            for ctx in t['context']:
                if 'lev=' in ctx:
                    lev_match = re.search(r'lev=([\d.]+)', ctx)
                    if lev_match:
                        lev = float(lev_match.group(1))
                        if t['action'] == 'SELL':
                            sell_leverages.append(lev)
                        else:
                            buy_leverages.append(lev)
        
        if sell_leverages and buy_leverages:
            avg_sell_lev = sum(sell_leverages) / len(sell_leverages)
            avg_buy_lev = sum(buy_leverages) / len(buy_leverages)
            report.append(f"4. **杠杆不对称**: 平均SELL杠杆={avg_sell_lev:.1f}x, 平均BUY杠杆={avg_buy_lev:.1f}x\n")
        
        report.append("**建议修复**:")
        report.append("1. 检查网格策略的触发条件，避免每个周期都触发")
        report.append("2. 优化冲突解决逻辑，确保AI预测和网格策略方向一致")
        report.append("3. 统一开仓和平仓的杠杆配置")
        report.append("4. 增加冷却期，避免连续反向操作")
    else:
        report.append("### ✓ 交易模式正常\n")
        report.append("未发现明显的频繁开平仓问题\n")
    
    return '\n'.join(report)

if __name__ == '__main__':
    print("开始分析日志...")
    trades, ai_predictions, conflict_resolutions = parse_log()
    
    print(f"提取到 {len(trades)} 条交易记录")
    print(f"提取到 {len(ai_predictions)} 条AI预测")
    print(f"提取到 {len(conflict_resolutions)} 条冲突解决记录")
    
    report = generate_report(trades, ai_predictions, conflict_resolutions)
    
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        f.write(report)
    
    print(f"\n分析报告已生成: {OUTPUT_FILE}")
    print("\n=== 摘要 ===")
    print(f"交易次数: {len(trades)}")
    print(f"BUY: {sum(1 for t in trades if t['action'] == 'BUY')}")
    print(f"SELL: {sum(1 for t in trades if t['action'] == 'SELL')}")
