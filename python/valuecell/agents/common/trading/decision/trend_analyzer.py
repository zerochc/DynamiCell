"""
数据驱动趋势分析器 (Data-Driven Trend Analyzer)

基于技术指标和资金流向分析市场趋势，替代LLM趋势判断。
核心指标：
- 资金流向：Funding Rate, OI, OI速率
- 趋势方向：EMA, MACD, RSI, BOLL
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from loguru import logger

from valuecell.agents.common.trading.constants import (
    FEATURE_GROUP_BY_INTERVAL_PREFIX,
    FEATURE_GROUP_BY_KEY,
    FEATURE_GROUP_BY_MARKET_SNAPSHOT,
)
from valuecell.agents.common.trading.models import (
    ComposeContext,
    FeatureVector,
    GridBias,
    GridParams,
    MarketRegime,
    StrategyMode,
    UserRequest,
)


@dataclass
class TrendResult:
    """趋势分析结果"""
    
    trend_score: float  # 综合趋势评分 (-100 ~ +100)
    capital_flow_score: float  # 资金流向评分 (-100 ~ +100)
    direction_score: float  # 趋势方向评分 (-100 ~ +100)
    
    market_regime: MarketRegime  # 市场状态
    bias: GridBias  # 网格偏向
    strategy_mode: StrategyMode  # 策略模式
    
    confidence: float  # 置信度 (0 ~ 1)
    rationale: str  # 判断理由
    
    # 指标快照（用于调试和日志）
    indicators_snapshot: Optional[Dict] = None
    
    # 新增：市场状态分类和自适应参数
    market_state: Optional[str] = None  # 'ranging' | 'trending' | 'high_volatility'
    adaptive_params: Optional[Dict] = None  # 市场自适应参数建议


class TrendAnalyzer:
    """
    数据驱动趋势分析器
    
    通过以下指标判断趋势：
    1. 资金流向（40%权重）：Funding Rate + OI + OI速率
    2. 趋势方向（60%权重）：EMA排列 + MACD + RSI + BOLL位置
    """
    
    # 趋势判定阈值
    STRONG_TREND_THRESHOLD = 50  # 强趋势阈值
    WEAK_TREND_THRESHOLD = 30    # v1调优: 20→30，提高入场门槛，只在趋势更明确时开仓
    
    # 资金流向权重
    CAPITAL_FLOW_WEIGHT = 0.4
    DIRECTION_WEIGHT = 0.6
    
    # Funding Rate 阈值
    FR_BULLISH_THRESHOLD = -0.0001  # FR < -0.01% 空头付费（多头信号）
    FR_BEARISH_THRESHOLD = 0.0005   # FR > 0.05% 多头拥挤（空头信号）
    FR_EXTREME_THRESHOLD = 0.0015   # FR > 0.15% 极端值（高风险）
    
    # RSI 阈值
    RSI_BULLISH = 55
    RSI_BEARISH = 45
    RSI_OVERBOUGHT = 70
    RSI_OVERSOLD = 30
    
    # ====== 趋势平滑参数 ======
    # EMA平滑系数（0.1 = 缓慢平滑，0.5 = 快速响应）
    # 优化：从0.3提高到0.5，加快趋势识别响应速度
    TREND_SCORE_SMOOTHING = 0.5
    
    # 趋势切换冷却期（周期数）
    TREND_SWITCH_COOLDOWN = 8  # v1调优: 5→8，趋势切换后多等几个周期再行动
    
    # 滞后阈值（防止边界抖动）
    # 例如：从震荡切换到趋势需要超过 WEAK_TREND_THRESHOLD + HYSTERESIS
    #       从趋势回到震荡需要低于 WEAK_TREND_THRESHOLD - HYSTERESIS
    HYSTERESIS = 15  # v1调优: 10→15，增大滞后阈值，防止趋势频繁切换
    
    def __init__(self, request: UserRequest) -> None:
        self._request = request
        # 历史OI用于计算OI速率（上一周期的OI值）
        self._prev_oi: Dict[str, float] = {}
        
        # ====== 趋势平滑状态 ======
        # 平滑后的趋势评分
        self._smoothed_trend_score: Optional[float] = None
        
        # 当前锁定的趋势状态（用于冷却期）
        self._locked_regime: Optional[MarketRegime] = None
        self._locked_bias: Optional[GridBias] = None
        self._locked_mode: Optional[StrategyMode] = None
        
        # 冷却期计数器
        self._cooldown_counter: int = 0
    
    def classify_market_state(self, indicators: Dict) -> str:
        """
        分类市场状态
        
        基于ATR和ADX判断:
        - 高波动市场: ATR > 3%
        - 趋势市场: ADX > 25且ATR正常
        - 震荡市场: 其他情况
        
        Returns:
            'ranging' | 'trending' | 'high_volatility'
        """
        # 获取ATR百分比
        atr_data = indicators.get('atr', {})
        price_data = indicators.get('price', {})
        
        atr_pcts = []
        for symbol, atr_value in atr_data.items():
            price_info = price_data.get(symbol, {})
            price = price_info.get('last', 0) if isinstance(price_info, dict) else 0
            if price > 0:
                atr_pct = (float(atr_value) / price) * 100
                atr_pcts.append(atr_pct)
        
        avg_atr = sum(atr_pcts) / len(atr_pcts) if atr_pcts else 1.0
        
        # 获取ADX
        adx_data = indicators.get('adx', {})
        adx_values = [float(v) for v in adx_data.values()] if adx_data else []
        avg_adx = sum(adx_values) / len(adx_values) if adx_values else 20
        
        # 判断逻辑
        if avg_atr > 3.0:
            return 'high_volatility'
        elif avg_adx > 25:
            return 'trending'
        else:
            return 'ranging'
    
    def get_adaptive_params(self, market_state: str) -> Dict:
        """根据市场状态返回建议参数"""
        from valuecell.strategy_evolution.config import MARKET_ADAPTIVE_PARAMS
        return MARKET_ADAPTIVE_PARAMS.get(market_state, {})
    
    def analyze(self, context: ComposeContext) -> TrendResult:
        """
        分析市场趋势（带平滑机制）
        
        Args:
            context: 包含特征向量的上下文
            
        Returns:
            趋势分析结果
        """
        symbols = self._request.trading_config.symbols
        
        # 提取各类指标
        indicators = self._extract_all_indicators(context, symbols)
        
        # 分析资金流向
        capital_flow_score, cf_reason = self._analyze_capital_flow(indicators)
        
        # 分析趋势方向
        direction_score, dir_reason = self._analyze_trend_direction(indicators)
        
        # 计算原始趋势评分
        raw_trend_score = (
            capital_flow_score * self.CAPITAL_FLOW_WEIGHT +
            direction_score * self.DIRECTION_WEIGHT
        )
        
        # ====== 应用EMA平滑 ======
        if self._smoothed_trend_score is None:
            # 首次运行，直接使用原始评分
            self._smoothed_trend_score = raw_trend_score
        else:
            # EMA平滑: new = alpha * raw + (1-alpha) * old
            self._smoothed_trend_score = (
                self.TREND_SCORE_SMOOTHING * raw_trend_score +
                (1 - self.TREND_SCORE_SMOOTHING) * self._smoothed_trend_score
            )
        
        trend_score = self._smoothed_trend_score
        
        # 检查高风险条件
        is_high_risk, risk_reason = self._check_high_risk(indicators)
        
        # ====== 确定市场状态（带滞后和冷却期）======
        if is_high_risk:
            market_regime = MarketRegime.HIGH_RISK
            strategy_mode = StrategyMode.PAUSE
            bias = GridBias.NEUTRAL
            confidence = 0.7
            # 高风险重置冷却期
            self._cooldown_counter = 0
            self._locked_regime = market_regime
            self._locked_bias = bias
            self._locked_mode = strategy_mode
        else:
            # 计算新的状态（带滞后阈值）
            new_regime, new_mode, new_bias = self._determine_regime_with_hysteresis(trend_score)
            
            # 检查是否需要切换状态
            should_switch = self._should_switch_regime(new_regime, new_bias)
            
            if should_switch:
                # 切换到新状态并重置冷却期
                market_regime = new_regime
                strategy_mode = new_mode
                bias = new_bias
                self._locked_regime = market_regime
                self._locked_bias = bias
                self._locked_mode = strategy_mode
                self._cooldown_counter = 0
                logger.info(
                    f"🔄 Trend regime switched: {market_regime.value}, "
                    f"bias={bias.value}, mode={strategy_mode.value}"
                )
            else:
                # 保持锁定状态
                market_regime = self._locked_regime or new_regime
                strategy_mode = self._locked_mode or new_mode
                bias = self._locked_bias or new_bias
            
            # 增加冷却计数，钳制在上限防止无限超出分母
            self._cooldown_counter = min(
                self._cooldown_counter + 1, self.TREND_SWITCH_COOLDOWN
            )
            
            confidence = self._calculate_confidence(
                capital_flow_score, direction_score, trend_score
            )
        
        # 构建理由
        rationale = self._build_rationale(
            trend_score, capital_flow_score, direction_score,
            cf_reason, dir_reason, risk_reason if is_high_risk else None,
            raw_trend_score  # 添加原始评分用于对比
        )
        
        # 分类市场状态并获取自适应参数
        market_state = self.classify_market_state(indicators)
        adaptive_params = self.get_adaptive_params(market_state)
        
        result = TrendResult(
            trend_score=trend_score,
            capital_flow_score=capital_flow_score,
            direction_score=direction_score,
            market_regime=market_regime,
            bias=bias,
            strategy_mode=strategy_mode,
            confidence=confidence,
            rationale=rationale,
            indicators_snapshot=indicators,
            market_state=market_state,
            adaptive_params=adaptive_params,
        )
        
        logger.info(
            f"📊 TrendAnalyzer: raw={raw_trend_score:.1f} → smoothed={trend_score:.1f}, "
            f"regime={market_regime.value}, mode={strategy_mode.value}, "
            f"bias={bias.value}, market={market_state}, cooldown={self._cooldown_counter}/{self.TREND_SWITCH_COOLDOWN}"
        )
        logger.debug(f"📊 Rationale: {rationale}")
        
        return result
    
    def _determine_regime_with_hysteresis(
        self, trend_score: float
    ) -> Tuple[MarketRegime, StrategyMode, GridBias]:
        """
        带滞后阈值的趋势判定
        
        防止在阈值边界频繁切换
        """
        current_is_trending = (
            self._locked_regime in (MarketRegime.TRENDING_UP, MarketRegime.TRENDING_DOWN)
            if self._locked_regime else False
        )
        
        # 根据当前状态调整阈值
        if current_is_trending:
            # 当前是趋势状态，需要更低的阈值才能回到震荡
            threshold = self.WEAK_TREND_THRESHOLD - self.HYSTERESIS
        else:
            # 当前是震荡状态，需要更高的阈值才能进入趋势
            threshold = self.WEAK_TREND_THRESHOLD + self.HYSTERESIS
        
        if trend_score > threshold:
            return (
                MarketRegime.TRENDING_UP,
                StrategyMode.FOLLOW_TREND_GRID,
                GridBias.LONG,
            )
        elif trend_score < -threshold:
            return (
                MarketRegime.TRENDING_DOWN,
                StrategyMode.FOLLOW_TREND_GRID,
                GridBias.SHORT,
            )
        else:
            return (
                MarketRegime.RANGING,
                StrategyMode.COUNTER_TREND_GRID,
                GridBias.NEUTRAL,
            )
    
    def _should_switch_regime(
        self, new_regime: MarketRegime, new_bias: GridBias
    ) -> bool:
        """
        判断是否应该切换趋势状态
        
        规则：
        1. 首次运行（无锁定状态）-> 允许
        2. 冷却期内 -> 禁止切换
        3. 冷却期结束且状态变化 -> 允许
        """
        # 首次运行
        if self._locked_regime is None:
            return True
        
        # 状态相同，无需切换
        if self._locked_regime == new_regime and self._locked_bias == new_bias:
            return False
        
        # 在冷却期内，禁止切换
        if self._cooldown_counter < self.TREND_SWITCH_COOLDOWN:
            logger.debug(
                f"Trend switch blocked by cooldown: "
                f"{self._cooldown_counter}/{self.TREND_SWITCH_COOLDOWN}"
            )
            return False
        
        # 冷却期结束，允许切换
        return True
    
    def _extract_all_indicators(
        self, context: ComposeContext, symbols: List[str]
    ) -> Dict:
        """从特征向量中提取所有指标"""
        indicators = {
            "funding_rate": {},
            "open_interest": {},
            "oi_velocity": {},  # OI速率（需计算）
            "price": {},
            "ema": {},
            "macd": {},
            "rsi": {},
            "boll": {},
            "volume": {},
        }
        
        for fv in context.features or []:
            symbol = fv.instrument.symbol
            if symbol not in symbols:
                # 清理不再交易 symbol 的历史数据，防止内存泄漏
                self._prev_oi.pop(symbol, None)
                continue
                
            meta = fv.meta or {}
            group = meta.get(FEATURE_GROUP_BY_KEY, "")
            
            # 市场快照数据
            if group == FEATURE_GROUP_BY_MARKET_SNAPSHOT:
                # Funding Rate
                fr = fv.values.get("funding.rate")
                if fr is not None:
                    indicators["funding_rate"][symbol] = float(fr)
                
                # Open Interest
                oi = fv.values.get("open_interest")
                if oi is not None:
                    curr_oi = float(oi)
                    indicators["open_interest"][symbol] = curr_oi
                    
                    # 计算OI速率
                    prev_oi = self._prev_oi.get(symbol)
                    if prev_oi and prev_oi > 0:
                        oi_velocity = (curr_oi - prev_oi) / prev_oi * 100
                        indicators["oi_velocity"][symbol] = oi_velocity
                    
                    # 更新历史OI
                    self._prev_oi[symbol] = curr_oi
                
                # 价格
                price = fv.values.get("price.last")
                change_pct = fv.values.get("price.change_pct")
                if price is not None:
                    indicators["price"][symbol] = {
                        "last": float(price),
                        "change_pct": float(change_pct) if change_pct else 0,
                    }
                
                # 成交量
                vol = fv.values.get("price.volume")
                if vol is not None:
                    indicators["volume"][symbol] = float(vol)
            
            # K线数据（技术指标）
            elif group and group.startswith(FEATURE_GROUP_BY_INTERVAL_PREFIX):
                # EMA
                ema12 = fv.values.get("ema_12")
                ema26 = fv.values.get("ema_26")
                ema50 = fv.values.get("ema_50")
                if all(v is not None for v in [ema12, ema26, ema50]):
                    indicators["ema"][symbol] = {
                        "ema12": float(ema12),
                        "ema26": float(ema26),
                        "ema50": float(ema50),
                    }
                
                # MACD
                macd = fv.values.get("macd")
                macd_signal = fv.values.get("macd_signal")
                macd_hist = fv.values.get("macd_histogram")
                if all(v is not None for v in [macd, macd_signal, macd_hist]):
                    indicators["macd"][symbol] = {
                        "macd": float(macd),
                        "signal": float(macd_signal),
                        "histogram": float(macd_hist),
                    }
                
                # RSI
                rsi = fv.values.get("rsi")
                if rsi is not None:
                    indicators["rsi"][symbol] = float(rsi)
                
                # Bollinger Bands
                bb_upper = fv.values.get("bb_upper")
                bb_middle = fv.values.get("bb_middle")
                bb_lower = fv.values.get("bb_lower")
                close = fv.values.get("close")
                if all(v is not None for v in [bb_upper, bb_middle, bb_lower, close]):
                    indicators["boll"][symbol] = {
                        "upper": float(bb_upper),
                        "middle": float(bb_middle),
                        "lower": float(bb_lower),
                        "close": float(close),
                    }
        
        return indicators
    
    def _analyze_capital_flow(self, indicators: Dict) -> Tuple[float, str]:
        """
        分析资金流向
        
        评分规则：
        - Funding Rate (30%): 负值=多头信号，高正值=空头信号
        - OI变化 (40%): 价涨+OI涨=资金入场做多，价跌+OI涨=资金入场做空
        - OI速率 (30%): 正速率+价涨=多头，正速率+价跌=空头
        
        Returns:
            (评分 -100~+100, 理由)
        """
        scores = []
        reasons = []
        
        # 1. Funding Rate 分析
        fr_values = list(indicators.get("funding_rate", {}).values())
        if fr_values:
            avg_fr = sum(fr_values) / len(fr_values)
            
            if avg_fr < self.FR_BULLISH_THRESHOLD:
                # 空头付费，多头信号
                fr_score = min(100, abs(avg_fr) / 0.0005 * 100)
                reasons.append(f"FR={avg_fr*100:.4f}%(空头付费→多)")
            elif avg_fr > self.FR_BEARISH_THRESHOLD:
                # 多头拥挤，空头信号
                fr_score = -min(100, avg_fr / 0.001 * 100)
                reasons.append(f"FR={avg_fr*100:.4f}%(多头拥挤→空)")
            else:
                fr_score = 0
                reasons.append(f"FR={avg_fr*100:.4f}%(中性)")
            
            scores.append(("fr", fr_score, 0.30))
        
        # 2. OI变化 + 价格方向 分析
        price_data = indicators.get("price", {})
        oi_data = indicators.get("open_interest", {})
        oi_velocity = indicators.get("oi_velocity", {})
        
        for symbol in oi_velocity:
            oi_vel = oi_velocity[symbol]
            price_info = price_data.get(symbol, {})
            price_change = price_info.get("change_pct", 0)
            
            if abs(oi_vel) > 2:  # OI变化超过2%才有意义
                if price_change > 0 and oi_vel > 0:
                    # 价涨 + OI涨 = 资金入场做多
                    oi_score = min(100, oi_vel * 10)
                    reasons.append(f"价↑{price_change:.1f}%+OI↑{oi_vel:.1f}%(多)")
                elif price_change < 0 and oi_vel > 0:
                    # 价跌 + OI涨 = 资金入场做空
                    oi_score = -min(100, oi_vel * 10)
                    reasons.append(f"价↓{abs(price_change):.1f}%+OI↑{oi_vel:.1f}%(空)")
                elif price_change > 0 and oi_vel < 0:
                    # 价涨 + OI跌 = 空头平仓（多头偏弱）
                    oi_score = min(50, abs(oi_vel) * 5)
                    reasons.append(f"价↑+OI↓(空头平仓)")
                else:
                    # 价跌 + OI跌 = 多头平仓（空头偏弱）
                    oi_score = -min(50, abs(oi_vel) * 5)
                    reasons.append(f"价↓+OI↓(多头平仓)")
                
                scores.append(("oi", oi_score, 0.40))
        
        # 3. OI速率分析
        for symbol, vel in oi_velocity.items():
            if abs(vel) > 5:  # 速率超过5%才显著
                vel_score = vel * 6  # 归一化到 ±100
                vel_score = max(-100, min(100, vel_score))
                scores.append(("oi_vel", vel_score, 0.30))
        
        # 加权平均
        if scores:
            total_weight = sum(s[2] for s in scores)
            final_score = sum(s[1] * s[2] for s in scores) / total_weight
        else:
            final_score = 0
        
        reason = "; ".join(reasons) if reasons else "资金流向数据不足"
        return final_score, reason
    
    def _check_ema_crossover_confirmation(self, indicators: Dict) -> Tuple[float, str]:
        """
        多周期EMA交叉确认
        
        规则:
        - 检查多个时间周期的EMA排列
        - 只有2个以上周期同时确认才给出强信号
        - 检查EMA斜率确保是真实趋势而非横盘
        
        Returns:
            (评分 -100~+100, 理由)
        """
        scores = []
        reasons = []
        
        # 定义周期和权重
        intervals_config = [
            ("5m", 0.3),   # 5分钟: 快速响应
            ("15m", 0.4),  # 15分钟: 过滤噪音(权重最高)
            ("1h", 0.3),   # 1小时: 确认趋势
        ]
        
        for interval, weight in intervals_config:
            # 尝试从不同的indicator key中获取EMA数据
            # 可能的key格式: "ema", "ema_5m", "ema_15m", "ema_1h"
            ema_key = f"ema_{interval}" if interval != "5m" else "ema"
            ema_data = indicators.get(ema_key, {})
            
            if not ema_data:
                # 如果没有找到特定周期的数据,尝试使用默认的ema数据
                if interval == "5m":
                    ema_data = indicators.get("ema", {})
            
            for symbol, ema in ema_data.items():
                ema12 = ema.get("ema12")
                ema26 = ema.get("ema26")
                ema50 = ema.get("ema50")
                
                if not all(v is not None for v in [ema12, ema26, ema50]):
                    continue
                
                # 检查EMA排列
                if ema12 > ema26 > ema50:
                    # 多头排列 + 检查斜率(确保是上升趋势而非横盘)
                    slope = (ema12 - ema50) / ema50 * 100
                    if slope > 0.5:  # 至少0.5%的上升斜率
                        score = min(100, slope * 20)
                        scores.append((interval, score, weight))
                        reasons.append(f"{interval}多头({slope:.2f}%)")
                elif ema12 < ema26 < ema50:
                    # 空头排列 + 检查斜率
                    slope = (ema50 - ema12) / ema50 * 100
                    if slope > 0.5:
                        score = -min(100, slope * 20)
                        scores.append((interval, score, weight))
                        reasons.append(f"{interval}空头({slope:.2f}%)")
        
        # 至少2个周期确认才有效
        if len(scores) < 2:
            return 0, f"EMA确认不足({len(scores)}/2+周期)"
        
        # 检查方向一致性
        directions = [1 if s[1] > 0 else -1 for s in scores]
        if len(set(directions)) > 1:
            return 0, f"EMA多周期方向不一致"
        
        # 加权平均
        total_weight = sum(s[2] for s in scores)
        final_score = sum(s[1] * s[2] for s in scores) / total_weight
        
        intervals_str = "+".join([s[0] for s in scores])
        return final_score, f"EMA确认({intervals_str}): {'; '.join(reasons)}"
    
    def _analyze_trend_direction(self, indicators: Dict) -> Tuple[float, str]:
        """
        分析趋势方向
        
        评分规则:
        - EMA交叉确认 (40%): 多周期EMA排列一致性
        - EMA排列 (20%): 单周期多头/空头排列
        - MACD (20%): 柱状图正负
        - RSI (10%): 强弱指标
        - BOLL位置 (10%): 布林带位置
        
        Returns:
            (评分 -100~+100, 理由)
        """
        scores = []
        reasons = []
        
        # 0. 多周期EMA交叉确认 (新增,权重40%)
        ema_confirm_score, ema_confirm_reason = self._check_ema_crossover_confirmation(indicators)
        if abs(ema_confirm_score) > 0:  # 只有确认成功才加入
            scores.append(("ema_crossover", ema_confirm_score, 0.40))
            reasons.append(ema_confirm_reason)
        
        # 1. EMA排列分析 (权重从35%降到20%)
        ema_data = indicators.get("ema", {})
        for symbol, ema in ema_data.items():
            ema12, ema26, ema50 = ema["ema12"], ema["ema26"], ema["ema50"]
            
            if ema12 > ema26 > ema50:
                # 多头排列
                spread = (ema12 - ema50) / ema50 * 100
                ema_score = min(100, spread * 20)
                reasons.append(f"EMA多头排列({spread:.2f}%)")
            elif ema12 < ema26 < ema50:
                # 空头排列
                spread = (ema50 - ema12) / ema50 * 100
                ema_score = -min(100, spread * 20)
                reasons.append(f"EMA空头排列({spread:.2f}%)")
            else:
                # 均线缠绕
                ema_score = 0
                reasons.append("EMA缠绕(震荡)")
            
            scores.append(("ema", ema_score, 0.20))  # 权重从0.35降到0.20
        
        # 2. MACD分析
        macd_data = indicators.get("macd", {})
        for symbol, macd in macd_data.items():
            hist = macd["histogram"]
            
            if hist > 0:
                # MACD柱状图为正
                macd_score = min(100, hist * 1000)  # 归一化
                reasons.append(f"MACD柱+{hist:.4f}")
            else:
                macd_score = max(-100, hist * 1000)
                reasons.append(f"MACD柱{hist:.4f}")
            
            scores.append(("macd", macd_score, 0.20))  # 权重从0.25降到0.20
        
        # 3. RSI分析
        rsi_data = indicators.get("rsi", {})
        for symbol, rsi in rsi_data.items():
            if rsi > self.RSI_BULLISH:
                rsi_score = min(100, (rsi - 50) * 4)
                reasons.append(f"RSI={rsi:.1f}(偏强)")
            elif rsi < self.RSI_BEARISH:
                rsi_score = max(-100, (rsi - 50) * 4)
                reasons.append(f"RSI={rsi:.1f}(偏弱)")
            else:
                rsi_score = (rsi - 50) * 2  # 中性区间弱化
                reasons.append(f"RSI={rsi:.1f}(中性)")
            
            scores.append(("rsi", rsi_score, 0.10))  # 权重从0.20降到0.10
        
        # 4. BOLL位置分析
        boll_data = indicators.get("boll", {})
        for symbol, boll in boll_data.items():
            close = boll["close"]
            upper = boll["upper"]
            middle = boll["middle"]
            lower = boll["lower"]
            
            band_width = upper - lower
            if band_width > 0:
                # 计算价格在布林带中的相对位置 (-1 ~ +1)
                position = (close - middle) / (band_width / 2)
                boll_score = position * 50  # 归一化到 ±50
                
                if position > 0.5:
                    reasons.append(f"BOLL上轨附近({position:.2f})")
                elif position < -0.5:
                    reasons.append(f"BOLL下轨附近({position:.2f})")
                else:
                    reasons.append(f"BOLL中轨附近")
                
                scores.append(("boll", boll_score, 0.10))  # 权重从0.20降到0.10
        
        
        # 5. ATR波动率分析 (新增,权重10%)
        atr_score, atr_reason = self._analyze_volatility(indicators)
        if abs(atr_score) > 0:  # 有ATR数据时才加入
            scores.append(("atr", atr_score, 0.10))
            reasons.append(atr_reason)
        
        # 6. ADX趋势强度分析 (新增,权重10%)  
        adx_score, adx_reason = self._analyze_trend_strength(indicators)
        if abs(adx_score) > 0:  # 有ADX数据时才加入
            scores.append(("adx", adx_score, 0.10))
            reasons.append(adx_reason)
        
        # 加权平均
        if scores:
            total_weight = sum(s[2] for s in scores)
            final_score = sum(s[1] * s[2] for s in scores) / total_weight
        else:
            final_score = 0
        
        reason = "; ".join(reasons) if reasons else "技术指标数据不足"
        return final_score, reason
    
    def _analyze_volatility(self, indicators: Dict) -> Tuple[float, str]:
        """
        ATR波动率分析
        
        规则:
        - ATR过低(<0.5%) → 盘整期,避免开仓
        - ATR适中(0.5-2%) → 正常波动,适合交易
        - ATR过高(>3%) → 高风险,谨慎交易
        
        Returns:
            (评分 -50~+20, 理由)
        """
        scores = []
        reasons = []
        
        atr_data = indicators.get("atr", {})
        price_data = indicators.get("price", {})
        
        for symbol, atr_value in atr_data.items():
            price_info = price_data.get(symbol, {})
            price = price_info.get("last", 0) if isinstance(price_info, dict) else 0
            if price == 0:
                continue
                
            atr_pct = (float(atr_value) / price) * 100
            
            if atr_pct < 0.5:
                # 低波动率,盘整期
                scores.append(-50)  # 负分降低交易意愿
                reasons.append(f"ATR={atr_pct:.2f}%(盘整)")
            elif atr_pct > 3:
                # 高波动率,高风险
                scores.append(-30)
                reasons.append(f"ATR={atr_pct:.2f}%(高风险)")
            else:
                # 正常波动率
                scores.append(20)
                reasons.append(f"ATR={atr_pct:.2f}%(正常)")
        
        avg_score = sum(scores) / len(scores) if scores else 0
        reason = "; ".join(reasons) if reasons else "ATR数据不足"
        return avg_score, reason
    
    def _analyze_trend_strength(self, indicators: Dict) -> Tuple[float, str]:
        """
        ADX趋势强度分析
        
        规则:
        - ADX < 20 → 无趋势/弱趋势
        - 20 <= ADX < 40 → 中等趋势
        - ADX >= 40 → 强趋势
        
        Returns:
            (评分 0~100, 理由)
        """
        scores = []
        reasons = []
        
        adx_data = indicators.get("adx", {})
        
        for symbol, adx_value in adx_data.items():
            adx = float(adx_value)
            
            if adx < 20:
                # 无趋势
                scores.append(0)
                reasons.append(f"ADX={adx:.1f}(无趋势)")
            elif adx < 40:
                # 中等趋势
                score = (adx - 20) * 2.5  # 20->0, 40->50
                scores.append(score)
                reasons.append(f"ADX={adx:.1f}(中等)")
            else:
                # 强趋势
                score = min(100, 50 + (adx - 40) * 2)
                scores.append(score)
                reasons.append(f"ADX={adx:.1f}(强势)")
        
        avg_score = sum(scores) / len(scores) if scores else 0
        reason = "; ".join(reasons) if reasons else "ADX数据不足"
        return avg_score, reason
    
    def _check_volume_confirmation(self, indicators: Dict) -> Tuple[bool, str]:
        """
        成交量确认机制
        
        规则:
        - 突破时成交量放大 > 20% → 有效突破
        - 突破时成交量萎缩 < -10% → 假突破
        
        Returns:
            (是否确认, 原因)
        """
        volume_data = indicators.get("volume", {})
        price_data = indicators.get("price", {})
        
        if not volume_data:
            return True, "成交量数据不足,默认通过"
        
        for symbol in volume_data:
            if isinstance(volume_data[symbol], dict):
                curr_volume = volume_data[symbol].get("current", 0)
                avg_volume = volume_data[symbol].get("avg_20", 0)  # 20周期均量
            else:
                # 如果只有单个值,假设是当前成交量
                curr_volume = float(volume_data[symbol])
                avg_volume = curr_volume  # 没有历史数据,无法判断
                continue
            
            price_info = price_data.get(symbol, {})
            price_change = price_info.get("change_pct", 0) if isinstance(price_info, dict) else 0
            
            if avg_volume == 0:
                continue
                
            volume_ratio = (curr_volume - avg_volume) / avg_volume * 100
            
            # 价格突破方向与成交量变化
            if abs(price_change) > 1:  # 价格变化>1%才检查
                if volume_ratio > 20:
                    return True, f"放量突破(量增{volume_ratio:.1f}%)"
                elif volume_ratio < -10:
                    return False, f"缩量假突破(量减{abs(volume_ratio):.1f}%)"
        
        return True, "成交量正常"
    
    def _check_high_risk(self, indicators: Dict) -> Tuple[bool, str]:
        """
        检查高风险条件
        
        触发条件：
        - Funding Rate极端 (|FR| > 0.15%)
        - 24h价格波动 > 10%
        - RSI极端 (>80 或 <20)
        """
        reasons = []
        
        # 1. Funding Rate极端
        fr_values = list(indicators.get("funding_rate", {}).values())
        if fr_values:
            avg_fr = abs(sum(fr_values) / len(fr_values))
            if avg_fr > self.FR_EXTREME_THRESHOLD:
                reasons.append(f"FR极端({avg_fr*100:.3f}%)")
        
        # 2. 价格大幅波动
        price_data = indicators.get("price", {})
        for symbol, price in price_data.items():
            change = abs(price.get("change_pct", 0))
            if change > 10:
                reasons.append(f"{symbol}波动{change:.1f}%")
        
        # 3. RSI极端
        rsi_data = indicators.get("rsi", {})
        for symbol, rsi in rsi_data.items():
            if rsi > self.RSI_OVERBOUGHT:
                reasons.append(f"{symbol} RSI超买({rsi:.0f})")
            elif rsi < self.RSI_OVERSOLD:
                reasons.append(f"{symbol} RSI超卖({rsi:.0f})")
        
        is_high_risk = len(reasons) >= 2  # 两个或以上风险信号才触发
        return is_high_risk, "; ".join(reasons) if reasons else ""
    
    def _determine_regime_and_mode(
        self, trend_score: float
    ) -> Tuple[MarketRegime, StrategyMode, GridBias]:
        """根据趋势评分确定市场状态、策略模式和网格偏向"""
        
        if trend_score > self.STRONG_TREND_THRESHOLD:
            # 强多头趋势
            return (
                MarketRegime.TRENDING_UP,
                StrategyMode.FOLLOW_TREND_GRID,
                GridBias.LONG,
            )
        elif trend_score > self.WEAK_TREND_THRESHOLD:
            # 弱多头
            return (
                MarketRegime.TRENDING_UP,
                StrategyMode.FOLLOW_TREND_GRID,
                GridBias.LONG,
            )
        elif trend_score < -self.STRONG_TREND_THRESHOLD:
            # 强空头趋势
            return (
                MarketRegime.TRENDING_DOWN,
                StrategyMode.FOLLOW_TREND_GRID,
                GridBias.SHORT,
            )
        elif trend_score < -self.WEAK_TREND_THRESHOLD:
            # 弱空头
            return (
                MarketRegime.TRENDING_DOWN,
                StrategyMode.FOLLOW_TREND_GRID,
                GridBias.SHORT,
            )
        else:
            # 震荡
            return (
                MarketRegime.RANGING,
                StrategyMode.COUNTER_TREND_GRID,
                GridBias.NEUTRAL,
            )
    
    def _calculate_confidence(
        self,
        capital_flow_score: float,
        direction_score: float,
        trend_score: float,
    ) -> float:
        """
        计算置信度
        
        规则：
        - 信号一致性：资金流向和趋势方向同向 → 高置信度
        - 信号强度：评分绝对值越大 → 越高置信度
        - 信号冲突：资金流向和趋势方向相反 → 降低置信度
        """
        # 基础置信度 (基于趋势强度)
        base_confidence = min(1.0, abs(trend_score) / 100 * 0.5 + 0.3)
        
        # 一致性调整
        same_direction = (capital_flow_score * direction_score) > 0
        if same_direction:
            # 信号一致，提高置信度
            consistency_bonus = min(0.2, abs(capital_flow_score) / 500)
            base_confidence += consistency_bonus
        else:
            # 信号冲突，降低置信度
            conflict_penalty = min(0.15, abs(capital_flow_score - direction_score) / 400)
            base_confidence -= conflict_penalty
        
        return max(0.3, min(0.95, base_confidence))
    
    def _build_rationale(
        self,
        trend_score: float,
        capital_flow_score: float,
        direction_score: float,
        capital_flow_reason: str,
        direction_reason: str,
        high_risk_reason: Optional[str] = None,
        raw_trend_score: Optional[float] = None,
    ) -> str:
        """构建判断理由"""
        parts = []
        
        if high_risk_reason:
            parts.append(f"⚠️ {high_risk_reason}")
        
        if raw_trend_score is not None:
            parts.append(f"趋势评分: {trend_score:.1f} (原始: {raw_trend_score:.1f})")
        else:
            parts.append(f"趋势评分: {trend_score:.1f}")
        
        parts.append(f"资金流向({capital_flow_score:+.1f}): {capital_flow_reason}")
        parts.append(f"趋势方向({direction_score:+.1f}): {direction_reason}")
        
        return " | ".join(parts)
    

