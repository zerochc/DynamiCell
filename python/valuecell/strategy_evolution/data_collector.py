#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
数据采集器 (Data Collector)
从日志提取市场数据和交易记录
"""
from datetime import datetime, timedelta
from typing import List, Dict
import re
import os
from loguru import logger

from .config import LOG_FILE_PATH, DATA_COLLECTION_DAYS


class DataCollector:
    """数据采集器"""
    
    def __init__(self, log_path: str = None):
        self.log_path = log_path or LOG_FILE_PATH
    
    def collect_recent_data(self, days: float = None) -> List[Dict]:
        """
        采集最近N天的市场数据
        
        Args:
            days: 天数，默认使用配置值
        
        Returns:
            市场数据列表 [{time, price, trend_score, rsi, ...}, ...]
        """
        days = days or DATA_COLLECTION_DAYS
        cutoff_time = datetime.now() - timedelta(days=days)
        
        logger.info(f"📥 Collecting market data from last {days} days ({cutoff_time})")
        
        data = []
        
        if not os.path.exists(self.log_path):
            logger.warning(f"Log file not found: {self._log_path}")
            return []
        
        try:
            with open(self.log_path, 'r', encoding='utf-8') as f:
                for line in f:
                    # 解析趋势分析日志
                    # 格式: "2026-02-05 14:30:00 |  | 📊 TrendAnalyzer: raw=45.2 → smoothed=42.1, regime=weak_trend..."
                    trend_match = re.search(
                        r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}).*📊 TrendAnalyzer: '
                        r'raw=([\-\d\.]+).*smoothed=([\-\d\.]+).*regime=(\w+)',
                        line
                    )
                    
                    if trend_match:
                        ts_str, raw_score, smoothed_score, regime = trend_match.groups()
                        timestamp = datetime.strptime(ts_str, '%Y-%m-%d %H:%M:%S')
                        
                        if timestamp < cutoff_time:
                            continue
                        
                        # 提取其他指标（如果有）
                        rsi_match = re.search(r'RSI=([\d\.]+)', line)
                        macd_match = re.search(r'MACD柱([+\-])([\d\.]+)', line)
                        
                        data_point = {
                            'time': timestamp,
                            'trend_score': float(smoothed_score),
                            'regime': regime,
                        }
                        
                        if rsi_match:
                            data_point['rsi'] = float(rsi_match.group(1))
                        
                        if macd_match:
                            sign = 1 if macd_match.group(1) == '+' else -1
                            data_point['macd_histogram'] = sign * float(macd_match.group(2))
                        
                        data.append(data_point)
                    
                    # 解析价格数据
                    # 格式: "price.last: 45123.5"
                    price_match = re.search(
                        r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}).*price\.last[:\s]+([\d\.]+)',
                        line
                    )
                    
                    if price_match:
                        ts_str, price = price_match.groups()
                        timestamp = datetime.strptime(ts_str, '%Y-%m-%d %H:%M:%S')
                        
                        if timestamp < cutoff_time:
                            continue
                        
                        # 查找或创建该时间点的数据
                        found = False
                        for dp in data:
                            if abs((dp['time'] - timestamp).total_seconds()) < 60:  # 1分钟内
                                dp['price'] = float(price)
                                found = True
                                break
                        
                        if not found:
                            data.append({
                                'time': timestamp,
                                'price': float(price)
                            })
        
        except Exception as e:
            logger.error(f"Error collecting data: {e}")
        
        # 按时间排序
        data.sort(key=lambda x: x['time'])
        
        logger.info(f"✅ Collected {len(data)} market data points")
        
        return data
    
    def extract_trades(self, days: float = None) -> List[Dict]:
        """
        提取最近N天的交易记录
        
        Returns:
            交易列表 [{entry_time, exit_time, entry_price, exit_price, pnl_pct, ...}, ...]
        """
        days = days or DATA_COLLECTION_DAYS
        cutoff_time = datetime.now() - timedelta(days=days)
        
        logger.info(f"📥 Extracting trades from last {days} days")
        
        trades = []
        
        if not os.path.exists(self.log_path):
            return []
        
        try:
            with open(self.log_path, 'r', encoding='utf-8') as f:
                for line in f:
                    # 解析平仓记录
                    # 格式: "CLOSE_LONG...pnl=8.5%...entry_price=45000...exit_price=48825"
                    close_match = re.search(
                        r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}).*'
                        r'(CLOSE_LONG|CLOSE_SHORT).*'
                        r'pnl=([\-\d\.]+)%',
                        line
                    )
                    
                    if close_match:
                        ts_str, direction, pnl = close_match.groups()
                        timestamp = datetime.strptime(ts_str, '%Y-%m-%d %H:%M:%S')
                        
                        if timestamp < cutoff_time:
                            continue
                        
                        trade = {
                            'exit_time': timestamp,
                            'direction': direction,  # CLOSE_LONG 表示之前是做多
                            'pnl_pct': float(pnl)
                        }
                        
                        # 尝试提取entry_time (如果有)
                        # 这需要从之前的日志中查找对应的开仓记录
                        # 简化处理：估算持仓时长（如果日志中有）
                        
                        trades.append(trade)
        
        except Exception as e:
            logger.error(f"Error extracting trades: {e}")
        
        logger.info(f"✅ Extracted {len(trades)} trades")
        
        return trades
    
    def extract_market_data_from_snapshot(self, snapshot: Dict) -> Dict:
        """
        从市场快照提取数据
        
        Args:
            snapshot: 市场快照字典
        
        Returns:
            标准化的市场数据
        """
        return {
            'time': datetime.now(),
            'price': snapshot.get('price', {}).get('last', 0),
            'trend_score': snapshot.get('trend_score', 0),
            'rsi': snapshot.get('rsi', 50),
            'macd_histogram': snapshot.get('macd_histogram', 0),
            'funding_rate': snapshot.get('funding_rate', 0),
            'oi_velocity': snapshot.get('oi_velocity', 0),
            'capital_flow_score': snapshot.get('capital_flow_score', 0),
            'regime': snapshot.get('regime', 'ranging')
        }
