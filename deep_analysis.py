#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
深度分析脚本 - 分析策略表现和问题
"""
import re
from datetime import datetime
from collections import defaultdict, Counter

LOG_FILE = r"D:\code\DynamiCell\python\valuecell\logs\server.log"
OUTPUT_REPORT = r"D:\code\DynamiCell\strategy_review_report.md"

# 时间范围
START_TIME = datetime(2026, 2, 4, 7, 52, 0)  # UTC
END_TIME = datetime(2026, 2, 5, 13, 0, 0)

def parse_timestamp(line):
    match = re.match(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
    if match:
        try:
            return datetime.strptime(match.group(1), '%Y-%m-%d %H:%M:%S')
        except:
            return None
    return None

def extract_trend_score(line):
    """提取趋势分值"""
    raw_match = re.search(r'raw=([\-\d\.]+)', line)
    smoothed_match = re.search(r'smoothed=([\-\d\.]+)', line)
    regime_match = re.search(r'regime=(\w+)', line)
    mode_match = re.search(r'mode=(\w+)', line)
    
    return {
        'raw': float(raw_match.group(1)) if raw_match else None,
        'smoothed': float(smoothed_match.group(1)) if smoothed_match else None,
        'regime': regime_match.group(1) if regime_match else None,
        'mode': mode_match.group(1) if mode_match else None
    }

def extract_pnl_info(line):
    """提取盈亏信息"""
    pnl_match = re.search(r'pnl=([\-\d\.]+)%', line)
    price_match = re.search(r'mark_px=([\d\.]+)', line)
    avg_px_match = re.search(r'avg_px=([\d\.]+)', line)
    
    return {
        'pnl': float(pnl_match.group(1)) if pnl_match else None,
        'mark_px': float(price_match.group(1)) if price_match else None,
        'avg_px': float(avg_px_match.group(1)) if avg_px_match else None
    }

def main():
    print("开始深度分析...")
    
    # 数据收集
    trend_changes = []  # 模式切换
    price_pnl_records = []  # 价格和盈亏记录
    stop_loss_events = []  # 止损事件
    trailing_stop_events = []  # 追踪止损事件
    
    # 统计数据
    regime_stats = Counter()
    mode_stats = Counter()
    
    with open(LOG_FILE, 'r', encoding='utf-8') as f:
        current_trend = None
        prev_regime = None
        prev_mode = None
        
        for line in f:
            ts = parse_timestamp(line)
            if ts is None or ts < START_TIME or ts > END_TIME:
                continue
            
            # 趋势分析
            if 'TrendAnalyzer:' in line and 'regime=' in line:
                trend_info = extract_trend_score(line)
                regime = trend_info['regime']
                mode = trend_info['mode']
                
                regime_stats[regime] += 1
                mode_stats[mode] += 1
                
                # 检测模式切换
                if prev_regime and (regime != prev_regime or mode != prev_mode):
                    trend_changes.append({
                        'time': ts,
                        'from_regime': prev_regime,
                        'to_regime': regime,
                        'from_mode': prev_mode,
                        'to_mode': mode,
                        'raw': trend_info['raw'],
                        'smoothed': trend_info['smoothed']
                    })
                
                prev_regime = regime
                prev_mode = mode
            
            # 盈亏记录
            if 'mark_px=' in line and 'pnl=' in line:
                pnl_info = extract_pnl_info(line)
                if pnl_info['pnl'] is not None:
                    price_pnl_records.append({
                        'time': ts,
                        **pnl_info
                    })
            
            # 止损事件
            if 'TRAILING STOP' in line:
                trailing_match = re.search(r'peak=([\d\.]+)%.*current=([\d\.]+)%.*drawdown=([\d\.]+)%', line)
                if trailing_match:
                    trailing_stop_events.append({
                        'time': ts,
                        'peak': float(trailing_match.group(1)),
                        'current': float(trailing_match.group(2)),
                        'drawdown': float(trailing_match.group(3))
                    })
            
            if 'STOP LOSS HIT' in line:
                stop_loss_events.append({
                    'time': ts,
                    'line': line.strip()
                })
    
    # 生成报告
    with open(OUTPUT_REPORT, 'w', encoding='utf-8') as f:
        f.write("# 交易策略复盘报告\n\n")
        f.write(f"**分析时间段**: 2026-02-04 15:52 至 2026-02-05 13:00 (UTC+8)\n\n")
        f.write("---\n\n")
        
        # 1. 市场状态统计
        f.write("## 1. 市场状态与策略模式统计\n\n")
        f.write("### 市场状态分布\n\n")
        total_samples = sum(regime_stats.values())
        for regime, count in regime_stats.most_common():
            pct = (count / total_samples * 100) if total_samples > 0 else 0
            f.write(f"- **{regime}**: {count}次 ({pct:.1f}%)\n")
        
        f.write("\n### 策略模式分布\n\n")
        for mode, count in mode_stats.most_common():
            pct = (count / total_samples * 100) if total_samples > 0 else 0
            mode_cn = "顺势网格" if "follow" in mode else "逆势网格"
            f.write(f"- **{mode_cn}** ({mode}): {count}次 ({pct:.1f}%)\n")
        
        # 2. 趋势切换分析
        f.write(f"\n## 2. 趋势/模式切换分析\n\n")
        f.write(f"**总切换次数**: {len(trend_changes)}次\n\n")
        
        if trend_changes:
            f.write("### 重要切换事件（前10次）\n\n")
            for i, change in enumerate(trend_changes[:10], 1):
                time_str = (change['time'] + pd.Timedelta(hours=8)).strftime('%m-%d %H:%M')
                f.write(f"{i}. **{time_str}**: ")
                f.write(f"{change['from_regime']} → {change['to_regime']}, ")
                f.write(f"模式: {change['from_mode']} → {change['to_mode']}, ")
                f.write(f"分数: {change['raw']:.1f} (平滑: {change['smoothed']:.1f})\n")
        
        # 3. 盈亏分析
        f.write(f"\n## 3. 盈亏表现分析\n\n")
        if price_pnl_records:
            pnls = [r['pnl'] for r in price_pnl_records]
            f.write(f"- **最大盈利**: {max(pnls):.2f}%\n")
            f.write(f"- **最大亏损**: {min(pnls):.2f}%\n")
            f.write(f"- **平均盈亏**: {sum(pnls)/len(pnls):.2f}%\n")
            f.write(f"- **盈亏波动**: {max(pnls) - min(pnls):.2f}%\n")
            
            # 统计盈亏分布
            profit_count = len([p for p in pnls if p > 0])
            loss_count = len([p for p in pnls if p < 0])
            neutral_count = len([p for p in pnls if p == 0])
            
            f.write(f"\n### 盈亏分布\n\n")
            f.write(f"- **盈利周期**: {profit_count}次 ({profit_count/len(pnls)*100:.1f}%)\n")
            f.write(f"- **亏损周期**: {loss_count}次 ({loss_count/len(pnls)*100:.1f}%)\n")
            f.write(f"- **持平周期**: {neutral_count}次\n")
        
        # 4. 止损分析
        f.write(f"\n## 4. 止损机制分析\n\n")
        f.write(f"- **追踪止损触发次数**: {len(trailing_stop_events)}次\n")
        f.write(f"- **硬止损触发次数**: {len(stop_loss_events)}次\n")
        
        if trailing_stop_events:
            f.write(f"\n### 追踪止损详情\n\n")
            for i, event in enumerate(trailing_stop_events[:5], 1):
                time_str = (event['time'] + pd.Timedelta(hours=8)).strftime('%m-%d %H:%M')
                f.write(f"{i}. **{time_str}**: 峰值{event['peak']:.2f}% → 当前{event['current']:.2f}% (回撤{event['drawdown']:.2f}%)\n")
        
        # 5. 价格走势
        f.write(f"\n## 5. 价格走势概览\n\n")
        if price_pnl_records:
            prices = [r['mark_px'] for r in price_pnl_records if r['mark_px']]
            if prices:
                f.write(f"- **价格区间**: {min(prices):.2f} ~ {max(prices):.2f} USDT\n")
                f.write(f"- **价格波动**: {((max(prices) - min(prices))/min(prices)*100):.2f}%\n")
        
        # 6. 关键问题识别
        f.write(f"\n## 6. 策略问题分析\n\n")
        f.write("### 🔴 识别到的关键问题\n\n")
        
        # 问题1: 模式切换频繁
        if len(trend_changes) > 50:
            f.write(f"1. **策略模式切换过于频繁** ({len(trend_changes)}次)\n")
            f.write("   - 可能导致: 频繁开平仓，增加交易成本\n")
            f.write("   - 建议: 增加模式切换的cooldown时间或阈值\n\n")
        
        # 问题2: 止损过多
        if len(trailing_stop_events) > 10:
            f.write(f"2. **追踪止损触发过多** ({len(trailing_stop_events)}次)\n")
            f.write("   - 可能导致: 过早平仓，错失反弹机会\n")
            f.write("   - 建议: 调整追踪止损的回撤阈值\n\n")
        
        # 问题3: 盈利不稳定
        if price_pnl_records:
            pnl_std = (max(pnls) - min(pnls)) / 2
            if pnl_std > 5:
                f.write(f"3. **盈亏波动过大** (波动范围{max(pnls) - min(pnls):.2f}%)\n")
                f.write("   - 可能导致: 账户风险增加\n")
                f.write("   - 建议: 优化仓位管理，降低单次交易金额\n\n")
        
        # 问题4: 趋势判断准确性
        if regime_stats.get('ranging', 0) > regime_stats.get('trending_up', 0) + regime_stats.get('trending_down', 0):
            f.write("4. **市场大部分时间判断为震荡**\n")
            f.write("   - 可能导致: 逆势网格在实际趋势中逆势交易\n")
            f.write("   - 建议: 优化趋势识别算法，提高趋势捕捉灵敏度\n\n")
        
        f.write("\n---\n\n")
        f.write("## 7. 核心策略改进建议\n\n")
        f.write("1. **优化趋势识别**: 当前趋势判断可能滞后，需要更灵敏的指标组合\n")
        f.write("2. **减少模式切换**: 增加模式切换的确认机制，避免频繁切换\n")
        f.write("3. **调整止损策略**: 平衡保护利润和避免过早平仓\n")
        f.write("4. **仓位动态管理**: 根据市场波动性调整仓位大小\n")
        f.write("5. **设置最小持仓时间**: 避免开仓后立即平仓\n")
    
    print(f"报告已生成: {OUTPUT_REPORT}")
    print(f"- 模式切换: {len(trend_changes)}次")
    print(f"- 追踪止损: {len(trailing_stop_events)}次")
    print(f"- 盈亏记录: {len(price_pnl_records)}条")

if __name__ == "__main__":
    import pandas as pd
    main()
