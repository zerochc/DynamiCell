# -*- coding: utf-8 -*-
"""
Update Take Profit and Stop Loss thresholds for a strategy
"""

import sys
from pathlib import Path

root_dir = Path(__file__).parent.parent
sys.path.insert(0, str(root_dir))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import json

from valuecell.server.config.settings import get_settings


def update_strategy_tp_sl(strategy_id: str, take_profit_pct: float, stop_loss_pct: float):
    settings = get_settings()
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        query = text("SELECT config FROM strategies WHERE strategy_id = :strategy_id")
        result = db.execute(query, {"strategy_id": strategy_id}).fetchone()
        
        if not result:
            print(f"[ERROR] Strategy {strategy_id} not found")
            return False
        
        config = json.loads(result[0]) if result[0] else {}
        trading_config = config.get("trading_config", {})
        
        old_tp = trading_config.get("take_profit_pct", 22.0)
        old_sl = trading_config.get("stop_loss_pct", -20.0)
        
        trading_config["take_profit_pct"] = take_profit_pct
        trading_config["stop_loss_pct"] = stop_loss_pct
        config["trading_config"] = trading_config
        
        update = text("UPDATE strategies SET config = :config WHERE strategy_id = :strategy_id")
        db.execute(update, {
            "strategy_id": strategy_id,
            "config": json.dumps(config)
        })
        db.commit()
        
        print(f"[SUCCESS] Updated strategy {strategy_id}")
        print(f"          Take Profit: {old_tp:.1f}% -> {take_profit_pct:.1f}%")
        print(f"          Stop Loss:   {old_sl:.1f}% -> {stop_loss_pct:.1f}%")
        print(f"")
        print(f"[INFO] Changes will take effect in the next decision cycle (within 60 seconds)")
        return True
        
    except Exception as e:
        print(f"[ERROR] {e}")
        db.rollback()
        return False
    finally:
        db.close()


def show_current_config(strategy_id: str):
    settings = get_settings()
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        query = text("SELECT config FROM strategies WHERE strategy_id = :strategy_id")
        result = db.execute(query, {"strategy_id": strategy_id}).fetchone()
        
        if not result:
            print(f"[ERROR] Strategy {strategy_id} not found")
            return
        
        config = json.loads(result[0]) if result[0] else {}
        trading_config = config.get("trading_config", {})
        
        tp = trading_config.get("take_profit_pct", 22.0)
        sl = trading_config.get("stop_loss_pct", -20.0)
        
        print(f"[INFO] Current TP/SL Config for {strategy_id}:")
        print(f"       Take Profit: {tp:.1f}%")
        print(f"       Stop Loss:   {sl:.1f}%")
        
    finally:
        db.close()


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  Show current config:")
        print("    python scripts/update_tp_sl_config.py <strategy_id>")
        print("")
        print("  Update config:")
        print("    python scripts/update_tp_sl_config.py <strategy_id> <take_profit_pct> <stop_loss_pct>")
        print("")
        print("Examples:")
        print("  python scripts/update_tp_sl_config.py strategy-abc123")
        print("  python scripts/update_tp_sl_config.py strategy-abc123 22.0 -15.0")
        sys.exit(1)
    
    strategy_id = sys.argv[1]
    
    if len(sys.argv) == 2:
        show_current_config(strategy_id)
    elif len(sys.argv) == 4:
        try:
            take_profit_pct = float(sys.argv[2])
            stop_loss_pct = float(sys.argv[3])
            
            if take_profit_pct <= 0:
                print("[ERROR] Take profit must be positive (e.g., 22.0 for +22%)")
                sys.exit(1)
            if stop_loss_pct >= 0:
                print("[ERROR] Stop loss must be negative (e.g., -15.0 for -15%)")
                sys.exit(1)
            
            update_strategy_tp_sl(strategy_id, take_profit_pct, stop_loss_pct)
        except ValueError:
            print("[ERROR] Invalid numbers. Use format: 22.0 -15.0")
            sys.exit(1)
    else:
        print("[ERROR] Invalid arguments")
        sys.exit(1)


if __name__ == "__main__":
    main()
