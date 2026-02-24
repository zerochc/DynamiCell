"""
策略进化调度器 (Scheduler)
定时触发策略优化流程
"""
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime
from loguru import logger

from .evolution_engine import EvolutionEngine
from .config import EVOLUTION_INTERVAL_HOURS, SCHEDULE_HOUR, ENABLE_AUTO_EVOLUTION


class EvolutionScheduler:
    """策略进化调度器"""
    
    def __init__(self):
        self.scheduler = BackgroundScheduler()
        self.engine = EvolutionEngine()
        self.is_running = False
    
    def start(self):
        """启动调度器"""
        if not ENABLE_AUTO_EVOLUTION:
            logger.info("⏸️ Auto evolution is disabled")
            return
        
        try:
            # 使用IntervalTrigger而非CronTrigger (修复: hour='*/36'不是合法的cron表达式)
            from apscheduler.triggers.interval import IntervalTrigger
            
            trigger = IntervalTrigger(hours=EVOLUTION_INTERVAL_HOURS)
            
            self.scheduler.add_job(
                func=self._run_evolution,
                trigger=trigger,
                id='strategy_evolution',
                replace_existing=True,
                name='Strategy Evolution Task'
            )
            
            self.scheduler.start()
            self.is_running = True
            
            logger.info(f"🕐 Strategy evolution scheduler started successfully")
            logger.info(f"⏰ Will run every {EVOLUTION_INTERVAL_HOURS} hours")
            
            job = self.scheduler.get_job('strategy_evolution')
            if job:
                logger.info(f"📅 Next run: {job.next_run_time}")
            
        except Exception as e:
            logger.error(f"❌ Failed to start evolution scheduler: {e}")
            import traceback
            logger.error(traceback.format_exc())
            self.is_running = False
    
    def _run_evolution(self):
        """执行进化任务"""
        logger.info(f"\n{'='*80}")
        logger.info(f"⏰ Scheduled evolution triggered at {datetime.now()}")
        logger.info(f"{'='*80}\n")
        
        try:
            success = self.engine.evolve()
            
            if success:
                logger.info("✅ Scheduled evolution completed successfully")
            else:
                logger.info("ℹ️ Scheduled evolution completed, no deployment")
        
        except Exception as e:
            logger.error(f"❌ Scheduled evolution failed: {e}")
    
    def trigger_manual(self):
        """手动触发进化"""
        logger.info("🔧 Manual evolution triggered")
        return self._run_evolution()
    
    def stop(self):
        """停止调度器"""
        if self.is_running:
            self.scheduler.shutdown()
            self.is_running = False
            logger.info("⏹️ Strategy evolution scheduler stopped")
    
    def get_status(self) -> dict:
        """获取调度状态"""
        if not self.is_running:
            return {'status': 'stopped'}
        
        job = self.scheduler.get_job('strategy_evolution')
        
        return {
            'status': 'running',
            'next_run': job.next_run_time.isoformat() if job else None,
            'interval_hours': EVOLUTION_INTERVAL_HOURS,
            'engine_status': self.engine.get_status()
        }


# 全局实例
_scheduler_instance = None


def get_scheduler() -> EvolutionScheduler:
    """获取调度器单例"""
    global _scheduler_instance
    if _scheduler_instance is None:
        _scheduler_instance = EvolutionScheduler()
    return _scheduler_instance


def start_evolution_scheduler():
    """启动策略进化调度器（供server调用）"""
    scheduler = get_scheduler()
    scheduler.start()
    return scheduler
