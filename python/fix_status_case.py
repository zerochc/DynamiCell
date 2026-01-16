"""修复策略状态大小写不一致问题"""
import sqlite3
from datetime import datetime

db_path = r'C:\Users\huoli\AppData\Roaming\ValueCell\valuecell.db'

deadlocked_strategy_ids = [
    "strategy-c707114f5a8e4357945b224716589972",
    "strategy-e6383f6021494dca84a4f5bda36aa786",
]

try:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("=" * 80)
    print("修复策略状态大小写不一致问题")
    print("=" * 80)
    
    # 查询当前状态
    print("\n修复前状态:")
    print("-" * 80)
    for strategy_id in deadlocked_strategy_ids:
        cursor.execute(
            "SELECT strategy_id, name, status FROM strategies WHERE strategy_id = ?",
            (strategy_id,)
        )
        row = cursor.fetchone()
        if row:
            print(f"{row[1]}: {row[2]}")
    
    # 修复：将 STOPPED (大写) 改为 stopped (小写)
    print("\n执行修复...")
    print("-" * 80)
    
    for strategy_id in deadlocked_strategy_ids:
        cursor.execute(
            """
            UPDATE strategies
            SET status = 'stopped',
                updated_at = ?
            WHERE strategy_id = ?
            """,
            (datetime.utcnow().isoformat(), strategy_id)
        )
        print(f"✓ 更新 {strategy_id} 状态为 'stopped' (小写)")
    
    conn.commit()
    
    # 验证
    print("\n修复后状态:")
    print("-" * 80)
    for strategy_id in deadlocked_strategy_ids:
        cursor.execute(
            "SELECT strategy_id, name, status FROM strategies WHERE strategy_id = ?",
            (strategy_id,)
        )
        row = cursor.fetchone()
        if row:
            print(f"{row[1]}: {row[2]} (类型: {type(row[2])})")
    
    print("\n✓ 状态修复完成！")
    print("现在可以安全地重启服务了。")
    
except Exception as e:
    print(f"❌ 错误: {e}")
    import traceback
    traceback.print_exc()
finally:
    if conn:
        conn.close()
