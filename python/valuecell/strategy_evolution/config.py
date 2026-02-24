"""
策略自我进化系统配置
"""

# ========== 优化周期配置 ==========
EVOLUTION_INTERVAL_HOURS = 24  # 24小时执行一次优化

# ========== 数据采集配置 ==========
DATA_COLLECTION_DAYS = 1.0  # 采集最近24小时的数据
LOG_FILE_PATH = "python/valuecell/logs/server.log"

# ========== 市场状态量化配置 ==========
# 趋势评分分级
TREND_RANGES = {
    'strong_up': (50, 100),
    'weak_up': (20, 50),
    'ranging': (-20, 20),
    'weak_down': (-50, -20),
    'strong_down': (-100, -50)
}

# 波动率分级 (ATR百分比)
VOLATILITY_RANGES = {
    'low': (0, 0.5),
    'medium': (0.5, 2.0),
    'high': (2.0, 5.0)
}

# RSI分级
RSI_RANGES = {
    'oversold': (0, 30),
    'neutral_bear': (30, 45),
    'neutral': (45, 55),
    'neutral_bull': (55, 70),
    'overbought': (70, 100)
}

# ========== 知识库配置 ==========
KNOWLEDGE_BASE_PATH = "python/valuecell/strategy_evolution/history/knowledge_base.json"
SIMILARITY_THRESHOLD = 0.75  # 相似度阈值

# 相似度计算权重
SIMILARITY_WEIGHTS = {
    'trend_score': 0.25,
    'trend_strength': 0.15,
    'volatility_atr_pct': 0.20,
    'price_range_pct': 0.10,
    'capital_flow_score': 0.15,
    'rsi_avg': 0.05,
    'funding_rate_avg': 0.10
}

# ========== 参数优化配置 ==========
# 小范围微调 (相似市场)
MICRO_TUNE_DELTA_RANGE = [-0.1, -0.05, 0, 0.05, 0.1]  # ±10%

# 大范围搜索 (全新市场)
GRID_SEARCH_PARAMS = {
    'max_loss_per_trade': [-9.0, -8.0, -7.5, -7.0, -6.5],
    'tier1_tp': [6.0, 6.5, 7.0, 7.5, 8.0],
    'tier2_tp': [9.0, 9.5, 10.0, 10.5, 11.0],
    'tier3_tp': [12.0, 13.0, 14.0, 15.0],
    'trailing_drawdown': [1.5, 1.6, 1.7, 1.8, 2.0],
    'min_profit_for_trailing': [6.0, 6.5, 7.0, 7.5, 8.0]
}

# ========== 策略评估配置 ==========
# 自动部署条件 (虚拟盘环境，更激进)
AUTO_DEPLOY_CONDITIONS = {
    'min_profit_factor_improvement': 1.05,  # 盈亏比提升5%+
    'min_win_rate': 50.0,                   # 胜率>=50%
    'min_total_pnl': 0,                     # 总盈亏为正
    'min_trades': 5,                        # 至少5笔交易
    'max_avg_loss_pct': -12.0               # 平均亏损不超过-12%
}

# 安全检查参数边界
PARAM_BOUNDS = {
    'max_loss_per_trade': (-10.0, -5.0),
    'tier1_tp': (5.0, 15.0),
    'tier2_tp': (8.0, 20.0),
    'tier3_tp': (10.0, 25.0),
    'trailing_drawdown': (1.0, 5.0),
    'min_profit_for_trailing': (5.0, 15.0)
}

# ========== 回测配置 ==========
BACKTEST_LEVERAGE = 10.0

# ========== 日志和通知配置 ==========
EVOLUTION_LOG_PATH = "python/valuecell/strategy_evolution/history/evolution_log.json"
STRATEGY_VERSIONS_PATH = "python/valuecell/strategy_evolution/history/strategy_versions.json"

# 是否启用邮件通知
ENABLE_EMAIL_NOTIFICATION = False
EMAIL_RECIPIENTS = []

# 是否启用Webhook通知
ENABLE_WEBHOOK_NOTIFICATION = False
WEBHOOK_URL = ""

# ========== 调度器配置 ==========
# 在虚拟盘环境立即启用
ENABLE_AUTO_EVOLUTION = False  # 暂时关闭：等待P0修复(全量平仓、持仓限制、开仓冷却)稳定后再重新启用

# 调度时间 (小时)
SCHEDULE_HOUR = 2  # 凌晨2点

# ========== 部署配置 ==========
# 虚拟盘环境，跳过人工审批
REQUIRE_MANUAL_APPROVAL = False

# 备份配置
MAX_BACKUPS = 10

# ========== 当前策略配置 (Baseline) ==========
CURRENT_STRATEGY_CONFIG = {
    'name': 'Baseline',
    'max_loss_per_trade': -9.0,  # 24h复盘优化：-7.5% → -9.0%
    'tier1_tp': 7.0,
    'tier2_tp': 10.0,
    'tier3_tp': 14.0,
    'take_profit_pct': 14.0,
    'stop_loss_pct': -20.0,
    'trailing_drawdown': 1.5,  # 优化：从1.8收紧到1.5
    'min_profit_for_trailing': 7.0,
    'trailing_stop_enabled': True,
    'open_on_trend_only': False,
    'min_trend_score': 20,
    'max_add_times': 2,
    'close_on_trend_reverse': False,
    
    # 新增：连续止损保护
    'consecutive_loss_limit': 3,  # 连续止损3次后暂停
    'cooldown_after_consecutive_loss': 3600,  # 暂停1小时(秒)
}

# ========== 市场状态自适应参数 ==========
MARKET_ADAPTIVE_PARAMS = {
    'ranging': {  # 震荡市参数
        'max_loss_per_trade': -7.5,  # 更严格止损
        'trailing_drawdown': 1.3,  # 更紧追踪
        'min_trend_score': 35,  # 提高开仓门槛
    },
    'trending': {  # 趋势市参数
        'max_loss_per_trade': -9.0,
        'trailing_drawdown': 1.5,
        'min_trend_score': 20,
    },
    'high_volatility': {  # 高波动市场
        'max_loss_per_trade': -6.5,  # 最严格止损
        'trailing_drawdown': 1.2,
        'min_trend_score': 40,
    }
}
