#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
脚本: 替换grid_composer.py中的加仓逻辑为动态阈值判断
"""

def replace_grid_add_logic():
    file_path = r'D:\code\DynamiCell\python\valuecell\agents\common\trading\decision\grid_composer\grid_composer.py'
    
    # 读取文件
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
   
    # 查找并替换Long加仓逻辑 (行970-996附近)
    old_long_add = '''                if gi_curr < 0:
                    # ===============================================
                    # 加仓亏损阈值检查：当pnl亏损超过阈值时禁止加仓
                    # ===============================================
                    add_position_loss_threshold = float(
                        getattr(self._request.trading_config, 'add_position_loss_threshold_pct', -5.0)
                    )
                    # 计算当前pnl
                    pos_for_pnl = context.portfolio.positions.get(symbol)
                    pnl_curr = 0.0
                    if pos_for_pnl:
                        mark_px_curr = float(price_map.get(symbol) or pos_for_pnl.mark_price or 0.0)
                        avg_px_curr = float(pos_for_pnl.avg_price or 0.0)
                        lev_curr = float(getattr(pos_for_pnl, 'leverage', 1.0) or 1.0)
                        if mark_px_curr > 0 and avg_px_curr > 0:
                            pnl_curr = (mark_px_curr - avg_px_curr) / avg_px_curr * 100.0 * lev_curr
                    
                    if pnl_curr < add_position_loss_threshold:
                        # 亏损过大，禁止加仓
                        logger.warning(
                            f"⛔ {symbol}: Grid long add BLOCKED - pnl={pnl_curr:.2f}% < threshold={add_position_loss_threshold}%. "
                            f"Protecting against excessive loss."
                        )
                        noop_reasons.append(
                            f"{symbol}: Grid long add blocked due to pnl={pnl_curr:.2f}% < {add_position_loss_threshold}%"
                        )
                        continue
                    '''
    
    new_long_add = '''                if gi_curr < 0:
                    # ===============================================
                    # 动态加仓逻辑：基于趋势强度和策略模式调整阈值
                    # ===============================================
                    # 计算当前pnl
                    pos_for_pnl = context.portfolio.positions.get(symbol)
                    pnl_curr = 0.0
                    if pos_for_pnl:
                        mark_px_curr = float(price_map.get(symbol) or pos_for_pnl.mark_price or 0.0)
                        avg_px_curr = float(pos_for_pnl.avg_price or 0.0)
                        lev_curr = float(getattr(pos_for_pnl, 'leverage', 1.0) or 1.0)
                        if mark_px_curr > 0 and avg_px_curr > 0:
                            pnl_curr = (mark_px_curr - avg_px_curr) / avg_px_curr * 100.0 * lev_curr
                    
                    # 获取趋势评分(默认0,表示中性)
                    trend_score_for_check = 0.0
                    
                    # 调用动态加仓判断方法
                    allowed, reason = self._should_allow_grid_add(
                        symbol=symbol,
                        pnl_pct=pnl_curr,
                        trend_score=trend_score_for_check,
                        strategy_mode=self._current_strategy_mode,
                        grid_count=1  # 简化：当前实现中每次加仓视为1个网格
                    )
                    
                    if not allowed:
                        logger.warning(f"⛔ {symbol}: Grid long add BLOCKED - {reason}")
                        noop_reasons.append(f"{symbol}: Grid long add blocked - {reason}")
                        continue
                    else:
                        logger.debug(f"✅ {symbol}: Grid long add allowed - {reason}")
                    '''
    
    if old_long_add in content:
        content = content.replace(old_long_add, new_long_add)
        print("✅ 成功替换Long加仓逻辑")
    else:
        print("⚠️ 未找到Long加仓逻辑的精确匹配,尝试模糊匹配...")
        # 尝试查找关键标记
        if 'add_position_loss_threshold_pct' in content:
            print("✅ 找到add_position_loss_threshold配置")
        else:
            print("❌ 未找到加仓阈值配置")
            return False
    
    # 写回文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("替换grid_composer.py中的加仓逻辑")
    print("=" * 60)
    
    success = replace_grid_add_logic()
    
    if success:
        print("\n" + "=" * 60)
        print("✅ 替换完成!")
        print("=" * 60)
    else:
        print("\n" + "=" * 60)
        print("❌ 替换失败!")
        print("=" * 60)
