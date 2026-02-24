#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
虚拟盘监控脚本
实时监控优化策略的表现
"""
import re
import time
from datetime import datetime, timedelta
from collections import defaultdict
from pathlib import Path

LOG_FILE = Path(r"D:\code\DynamiCell\python\valuecell\logs\server.log")

class VirtualTradingMonitor:
    def __init__(self):
        self.start_time = datetime.now()
        self.max_loss_triggers = []
        self.tier_tp_triggers = defaultdict(list)
        self.trailing_stop_triggers = []
        self.trades = []
        
        # 去重：记录已处理的事件
        self.seen_events = set()  # 使用 (timestamp, event_type, key_info) 作为唯一标识
        
    def parse_log_line(self, line):
        """解析日志行"""
        ts_match = re.match(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
        if not ts_match:
            return None, None
        
        timestamp = datetime.strptime(ts_match.group(1), '%Y-%m-%d %H:%M:%S')
        
        # 检查单笔最大亏损触发
        if 'MAX LOSS PER TRADE' in line:
            pnl_match = re.search(r'pnl=([\-\d\.]+)%', line)
            if pnl_match:
                return 'max_loss', {'time': timestamp, 'pnl': float(pnl_match.group(1))}
        
        # 检查分层止盈
        for tier in ['TIER 1', 'TIER 2', 'TIER 3']:
            if f'[{tier} TP]' in line:
                pnl_match = re.search(r'pnl=([\d\.]+)%', line)
                if pnl_match:
                    return f'tier{tier[5]}_tp', {'time': timestamp, 'pnl': float(pnl_match.group(1))}
        
        # 检查追踪止损
        if '[TRAILING STOP]' in line:
            peak_match = re.search(r'peak=([\d\.]+)%', line)
            current_match = re.search(r'current=([\d\.]+)%', line)
            if peak_match and current_match:
                return 'trailing_stop', {
                    'time': timestamp,
                    'peak': float(peak_match.group(1)),
                    'current': float(current_match.group(1))
                }
        
        return None, None
    
    def analyze(self):
        """分析日志（只统计启动后的新数据）"""
        if not LOG_FILE.exists():
            print(f"❌ 日志文件不存在: {LOG_FILE}")
            return
        
        with open(LOG_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                event_type, data = self.parse_log_line(line)
                
                if not event_type or not data:
                    continue
                
                # 1. 过滤：只处理启动后的事件
                event_time = data.get('time')
                if event_time and event_time < self.start_time:
                    continue  # 跳过历史数据
                
                # 2. 去重：生成唯一事件ID
                if event_type == 'max_loss':
                    event_id = (event_time.isoformat(), 'max_loss', f"{data['pnl']:.2f}")
                elif event_type and event_type.startswith('tier'):
                    tier = event_type.split('_')[0]
                    event_id = (event_time.isoformat(), event_type, f"{data['pnl']:.2f}")
                elif event_type == 'trailing_stop':
                    event_id = (event_time.isoformat(), 'trailing_stop', f"{data['peak']:.2f}_{data['current']:.2f}")
                else:
                    continue
                
                # 3. 如果已处理过，跳过
                if event_id in self.seen_events:
                    continue
                
                self.seen_events.add(event_id)
                
                # 4. 添加到统计列表
                if event_type == 'max_loss':
                    self.max_loss_triggers.append(data)
                elif event_type and event_type.startswith('tier'):
                    tier = event_type.split('_')[0]
                    self.tier_tp_triggers[tier].append(data)
                elif event_type == 'trailing_stop':
                    self.trailing_stop_triggers.append(data)
    
    def print_report(self):
        """打印监控报告"""
        print("\n" + "="*80)
        print(f"虚拟盘监控报告 (仅统计启动后数据)")
        print(f"监控开始时间: {self.start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"运行时长: {datetime.now() - self.start_time}")
        print(f"已处理事件: {len(self.seen_events)} 个（已去重）")
        print("="*80)
        
        print(f"\n📊 单笔最大亏损触发: {len(self.max_loss_triggers)} 次")
        if self.max_loss_triggers:
            for trigger in self.max_loss_triggers[-5:]:  # 最近5次
                print(f"  {trigger['time']}: pnl={trigger['pnl']:.2f}%")
        
        print(f"\n📈 分层止盈统计:")
        for tier in ['tier1', 'tier2', 'tier3']:
            count = len(self.tier_tp_triggers[tier])
            if count > 0:
                avg_pnl = sum(t['pnl'] for t in self.tier_tp_triggers[tier]) / count
                print(f"  {tier.upper()}: {count} 次, 平均盈利 {avg_pnl:.2f}%")
        
        print(f"\n🔄 追踪止损触发: {len(self.trailing_stop_triggers)} 次")
        if self.trailing_stop_triggers:
            for trigger in self.trailing_stop_triggers[-5:]:
                print(f"  {trigger['time']}: peak={trigger['peak']:.2f}% -> {trigger['current']:.2f}%")
        
        # 总体统计
        total_events = (
            len(self.max_loss_triggers) +
            sum(len(v) for v in self.tier_tp_triggers.values()) +
            len(self.trailing_stop_triggers)
        )
        
        print(f"\n✅ 总事件数: {total_events}")
        
        if total_events > 0:
            print(f"\n💡 实时指标:")
            print(f"  - 严格止损触发率: {len(self.max_loss_triggers)/total_events*100:.1f}%")
            
            tier_total = sum(len(v) for v in self.tier_tp_triggers.values())
            if tier_total > 0:
                print(f"  - 分层止盈触发率: {tier_total/total_events*100:.1f}%")
            
            if len(self.trailing_stop_triggers) > 0:
                print(f"  - 追踪止损触发率: {len(self.trailing_stop_triggers)/total_events*100:.1f}%")

def main():
    """主函数"""
    monitor = VirtualTradingMonitor()
    
    print("🔍 开始监控虚拟盘交易...")
    print(f"日志文件: {LOG_FILE}")
    print("按 Ctrl+C 停止监控\n")
    
    try:
        while True:
            monitor.analyze()
            monitor.print_report()
            
            print(f"\n⏰ 下次刷新: 60秒后...")
            time.sleep(60)
            
            # 清屏（可选）
            # import os
            # os.system('cls' if os.name == 'nt' else 'clear')
    
    except KeyboardInterrupt:
        print("\n\n监控已停止")
        monitor.print_report()

if __name__ == "__main__":
    main()
