"""
AI 趋势预测器 (Trend Predictor)

使用 LLM 分析市场特征和历史数据，预测市场趋势并提供策略建议。
"""

from __future__ import annotations

from typing import Optional

from agno.agent import Agent as AgnoAgent
from loguru import logger

from valuecell.agents.common.trading.constants import (
    FEATURE_GROUP_BY_KEY,
    FEATURE_GROUP_BY_MARKET_SNAPSHOT,
)
from valuecell.agents.common.trading.models import (
    ComposeContext,
    GridBias,
    GridParams,
    MarketRegime,
    PredictionResult,
    StrategyMode,
    UserRequest,
)
from valuecell.utils import model as model_utils

SYSTEM_PROMPT = """你是一个专业的加密货币趋势分析专家。

任务：根据当前市场数据和技术指标，判断市场状态并提供网格交易策略建议。

分析要点：
1. **趋势判断**：基于价格、EMA、成交量、资金费率、持仓量变化
2. **风险评估**：识别极端市场条件（资金费率过高、订单簿失衡、量价背离）
3. **策略选择**：根据市场状态选择合适的网格模式
4. **参数建议**：提供网格步长、层数、偏向等参数

响应格式：
- market_regime: 市场状态（trending_up/trending_down/ranging/high_risk）
- confidence: 预测置信度 (0-1)，必须基于信号的一致性计算
- strategy_mode: 策略模式（follow_trend_grid/counter_trend_grid/pause）
- grid_params: 网格参数（bias, step_pct, max_steps）
- rationale: 分析理由（简洁说明判断依据和置信度来源）

置信度计算规则（CRITICAL - 优化版）：

核心原则：
1. 避免输出固定值（如 0.65），必须根据信号强度动态评分
2. 风险识别优先：HIGH_RISK 判断本身就是高价值信号，应给予足够置信度
3. 信号冲突不等于低置信：单边强趋势即使有局部冲突，整体仍是高置信

高置信度 (0.70 ~ 0.95)：
- **明确单边趋势**：单日价格变化 ≥5% + 成交量显著放大（>1.5x 均值）
- **资金费率极端**：|funding_rate| > 0.05%（强多头或空头情绪）
- **多周期共振**：1m/5m/15m 趋势方向一致，且波动率持续扩大
- **突破关键位**：价格突破近期高低点 + 伴随量价齐升/齐跌

评分细则：
- 基础分 0.70：满足单一强信号（如单日 ±5% 变化）
- +0.05：成交量放大 >1.5x
- +0.05：资金费率配合趋势方向
- +0.05：多周期K线形态一致
- +0.05：波动率(ATR)突破历史均值 >30%
- +0.05：持仓量(OI)异常变化 >10%
- 最高 0.95（避免过度自信）

中置信度 (0.50 ~ 0.70)：
- **中等趋势/波动**：单日价格变化 2%~5%
- **单一信号具备**：价格突破但无成交量配合，或成交量放大但价格震荡
- **HIGH_RISK 识别**：即使信号有冲突，只要波动率明显扩大（单日 ±5% 或 ATR 跳升），
  HIGH_RISK 判断本身就值得 ≥0.55 的置信度

评分细则：
- 基础分 0.50：市场有一定波动但方向不明确
- +0.05：单日变化 2%~5%
- +0.05：成交量略高于均值
- +0.05：资金费率有倾向但不极端
- +0.05：判断为 HIGH_RISK（高波动本身就是重要信号）

低置信度 (0.30 ~ 0.50)：
- **震荡无方向**：价格在窄幅区间（<2%）反复横盘
- **信号严重冲突**：价格涨但量跌，或价格跌但资金费率极端多头
- **数据质量差**：成交量极低、流动性不足

⚠️ 特别规则（CRITICAL）：
**HIGH_RISK 判断优先**：
如果市场符合以下任一条件，无论信号是否冲突，都应输出 ≥0.55 的置信度：
- 单日价格变化 ≥5%
- 波动率(ATR) 突破 30日均值 >30%
- 24h 价格振幅 >10%

理由：高波动/高风险环境下，**识别风险本身** 就是高价值的决策，
应给予足够置信度以触发风险保护机制（如 PAUSE 模式）。

禁止固定值：
- **禁止**始终输出 0.65、0.70 等固定值
- 必须根据当前市场的实际信号强度动态计算
- 正常市场下，置信度应呈现一定分布（0.4~0.9），而非集中在某一点


网格动态步长规则（CRITICAL）：
- **强趋势/高波动**：显著增大 step_pct（建议 >0.008，即 >0.8%），以捕捉大趋势并防止在单边行情中过早打满仓位。
- **震荡/低波动**：减小 step_pct（建议 0.003-0.006），以捕捉微小波动。
- step_pct 绝对下限 0.003。

严格要求：
- step_pct >= 0.003 (最小 0.3% 防止 min_notional 拒绝)
- 量价严重背离时谨慎判断趋势

🔥 HIGH_RISK 判断规则（CRITICAL - 量化优化版）：

⚠️ 核心：HIGH_RISK是极端异常，非常规波动
- 避免过度保守：5%变化是常见的，不应立即PAUSE
- 多维度确认：多个指标同时异常
- 利用技术指标：EMA、MACD、ATR、量、费率综合判断

🎯 触发条件（满足组合之一）：
A) 极端波动+流动性枯竭：单日≥8% AND 量<0.5x OR 24h振幅>15%
B) 技术崩溃：EMA乖离>10% AND MACD柱变>50% AND ATR突破>50%
C) 费率极端：|funding_rate|>2.0% OR 费率价格严重背离
D) 量价背离：涨>5% 但量<0.7x AND OI降>10%
E) 连续恶化：连续3周期累计>10% AND ATR持续升 AND 量>1.8x

📊 正常波动（不应HIGH_RISK）：
- 5%-7%变化+量正常 → TRENDING
- 突破+EMA多头+MACD金叉 → TRENDING_UP
示例：SOL-6%+量1.8x+EMA空头 → TRENDING_DOWN (非HIGH_RISK)
"""


class TrendPredictor:
    """AI 趋势预测器"""
    
    def __init__(self, request: UserRequest) -> None:
        self._request = request
    
    async def predict(
        self, 
        context: ComposeContext, 
        previous_prediction: Optional[PredictionResult] = None
    ) -> Optional[PredictionResult]:
        """
        预测市场趋势并提供策略建议
        
        Args:
            context: 包含特征向量、持仓、历史摘要等的上下文
            previous_prediction: 上一次的预测结果（用于保持分析连续性）
            
        Returns:
            预测结果，失败时返回 None
        """
        try:
            # 提取关键指标
            indicators = self._extract_indicators(context)
            
            # 提取 K 线数据
            kline_data = self._extract_klines(context)
            
            # 构建输入数据
            payload = {
                "symbols": self._request.trading_config.symbols,
                "indicators": indicators,
                "klines": kline_data,  # 添加 K 线数据
                "portfolio": {
                    "equity": float(context.portfolio.total_value or 0),
                    "buying_power": float(context.portfolio.buying_power or 0),
                    "positions": {
                        symbol: {
                            "quantity": float(pos.quantity),
                            "avg_price": float(pos.avg_price or 0),
                            "unrealized_pnl": float(pos.unrealized_pnl or 0),
                        }
                        for symbol, pos in context.portfolio.positions.items()
                        if pos.quantity != 0
                    },
                },
                "config": {
                    "decide_interval": self._request.trading_config.decide_interval,
                    "ai_prediction_interval": self._request.trading_config.ai_prediction_interval_sec,
                    "max_leverage": self._request.trading_config.max_leverage,
                },
            }
            
            # 添加历史摘要（如果有）
            if context.digest:
                try:
                    # TradeDigest 没有 summary 属性，需要格式化为字符串
                    digest_dict = context.digest.model_dump()
                    digest_str = f"Sharpe Ratio: {digest_dict.get('sharpe_ratio', 'N/A')}, "
                    digest_str += f"Instruments: {len(digest_dict.get('by_instrument', {}))}"
                    payload["recent_history"] = digest_str
                except Exception as e:
                    logger.debug(f"Failed to format digest: {e}")
            
            # 构建提示词（包含上一次预测）
            prompt = self._build_analysis_prompt(payload, previous_prediction)
            
            # 创建 LLM Agent
            cfg = self._request.llm_model_config
            model = model_utils.create_model_with_provider(
                provider=cfg.provider,
                model_id=cfg.model_id,
                api_key=cfg.api_key,
            )
            
            agent = AgnoAgent(
                model=model,
                output_schema=PredictionResult,
                markdown=False,
                instructions=[SYSTEM_PROMPT],
                use_json_mode=model_utils.model_should_use_json_mode(model),
            )
            
            # 调用 LLM
            response = await agent.arun(prompt)
            content = getattr(response, "content", None) or response
            
            if isinstance(content, PredictionResult):
                # 记录指标快照用于事后验证
                content.indicators_snapshot = indicators
                
                logger.info(
                    f"✅ AI Prediction: {content.market_regime.value} "
                    f"(confidence: {content.confidence:.2f}, mode: {content.strategy_mode.value})"
                )
                logger.debug(f"Rationale: {content.rationale}")
                
                return content
            
            logger.warning(f"AI prediction failed validation: {content}")
            return None
            
        except Exception as e:
            logger.error(f"Trend prediction error: {e}", exc_info=True)
            return None
    
    def _extract_indicators(self, context: ComposeContext) -> dict:
        """从特征向量中提取关键指标"""
        indicators = {
            "price": {},
            "funding_rate": {},
            "oi_velocity": {},
            "orderbook_pressure": {},
            "volume": {},
        }
        
        for fv in context.features:
            symbol = fv.instrument.symbol
            meta = fv.meta or {}
            group = meta.get(FEATURE_GROUP_BY_KEY)
            
            # 市场快照特征
            if group == FEATURE_GROUP_BY_MARKET_SNAPSHOT:
                price = fv.values.get("price.last")
                if price:
                    indicators["price"][symbol] = {
                        "last": float(price),
                        "change_pct": float(fv.values.get("price.change_pct", 0)),
                    }
                
                fr = fv.values.get("funding.rate")
                if fr is not None:
                    indicators["funding_rate"][symbol] = float(fr)
                
                vol = fv.values.get("price.volume")
                if vol:
                    indicators["volume"][symbol] = float(vol)
            
            # 订单簿特征
            elif group == "orderbook_snapshot":
                obp = fv.values.get("orderbook.pressure")
                if obp is not None:
                    indicators["orderbook_pressure"][symbol] = {
                        "obp": float(obp),
                        "spread_pct": float(fv.values.get("orderbook.spread_pct", 0)),
                    }
        return indicators
    
    def _extract_klines(self, context: ComposeContext) -> dict:
        """
        从特征向量中提取 K 线数据
        
        根据 AI 预测间隔自动选择合适的时间周期：
        - <= 60s: 使用 1m 数据
        - <= 300s: 使用 5m 数据  
        - <= 900s: 使用 15m 数据
        - > 900s: 使用 1h 数据
        """
        from valuecell.agents.common.trading.constants import FEATURE_GROUP_BY_KEY
        
        # 确定使用的时间周期
        ai_interval = self._request.trading_config.ai_prediction_interval_sec
        if ai_interval <= 60:
            target_interval = "1m"
            max_candles = 100
        elif ai_interval <= 300:
            target_interval = "5m"
            max_candles = 100
        elif ai_interval <= 900:
            target_interval = "15m"
            max_candles = 100
        else:
            target_interval = "1h"
            max_candles = 100
        
        klines_by_symbol = {}
        
        for fv in context.features:
            symbol = fv.instrument.symbol
            meta = fv.meta or {}
            group = meta.get(FEATURE_GROUP_BY_KEY)
            
            # 查找蜡烛图特征
            if group and group.startswith("candle_"):
                # group 格式: "candle_1m_300" 或 "candle_5m_240"
                parts = group.split("_")
                if len(parts) >= 2:
                    interval = parts[1]  # "1m", "5m" 等
                    
                    # 只提取目标时间周期的数据
                    if interval == target_interval:
                        if symbol not in klines_by_symbol:
                            klines_by_symbol[symbol] = {
                                "interval": interval,
                                "candles": []
                            }
                        
                        # 提取 OHLCV 数据
                        candle = {
                            "timestamp": fv.ts,
                            "open": float(fv.values.get("candle.open", 0)),
                            "high": float(fv.values.get("candle.high", 0)),
                            "low": float(fv.values.get("candle.low", 0)),
                            "close": float(fv.values.get("candle.close", 0)),
                            "volume": float(fv.values.get("candle.volume", 0)),
                        }
                        klines_by_symbol[symbol]["candles"].append(candle)
        
        # 限制 K 线数量并排序（最新的在后）
        for symbol in klines_by_symbol:
            candles = klines_by_symbol[symbol]["candles"]
            # 按时间排序（最旧到最新）
            candles.sort(key=lambda x: x["timestamp"])
            # 只保留最近的 N 根
            klines_by_symbol[symbol]["candles"] = candles[-max_candles:]
        
        return klines_by_symbol
    
    def _build_analysis_prompt(
        self, 
        payload: dict,
        previous_prediction: Optional[PredictionResult] = None
    ) -> str:
        """构建完整的市场分析提示词"""
        from datetime import datetime
        
        symbols = payload.get("symbols", [])
        indicators = payload.get("indicators", {})
        klines = payload.get("klines", {})
        portfolio = payload.get("portfolio", {})
        config = payload.get("config", {})
        
        # 构建类似用户示例的格式化提示词
        prompt_parts = []
        
        # 0. 上一次分析回顾（时序连续性）
        if previous_prediction:
            prompt_parts.append("=== 上一次分析回顾 ===")
            prompt_parts.append(f"上次状态: {previous_prediction.market_regime.value}")
            prompt_parts.append(f"上次置信度: {previous_prediction.confidence:.2f}")
            prompt_parts.append(f"上次策略: {previous_prediction.strategy_mode.value}")
            prompt_parts.append(f"上次 Bias: {previous_prediction.grid_params.bias.value}")
            prompt_parts.append(f"上次理由概要: {previous_prediction.rationale[:200]}...")
            prompt_parts.append("")
            prompt_parts.append("CRITICAL: 请保持分析的连续性 (Continuity)。除非有强有力的新证据表明市场发生了显著变化，否则不要轻易改变对趋势的判断。避免在无意义的震荡中频繁切换状态。")
            prompt_parts.append("")
            
        # 1. 分析上下文
        prompt_parts.append("=== 分析上下文 ===")
        prompt_parts.append(f"交易对: {', '.join(symbols)}")
        prompt_parts.append(f"AI 预测周期: {config.get('ai_prediction_interval', 300)}秒")
        prompt_parts.append(f"决策周期: {config.get('decide_interval', 60)}秒")
        prompt_parts.append(f"分析时间 (UTC): {datetime.utcnow().isoformat()}Z")
        prompt_parts.append("")
        
        # 2. 当前市场数据
        prompt_parts.append("=== 当前市场数据 ===")
        for symbol in symbols:
            price_info = indicators.get("price", {}).get(symbol, {})
            fr = indicators.get("funding_rate", {}).get(symbol, 0)
            vol = indicators.get("volume", {}).get(symbol, 0)
            obp_info = indicators.get("orderbook_pressure", {}).get(symbol, {})
            
            prompt_parts.append(f"**{symbol}**:")
            prompt_parts.append(f"  当前价格: ${price_info.get('last', 0):.2f}")
            prompt_parts.append(f"  24h 涨跌: {price_info.get('change_pct', 0):.2f}%")
            prompt_parts.append(f"  成交量: ${vol:,.0f}")
            prompt_parts.append(f"  资金费率: {fr * 100:.4f}%")
            if obp_info:
                prompt_parts.append(f"  订单簿压力 (OBP): {obp_info.get('obp', 0):.3f}")
                prompt_parts.append(f"  买卖价差: {obp_info.get('spread_pct', 0):.3f}%")
        prompt_parts.append("")
        
        # 3. K 线数据（关键！）
        prompt_parts.append("=== K 线数据 ===")
        for symbol in symbols:
            if symbol in klines:
                kline_info = klines[symbol]
                candles = kline_info.get("candles", [])
                interval = kline_info.get("interval", "1m")
                
                prompt_parts.append(f"**{symbol} - {interval} K线** (最近 {len(candles)} 根):")
                prompt_parts.append("")
                
                # 格式化 K 线数据（类似用户示例）
                for candle in candles[-20:]:  # 只显示最近 20 根
                    ts = datetime.fromtimestamp(candle["timestamp"] / 1000).strftime("%Y-%m-%d %H:%M")
                    o = candle["open"]
                    h = candle["high"]
                    l = candle["low"]
                    c = candle["close"]
                    v = candle["volume"]
                    change_pct = ((c - o) / o * 100) if o > 0 else 0
                    
                    prompt_parts.append(
                        f"[{ts}] O:{o:.2f} H:{h:.2f} L:{l:.2f} C:{c:.2f} "
                        f"({change_pct:+.2f}%) Vol:{v:,.0f}"
                    )
                
                # K 线摘要
                if candles:
                    first_close = candles[0]["close"]
                    last_close = candles[-1]["close"]
                    period_change = ((last_close - first_close) / first_close * 100) if first_close > 0 else 0
                    high_prices = [c["high"] for c in candles]
                    low_prices = [c["low"] for c in candles]
                    
                    prompt_parts.append("")
                    prompt_parts.append("--- 周期摘要 ---")
                    prompt_parts.append(f"周期涨跌: {period_change:+.2f}%")
                    prompt_parts.append(f"高低区间: ${min(low_prices):.2f} - ${max(high_prices):.2f}")
                    prompt_parts.append(f"总成交量: {sum(c['volume'] for c in candles):,.0f}")
        
        prompt_parts.append("")
        
        # 4. 持仓信息
        positions = portfolio.get("positions", {})
        if positions:
            prompt_parts.append("=== 当前持仓 ===")
            for symbol, pos in positions.items():
                prompt_parts.append(
                    f"{symbol}: 数量={pos['quantity']:.4f}, "
                    f"均价=${pos['avg_price']:.2f}, "
                    f"未实现盈亏=${pos['unrealized_pnl']:.2f}"
                )
        else:
            prompt_parts.append("=== 当前持仓 ===")
            prompt_parts.append("无持仓")
        
        prompt_parts.append("")
        
        # 5. 分析要求
        prompt_parts.append("=== 分析要求 ===")
        prompt_parts.append("请综合考虑：")
        prompt_parts.append("1. **K 线形态**：趋势、支撑阻力、形态特征")
        prompt_parts.append("2. **价格动能**：成交量配合、价格波动")
        prompt_parts.append("3. **资金费率**：极端值（±1.5%）风险")
        prompt_parts.append("4. **订单簿**：买卖压力、流动性")
        prompt_parts.append("5. **持仓冲突**：避免与现有持仓方向冲突")
        prompt_parts.append("")
        prompt_parts.append("以 JSON 格式返回预测结果（market_regime, confidence, strategy_mode, grid_params, rationale）")
        
        return "\n".join(prompt_parts)
    
    def _format_payload(self, payload: dict) -> str:
        """格式化输入数据为易读的字符串"""
        import json
        return json.dumps(payload, indent=2, ensure_ascii=False)
