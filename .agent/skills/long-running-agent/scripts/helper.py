#!/usr/bin/env python3
"""
长时间运行Agent辅助工具
用于管理特性列表、进度追踪和统计
"""

import json
import os
from datetime import datetime
from typing import Dict, List


class FeatureManager:
    """特性列表管理器"""
    
    def __init__(self, feature_file: str = "feature_list.json"):
        self.feature_file = feature_file
        self.data = self._load()
    
    def _load(self) -> Dict:
        """加载特性列表"""
        if os.path.exists(self.feature_file):
            with open(self.feature_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {
            "features": [],
            "project_info": {},
            "statistics": {}
        }
    
    def save(self):
        """保存特性列表"""
        with open(self.feature_file, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
    
    def get_statistics(self) -> Dict:
        """获取统计信息"""
        features = self.data.get("features", [])
        total = len(features)
        completed = sum(1 for f in features if f.get("passes", False))
        pending = total - completed
        
        return {
            "total": total,
            "completed": completed,
            "pending": pending,
            "completion_rate": f"{(completed/total*100):.1f}%" if total > 0 else "0%"
        }
    
    def get_next_feature(self, priority: str = None) -> Dict:
        """获取下一个待实现的特性"""
        features = self.data.get("features", [])
        
        # 过滤未完成的特性
        pending_features = [f for f in features if not f.get("passes", False)]
        
        if not pending_features:
            return None
        
        # 按优先级排序
        priority_order = {"high": 1, "medium": 2, "low": 3}
        if priority:
            pending_features = [f for f in pending_features 
                              if f.get("priority") == priority]
        
        pending_features.sort(
            key=lambda x: priority_order.get(x.get("priority", "medium"), 2)
        )
        
        return pending_features[0] if pending_features else None
    
    def mark_complete(self, feature_id: str, notes: str = ""):
        """标记特性完成"""
        for feature in self.data.get("features", []):
            if feature.get("id") == feature_id:
                feature["passes"] = True
                if notes:
                    feature["notes"] = notes
                feature["completed_at"] = datetime.now().isoformat()
                self.save()
                return True
        return False
    
    def list_by_category(self, category: str = None) -> List[Dict]:
        """按类别列出特性"""
        features = self.data.get("features", [])
        if category:
            return [f for f in features if f.get("category") == category]
        return features


class ProgressLogger:
    """进度日志管理器"""
    
    def __init__(self, progress_file: str = "claude-progress.txt"):
        self.progress_file = progress_file
    
    def add_entry(self, content: str, git_commit: str = None):
        """添加进度条目"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        entry = f"\n=== Session {timestamp} ===\n"
        entry += content
        if git_commit:
            entry += f"\nGit提交: {git_commit}"
        entry += f"\n{'='*40}\n"
        
        with open(self.progress_file, 'a', encoding='utf-8') as f:
            f.write(entry)
    
    def get_recent(self, n: int = 5) -> str:
        """获取最近N条记录"""
        if not os.path.exists(self.progress_file):
            return "暂无进度记录"
        
        with open(self.progress_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        sessions = content.split("===")
        recent_sessions = sessions[-n*2:]  # 每个session有开始和结束标记
        return "===".join(recent_sessions)


def main():
    """命令行接口示例"""
    import sys
    
    if len(sys.argv) < 2:
        print("用法: python helper.py <command>")
        print("命令:")
        print("  stats       - 显示统计信息")
        print("  next        - 显示下一个待实现特性")
        print("  complete <id> <notes> - 标记特性完成")
        print("  recent [n]  - 显示最近n条进度")
        return
    
    command = sys.argv[1]
    
    if command == "stats":
        fm = FeatureManager()
        stats = fm.get_statistics()
        print("项目统计:")
        print(f"  总特性: {stats['total']}")
        print(f"  已完成: {stats['completed']}")
        print(f"  待完成: {stats['pending']}")
        print(f"  完成率: {stats['completion_rate']}")
    
    elif command == "next":
        fm = FeatureManager()
        feature = fm.get_next_feature()
        if feature:
            print("下一个待实现特性:")
            print(f"  ID: {feature['id']}")
            print(f"  描述: {feature['description']}")
            print(f"  优先级: {feature['priority']}")
            print(f"  类别: {feature['category']}")
        else:
            print("所有特性已完成!")
    
    elif command == "complete":
        if len(sys.argv) < 3:
            print("用法: python helper.py complete <feature_id> [notes]")
            return
        
        feature_id = sys.argv[2]
        notes = sys.argv[3] if len(sys.argv) > 3 else ""
        
        fm = FeatureManager()
        if fm.mark_complete(feature_id, notes):
            print(f"特性 {feature_id} 已标记完成")
        else:
            print(f"未找到特性 {feature_id}")
    
    elif command == "recent":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 5
        pl = ProgressLogger()
        print(pl.get_recent(n))


if __name__ == "__main__":
    main()
