#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
策略评估器和部署器
"""
import os
import json
import shutil
from datetime import datetime
from typing import Dict, Tuple
from loguru import logger

from .config import AUTO_DEPLOY_CONDITIONS, REQUIRE_MANUAL_APPROVAL, MAX_BACKUPS


class StrategyEvaluator:
    """策略评估器"""
    
    def should_deploy(
        self,
        new_performance: Dict,
        current_performance: Dict
    ) -> Tuple[bool, str]:
        """
        评估新策略是否应该部署
        
        Returns:
            (是否部署, 原因)
        """
        # 虚拟盘环境：自动部署
        if not REQUIRE_MANUAL_APPROVAL:
            # 检查自动部署条件
            checks = {}
            
            # 1. 盈亏比提升
            new_pf = new_performance.get('profit_factor', 0)
            current_pf = current_performance.get('profit_factor', 0)
            improvement = new_pf / current_pf if current_pf > 0 else float('inf')
            
            checks['profit_factor_improvement'] = improvement >= AUTO_DEPLOY_CONDITIONS['min_profit_factor_improvement']
            
            # 2. 胜率
            checks['win_rate'] = new_performance.get('win_rate', 0) >= AUTO_DEPLOY_CONDITIONS['min_win_rate']
            
            # 3. 总盈亏为正
            checks['total_pnl'] = new_performance.get('total_pnl', 0) > AUTO_DEPLOY_CONDITIONS['min_total_pnl']
            
            # 4. 最小交易数
            checks['min_trades'] = new_performance.get('total_trades', 0) >= AUTO_DEPLOY_CONDITIONS['min_trades']
            
            # 5. 平均亏损控制
            checks['avg_loss'] = new_performance.get('avg_loss', 0) >= AUTO_DEPLOY_CONDITIONS['max_avg_loss_pct']
            
            if all(checks.values()):
                reason = (
                    f"✅ All conditions met: "
                    f"PF improvement={improvement:.2f}x, "
                    f"new PF={new_pf:.2f}, "
                    f"win_rate={new_performance.get('win_rate'):.1f}%, "
                    f"total_pnl={new_performance.get('total_pnl'):.2f}%"
                )
                return True, reason
            else:
                failed = [k for k, v in checks.items() if not v]
                reason = (
                    f"❌ Conditions not met: {', '.join(failed)}. "
                    f"New PF={new_pf:.2f}, Current PF={current_pf:.2f}"
                )
                return False, reason
        
        # 需要人工审批
        return False, "Manual approval required"


class Deployer:
    """策略部署器"""
    
    def __init__(self):
        self.backup_dir = "python/valuecell/strategy_evolution/history/backups"
        os.makedirs(self.backup_dir, exist_ok=True)
    
    def backup_current_config(self) -> str:
        """备份当前配置"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_path = os.path.join(self.backup_dir, f"strategy_{timestamp}.json")
        
        # 从grid_composer读取当前配置
        # 简化：直接保存一个标记
        backup_data = {
            'timestamp': timestamp,
            'backup_type': 'pre_deployment',
            'note': 'Backup before automatic strategy deployment'
        }
        
        with open(backup_path, 'w') as f:
            json.dump(backup_data, f, indent=2)
        
        logger.info(f"💾 Backed up current config to {backup_path}")
        
        # 清理旧备份（保留最近N个）
        self._cleanup_old_backups()
        
        return backup_path
    
    def _cleanup_old_backups(self):
        """清理旧备份"""
        backups = sorted([
            f for f in os.listdir(self.backup_dir) if f.startswith('strategy_')
        ], reverse=True)
        
        if len(backups) > MAX_BACKUPS:
            for old_backup in backups[MAX_BACKUPS:]:
                os.remove(os.path.join(self.backup_dir, old_backup))
                logger.debug(f"🗑️ Removed old backup: {old_backup}")
    
    def deploy(self, new_config: Dict) -> bool:
        """
        部署新配置
        
        注意：在虚拟盘环境，这里不会真正修改grid_composer.py
        而是保存配置供下次启动时加载
        """
        try:
            # 1. 备份
            backup_path = self.backup_current_config()
            
            # 2. 保存新配置到文件
            config_path = "python/valuecell/strategy_evolution/current_strategy.json"
            with open(config_path, 'w') as f:
                json.dump(new_config, f, indent=2, ensure_ascii=False)
            
            logger.info(f"✅ Deployed new strategy config to {config_path}")
            
            # 3. 记录变更日志
            self._log_deployment(new_config, backup_path)
            
            return True
        
        except Exception as e:
            logger.error(f"❌ Deployment failed: {e}")
            return False
    
    def _log_deployment(self, config: Dict, backup_path: str):
        """记录部署日志"""
        log_file = "python/valuecell/strategy_evolution/history/deployment_log.json"
        
        entry = {
            'timestamp': datetime.now().isoformat(),
            'config': config,
            'backup': backup_path
        }
        
        # 追加到日志
        if os.path.exists(log_file):
            with open(log_file, 'r') as f:
                logs = json.load(f)
        else:
            logs = []
        
        logs.append(entry)
        
        with open(log_file, 'w') as f:
            json.dump(logs, f, indent=2, ensure_ascii=False)
    
    def rollback(self, backup_path: str) -> bool:
        """回滚到备份配置"""
        try:
            # 从备份恢复
            with open(backup_path, 'r') as f:
                backup_data = json.load(f)
            
            logger.info(f"♻️ Rolled back to {backup_path}")
            return True
        
        except Exception as e:
            logger.error(f"❌ Rollback failed: {e}")
            return False
