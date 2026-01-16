"""Fix stuck strategies - set their status to stopped.

This script fixes strategies that are stuck in a waiting state
due to failed initialization (e.g., network errors).
"""

import sys
from pathlib import Path

root_dir = Path(__file__).parent.parent
sys.path.insert(0, str(root_dir))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from valuecell.server.config.settings import get_settings
from valuecell.server.db.repositories import get_strategy_repository


def main():
    # Stuck strategy IDs
    stuck_strategies = [
        "strategy-c707114f5a8e4357945b224716589972",
        "strategy-e6383f6021494dca84a4f5bda36aa786",
    ]

    # Initialize database
    settings = get_settings()
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        repo = get_strategy_repository(db_session=db)

        for strategy_id in stuck_strategies:
            strategy = repo.get_strategy_by_strategy_id(strategy_id)
            if not strategy:
                print(f"[WARNING] Strategy {strategy_id} not found")
                continue

            current_status = strategy.status
            print(f"[INFO] Strategy: {strategy_id}")
            print(f"       Current status: {current_status}")

            if current_status != "stopped":
                # Force stop
                repo.upsert_strategy(strategy_id=strategy_id, status="stopped")
                print(f"       [OK] Set to: stopped\n")
            else:
                print(f"       [INFO] Already stopped\n")

        print("[SUCCESS] All stuck strategies have been stopped")
        print("[WARNING] Please restart the server now")

    except Exception as e:
        print(f"\n[ERROR] {e}\n")
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
