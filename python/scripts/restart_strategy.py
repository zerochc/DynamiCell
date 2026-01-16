"""Restart a stopped strategy script.

Usage:
    python scripts/restart_strategy.py --strategy-id <id> --symbol <symbol>

Example:
    python scripts/restart_strategy.py --strategy-id abc123 --symbol BTC/USDT
"""

import argparse
import asyncio
import sys
from pathlib import Path

# Add parent directory to path for imports
root_dir = Path(__file__).parent.parent
sys.path.insert(0, str(root_dir))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from valuecell.agents.common.trading.models import StopReason
from valuecell.server.config.settings import get_settings
from valuecell.server.db.repositories import get_strategy_repository


async def main():
    parser = argparse.ArgumentParser(description="Restart a stopped strategy")
    parser.add_argument("--strategy-id", required=True, help="Strategy ID")
    parser.add_argument(
        "--symbol", required=True, help="Trading symbol (e.g., BTC/USDT)"
    )

    args = parser.parse_args()

    # Initialize database
    settings = get_settings()
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        # Get strategy
        repo = get_strategy_repository(db_session=db)
        strategy = repo.get_strategy_by_strategy_id(args.strategy_id)

        if not strategy:
            print(f"\n❌ Error: Strategy {args.strategy_id} not found\n")
            sys.exit(1)

        # Check status
        if strategy.status != "stopped":
            print(
                f"\n❌ Error: Strategy is currently '{strategy.status}', not stopped\n"
            )
            sys.exit(1)

        # Check stop reason
        metadata = strategy.metadata or {}
        stop_reason = metadata.get("stop_reason")

        if stop_reason != StopReason.STOP_LOSS.value:
            print(f"\n❌ Error: Cannot restart strategy")
            print(f"   Stop reason: {stop_reason or 'unknown'}")
            print(f"   Only stop-loss stopped strategies can be restarted\n")
            sys.exit(1)

        # Display confirmation
        print("\n" + "=" * 60)
        print("⚠️  RESTART STRATEGY CONFIRMATION")
        print("=" * 60)
        print(f"Strategy ID:   {args.strategy_id}")
        print(f"Strategy Name: {strategy.strategy_name}")
        print(f"Symbol:        {args.symbol}")
        print(f"Stop Reason:   {stop_reason}")
        print("=" * 60)
        print("\n⚠️  This will restart the strategy and resume trading.")
        print("⚠️  Existing positions will continue to be managed.\n")

        confirmation = input("Type 'YES' to confirm: ")

        if confirmation != "YES":
            print("\n❌ Operation cancelled.")
            sys.exit(0)

        # Restart strategy
        print("\n⏳ Restarting strategy...")
        repo.upsert_strategy(strategy_id=args.strategy_id, status="running")

        print("\n✅ Strategy restarted successfully!")
        print(f"   Strategy ID: {args.strategy_id}")
        print(f"   Status:      running\n")

    except Exception as e:
        print(f"\n❌ Error: {e}\n")
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
