"""查看策略状态和元数据"""
import sqlite3
import json

db_path = r'C:\Users\huoli\AppData\Roaming\ValueCell\valuecell.db'
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

cursor.execute('''
    SELECT strategy_id, name, status, strategy_metadata 
    FROM strategies 
    WHERE strategy_id IN (
        "strategy-c707114f5a8e4357945b224716589972", 
        "strategy-e6383f6021494dca84a4f5bda36aa786"
    )
''')

print("=" * 80)
print("策略状态和元数据")
print("=" * 80)

for row in cursor.fetchall():
    strategy_id, name, status, metadata = row
    print(f"\n策略 ID: {strategy_id}")
    print(f"名称: {name}")
    print(f"状态 (status): {status}")
    print(f"状态类型: {type(status)}")
    
    if metadata:
        try:
            meta_dict = json.loads(metadata)
            print(f"\n元数据 (strategy_metadata):")
            if 'stop_reason' in meta_dict:
                print(f"  stop_reason: {meta_dict['stop_reason']}")
            if 'stop_reason_detail' in meta_dict:
                print(f"  stop_reason_detail: {meta_dict['stop_reason_detail']}")
            # 显示所有键
            print(f"  所有键: {list(meta_dict.keys())}")
        except:
            print(f"元数据: {metadata}")
    print("-" * 80)

conn.close()
