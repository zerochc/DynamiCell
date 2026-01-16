"""Manual position close script.

Usage:
    python scripts/close_position.py --strategy-id <id> --symbol <symbol> --ratio <ratio>

Example:
    python scripts/close_position.py --strategy-id abc123 --symbol BTC/USDT --ratio 0.5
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

from valuecell.server.config.settings import get_settings
from valuecell.server.services.position_close_service import (
    close_position_for_strategy,
)


async def main():
    parser = argparse.ArgumentParser(
        description="Manually close position for a strategy"
    )
    parser.add_argument("--strategy-id", required=True, help="Strategy ID")
    parser.add_argument(
        "--symbol", required=True, help="Trading symbol (e.g., BTC/USDT or BTC-USDT)"
    )
    parser.add_argument(
        "--ratio",
        type=float,
        required=True,
        help="Close ratio (0.0-1.0, where 1.0 = 100%%)",
    )

    args = parser.parse_args()

    # Validate ratio
    if args.ratio <= 0 or args.ratio > 1.0:
        print("❌ Error: Close ratio must be between 0 and 1.0 (0%% - 100%%)")
        sys.exit(1)

    # Display confirmation
    print("\n" + "=" * 60)
    print("⚠️  MANUAL POSITION CLOSE CONFIRMATION")
    print("=" * 60)
    print(f"Strategy ID:   {args.strategy_id}")
    print(f"Symbol:        {args.symbol}")
    print(f"Close Ratio:   {args.ratio*100:.1f}%%")
    print("=" * 60)
    print("\n⚠️  This will execute a MARKET ORDER to close the position.")
    print("⚠️  The strategy will continue running after closure.\n")

    confirmation = input("Type 'YES' to confirm: ")

    if confirmation != "YES":
        print("\n❌ Operation cancelled.")
        sys.exit(0)

    # Initialize database
    settings = get_settings()
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        # Execute close
        print("\n⏳ Executing position close...")
        result = await close_position_for_strategy(
            strategy_id=args.strategy_id,
            symbol=args.symbol,
            close_ratio=args.ratio,
            db=db,
        )

        print("\n✅ Position closed successfully!")
        print(f"   Symbol:          {result.symbol}")
        print(f"   Closed Quantity: {result.closedQuantity}")
        print(f"   Close Ratio:     {result.closeRatio*100:.1f}%%")
        print(f"   Message:         {result.message}\n")

    except Exception as e:
        print(f"\n❌ Error: {e}\n")
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
