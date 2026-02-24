#!/usr/bin/env python3
"""
测试stopped_symbols自动恢复机制

测试场景:
1. 模拟止损触发,添加到stopped_symbols
2. 验证冷却周期正确计数
3. 验证5个周期后自动恢复
4. 验证日志输出正确
"""

import logging
from dataclasses import dataclass
from typing import Dict, Optional

# 配置日志
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s | %(levelname)-8s | %(message)s'
)
logger = logging.getLogger(__name__)


@dataclass
class MockPosition:
    """模拟持仓数据"""
    quantity: float = 0.0


@dataclass
class MockPortfolio:
    """模拟投资组合"""
    positions: Dict[str, MockPosition] = None
    
    def __post_init__(self):
        if self.positions is None:
            self.positions = {}


@dataclass
class MockContext:
    """模拟ComposeContext"""
    ts: int
    portfolio: MockPortfolio


class StoppedSymbolsManager:
    """
    简化版的stopped_symbols管理器
    用于测试自动恢复机制
    """
    
    def __init__(self):
        self._stopped_symbols: set[str] = set()
        self._stopped_timestamps: dict[str, int] = {}
        self._stopped_cooldown_cycles: dict[str, int] = {}
        self.STOP_LOSS_COOLDOWN_CYCLES = 5
        self._quantity_precision = 1e-9
        
    def trigger_stop_loss(self, symbol: str, ts: int):
        """模拟触发止损"""
        logger.error(f"🛑 STOP LOSS triggered for {symbol}")
        self._stopped_symbols.add(symbol)
        self._stopped_timestamps[symbol] = ts
        self._stopped_cooldown_cycles[symbol] = 0
        logger.info(f"Added {symbol} to stopped_symbols at ts={ts}")
        
    def check_and_resume(self, context: MockContext) -> list[str]:
        """检查并恢复stopped_symbols"""
        symbols_to_resume = []
        
        for symbol in list(self._stopped_symbols):
            if symbol in self._stopped_cooldown_cycles:
                self._stopped_cooldown_cycles[symbol] += 1
                elapsed_cycles = self._stopped_cooldown_cycles[symbol]
                
                logger.debug(
                    f"⏱️ {symbol} cooldown: {elapsed_cycles}/{self.STOP_LOSS_COOLDOWN_CYCLES}"
                )
                
                if elapsed_cycles >= self.STOP_LOSS_COOLDOWN_CYCLES:
                    pos = context.portfolio.positions.get(symbol)
                    qty = float(getattr(pos, "quantity", 0.0) or 0.0)
                    
                    if abs(qty) <= self._quantity_precision:
                        symbols_to_resume.append(symbol)
                    else:
                        logger.warning(
                            f"⚠️ {symbol} cooldown expired ({elapsed_cycles} cycles) "
                            f"but position not cleared (qty={qty:.4f})"
                        )
        
        for symbol in symbols_to_resume:
            self._stopped_symbols.remove(symbol)
            self._stopped_timestamps.pop(symbol, None)
            self._stopped_cooldown_cycles.pop(symbol, None)
            logger.warning(
                f"♻️ Auto-resumed {symbol} after {self.STOP_LOSS_COOLDOWN_CYCLES} cycles. "
                f"Trading is now allowed again."
            )
            
        return symbols_to_resume
    
    def get_status(self, symbol: str) -> Optional[dict]:
        """获取symbol的冷却状态"""
        if symbol not in self._stopped_symbols:
            return None
            
        elapsed = self._stopped_cooldown_cycles.get(symbol, 0)
        remaining = max(0, self.STOP_LOSS_COOLDOWN_CYCLES - elapsed)
        
        return {
            "symbol": symbol,
            "elapsed": elapsed,
            "remaining": remaining,
            "total": self.STOP_LOSS_COOLDOWN_CYCLES,
            "timestamp": self._stopped_timestamps.get(symbol)
        }


def test_auto_resume():
    """测试自动恢复机制"""
    
    print("=" * 60)
    print("测试: stopped_symbols自动恢复机制")
    print("=" * 60)
    
    manager = StoppedSymbolsManager()
    
    # 测试场景1: 触发止损
    print("\n[场景1] 触发止损,添加SOL/USDT到stopped_symbols")
    manager.trigger_stop_loss("SOL/USDT", ts=1000)
    
    assert "SOL/USDT" in manager._stopped_symbols
    assert manager._stopped_cooldown_cycles["SOL/USDT"] == 0
    print("✅ 止损触发成功")
    
    # 测试场景2: 周期1-4,仍在冷却中
    print("\n[场景2] 模拟周期1-4,验证冷却计数")
    for cycle in range(1, 5):
        context = MockContext(
            ts=1000 + cycle * 60000,  # 每分钟一个周期
            portfolio=MockPortfolio(positions={"SOL/USDT": MockPosition(quantity=0.0)})
        )
        
        resumed = manager.check_and_resume(context)
        
        assert "SOL/USDT" in manager._stopped_symbols
        assert manager._stopped_cooldown_cycles["SOL/USDT"] == cycle
        assert len(resumed) == 0
        
        status = manager.get_status("SOL/USDT")
        print(f"  周期{cycle}: 已过{status['elapsed']}/{status['total']}, "
              f"剩余{status['remaining']}周期")
    
    print("✅ 冷却期计数正确")
    
    # 测试场景3: 周期5,满足恢复条件
    print("\n[场景3] 周期5,应该自动恢复")
    context = MockContext(
        ts=1000 + 5 * 60000,
        portfolio=MockPortfolio(positions={"SOL/USDT": MockPosition(quantity=0.0)})
    )
    
    resumed = manager.check_and_resume(context)
    
    assert "SOL/USDT" not in manager._stopped_symbols
    assert len(resumed) == 1
    assert resumed[0] == "SOL/USDT"
    print("✅ 自动恢复成功")
    
    # 测试场景4: 持仓未清零时不恢复
    print("\n[场景4] 测试持仓未清零时不恢复")
    manager.trigger_stop_loss("BTC/USDT", ts=2000)
    
    for cycle in range(1, 6):
        context = MockContext(
            ts=2000 + cycle * 60000,
            portfolio=MockPortfolio(positions={"BTC/USDT": MockPosition(quantity=0.5)})  # 仍有持仓
        )
        resumed = manager.check_and_resume(context)
    
    assert "BTC/USDT" in manager._stopped_symbols  # 仍然被stopped
    assert len(resumed) == 0
    print("✅ 持仓未清零时正确阻止恢复")
    
    # 测试场景5: 持仓清零后再次尝试恢复
    print("\n[场景5] 持仓清零后应该恢复")
    context = MockContext(
        ts=2000 + 6 * 60000,
        portfolio=MockPortfolio(positions={"BTC/USDT": MockPosition(quantity=0.0)})
    )
    resumed = manager.check_and_resume(context)
    
    assert "BTC/USDT" not in manager._stopped_symbols
    assert len(resumed) == 1
    print("✅ 持仓清零后恢复成功")
    
    print("\n" + "=" * 60)
    print("✅ 所有测试通过!")
    print("=" * 60)


if __name__ == "__main__":
    test_auto_resume()
