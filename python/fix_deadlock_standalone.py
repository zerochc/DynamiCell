"""修复策略死锁 - 直接使用SQLite操作数据库更新策略状态"""

import os
import sqlite3
from datetime import datetime
from pathlib import Path


def get_db_path():
    """获取数据库路径"""
    # 检查环境变量
    env_db = os.getenv("VALUECELL_DATABASE_URL")
    if env_db and env_db.startswith("sqlite:///"):
        return env_db.replace("sqlite:///", "")
    
    # 使用默认路径
    if os.name == 'nt':  # Windows
        app_data = os.getenv('APPDATA')
        db_dir = os.path.join(app_data, 'ValueCell')
    elif os.name == 'posix':
        if os.uname().sysname == 'Darwin':  # macOS
            home = os.path.expanduser('~')
            db_dir = os.path.join(home, 'Library', 'Application Support', 'ValueCell')
        else:  # Linux
            home = os.path.expanduser('~')
            db_dir = os.path.join(home, '.config', 'valuecell')
    else:
        raise RuntimeError(f"不支持的操作系统: {os.name}")
    
    return os.path.join(db_dir, 'valuecell.db')


def fix_deadlocked_strategies():
    """将卡死的策略状态更新为 STOPPED"""
    
    # 从日志中识别的死锁策略 ID
    deadlocked_strategy_ids = [
        "strategy-c707114f5a8e4357945b224716589972",
        "strategy-e6383f6021494dca84a4f5bda36aa786",
    ]
    
    db_path = get_db_path()
    
    print(f"数据库路径: {db_path}")
    
    if not os.path.exists(db_path):
        print(f"❌ 数据库文件不存在: {db_path}")
        return
    
    try:
        # 连接数据库
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        print("\n查询当前策略状态:")
        print("-" * 80)
        
        # 查询当前状态
        for strategy_id in deadlocked_strategy_ids:
            cursor.execute(
                """
                SELECT strategy_id, name, status, created_at, updated_at
                FROM strategies
                WHERE strategy_id = ?
                """,
                (strategy_id,)
            )
            row = cursor.fetchone()
            if row:
                print(f"策略 ID: {row[0]}")
                print(f"  名称: {row[1]}")
                print(f"  状态: {row[2]}")
                print(f"  创建时间: {row[3]}")
                print(f"  更新时间: {row[4]}")
                print()
            else:
                print(f"⚠️  策略 {strategy_id} 在数据库中不存在")
                print()
        
        # 更新状态
        print("\n更新策略状态为 STOPPED:")
        print("-" * 80)
        
        updated_count = 0
        for strategy_id in deadlocked_strategy_ids:
            cursor.execute(
                """
                UPDATE strategies
                SET status = 'STOPPED',
                    updated_at = ?
                WHERE strategy_id = ?
                """,
                (datetime.utcnow().isoformat(), strategy_id)
            )
            
            if cursor.rowcount > 0:
                print(f"✓ 成功更新策略: {strategy_id}")
                updated_count += 1
            else:
                print(f"⚠️  策略不存在或已是该状态: {strategy_id}")
        
        # 提交更改
        conn.commit()
        
        # 验证更新
        print("\n验证更新结果:")
        print("-" * 80)
        
        for strategy_id in deadlocked_strategy_ids:
            cursor.execute(
                """
                SELECT strategy_id, name, status, updated_at
                FROM strategies
                WHERE strategy_id = ?
                """,
                (strategy_id,)
            )
            row = cursor.fetchone()
            if row:
                print(f"策略 ID: {row[0]}")
                print(f"  名称: {row[1]}")
                print(f"  当前状态: {row[2]}")
                print(f"  更新时间: {row[3]}")
                print()
        
        print(f"\n✓ 修复完成！共更新 {updated_count} 个策略。")
        print("现在可以手动重启服务了。")
        
    except Exception as e:
        print(f"❌ 出错: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    print("=" * 80)
    print("策略死锁修复工具")
    print("=" * 80)
    print()
    fix_deadlocked_strategies()
