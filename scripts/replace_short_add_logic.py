#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
脚本: 替换Short加仓逻辑为动态阈值判断
"""

def replace_short_add_logic():
    file_path = r'D:\code\DynamiCell\python\valuecell\agents\common\trading\decision\grid_composer\grid_composer.py'
    
    # 读取文件
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 查找并替换Short加仓逻辑 (行1049-1076附近)
    old_short_add = '''                if gi_curr > 0 and (not is_spot):
                    # ===============================================
                    # 加仓亏损阈值检查：当pnl亏损超过阈值时禁止加仓
                    # ===============================================
                    add_position_loss_threshold = float(
                        getattr(self._request.trading_config, 'add_position_loss_threshold_pct', -5.0)
                    )
                    # 计算当前pnl（空仓方向相反）
                    pos_for_pnl = context.portfolio.positions.get(symbol)
                    pnl_curr = 0.0
                    if pos_for_pnl:
                        mark_px_curr = float(price_map.get(symbol) or pos_for_pnl.mark_price or 0.0)
                        avg_px_curr = float(pos_for_pnl.avg_price or 0.0)
                        lev_curr = float(getattr(pos_for_pnl, 'leverage', 1.0) or 1.0)
                        if mark_px_curr > 0 and avg_px_curr > 0:
                            # 空仓pnl计算：价格上涨亏损
                            pnl_curr = (avg_px_curr - mark_px_curr) / avg_px_curr * 100.0 * lev_curr
                    
                    if pnl_curr < add_position_loss_threshold:
                        # 亏损过大，禁止加仓
                        logger.warning(
                            f"⛔ {symbol}: Grid short add BLOCKED - pnl={pnl_curr:.2f}% < threshold={add_position_loss_threshold}%. "
                            f"Protecting against excessive loss."
                        )
                        noop_reasons.append(
                            f"{symbol}: Grid short add blocked due to pnl={pnl_curr:.2f}% < {add_position_loss_threshold}%"
                        )
                        continue
                    '''
    
    new_short_add = '''                if gi_curr > 0 and (not is_spot):
                    # ===============================================
                    # 动态加仓逻辑：基于趋势强度和策略模式调整阈值
                    # ===============================================
                    # 计算当前pnl（空仓方向相反）
                    pos_for_pnl = context.portfolio.positions.get(symbol)
                    pnl_curr = 0.0
                    if pos_for_pnl:
                        mark_px_curr = float(price_map.get(symbol) or pos_for_pnl.mark_price or 0.0)
                        avg_px_curr = float(pos_for_pnl.avg_price or 0.0)
                        lev_curr = float(getattr(pos_for_pnl, 'leverage', 1.0) or 1.0)
                        if mark_px_curr > 0 and avg_px_curr > 0:
                            # 空仓pnl计算：价格上涨亏损
                            pnl_curr = (avg_px_curr - mark_px_curr) / avg_px_curr * 100.0 * lev_curr
                    
                    # 获取趋势评分(默认0,表示中性)
                    trend_score_for_check = 0.0
                    
                    # 调用动态加仓判断方法
                    allowed, reason = self._should_allow_grid_add(
                        symbol=symbol,
                        pnl_pct=pnl_curr,
                        trend_score=trend_score_for_check,
                        strategy_mode=self._current_strategy_mode,
                        grid_count=1
                    )
                    
                    if not allowed:
                        logger.warning(f"⛔ {symbol}: Grid short add BLOCKED - {reason}")
                        noop_reasons.append(f"{symbol}: Grid short add blocked - {reason}")
                        continue
                    else:
                        logger.debug(f"✅ {symbol}: Grid short add allowed - {reason}")
                    '''
    
    if old_short_add in content:
        content = content.replace(old_short_add, new_short_add)
        print("✅ 成功替换Short加仓逻辑")
    else:
        print("⚠️ 未找到Short加仓逻辑的精确匹配")
        return False
    
    # 写回文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("替换Short加仓逻辑")
    print("=" * 60)
    
    success = replace_short_add_logic()
    
    if success:
        print("\n" + "=" * 60)
        print("✅ 替换完成!")
        print("=" * 60)
    else:
        print("\n" + "=" * 60)
        print("❌ 替换失败!")
        print("=" * 60)
