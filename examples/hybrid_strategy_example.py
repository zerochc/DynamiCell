"""
混合策略配置示例

演示如何配置和启动混合策略
"""

from valuecell.agents.common.trading.models import (
    ExchangeConfig,
    LLMModelConfig,
    MarketType,
    TradingConfig,
    TradingMode,
    UserRequest,
)
from valuecell.agents.common.trading._internal.runtime import create_strategy_runtime


async def create_hybrid_strategy():
    """创建混合策略示例"""
    
    # 1. LLM 配置
    llm_config = LLMModelConfig(
        provider="openai",  # 或 "google" 使用 Gemini
        model_id="gpt-4",
        api_key="YOUR_API_KEY",
    )
    
    # 2. 交易所配置
    exchange_config = ExchangeConfig(
        exchange_id="binance",
        trading_mode=TradingMode.LIVE,  # 或 VIRTUAL 用于回测
        market_type=MarketType.SWAP,
        api_key="YOUR_BINANCE_API_KEY",
        secret_key="YOUR_BINANCE_SECRET",
        testnet=True,  # 使用测试网
    )
    
    # 3. 交易策略配置
    trading_config = TradingConfig(
        # === 基础配置 ===
        symbols=["SOL/USDT", "BTC/USDT"],
        initial_capital=1000.0,
        initial_free_cash=1000.0,
        max_leverage=5.0,
        decide_interval=60,  # 每 60 秒执行一次决策
        
        # === 混合策略配置 ⭐ ===
        hybrid_strategy_enabled=True,  # 启用混合策略！
        
        # 可选参数（有默认值，通常不需要改）
        ai_prediction_interval_sec=300,  # AI 每 5 分钟预测一次
        ai_min_confidence=0.7,           # AI 置信度阈值 70%
        retry_interval_sec=10,           # 数据获取失败时重试间隔
        
        # === 止盈止损配置 ===
        take_profit_pct=22.0,
        stop_loss_pct=-20.0,
        
        # === 分批止盈配置 ===
        partial_tp_enabled=True,
        partial_tp_threshold_pct=15.0,
        partial_tp_close_ratio=0.3,
        trailing_stop_drawdown_pct=3.0,
    )
    
    # 4. 创建完整请求
    request = UserRequest(
        llm_model_config=llm_config,
        exchange_config=exchange_config,
        trading_config=trading_config,
    )
    
    # 5. 创建运行时（会自动选择 HybridComposer）
    runtime = await create_strategy_runtime(request)
    
    print("✅ 混合策略已创建")
    print(f"📊 使用 Composer: HybridComposer")
    print(f"🔄 决策周期: {trading_config.decide_interval}秒")
    print(f"🧠 AI 预测周期: {trading_config.ai_prediction_interval_sec}秒")
    print(f"📈 每 {trading_config.ai_prediction_interval_sec // trading_config.decide_interval} 个周期调用一次 AI")
    
    return runtime


# 使用示例
if __name__ == "__main__":
    import asyncio
    
    async def main():
        # 创建混合策略
        runtime = await create_hybrid_strategy()
        
        # 执行决策循环
        while True:
            result = await runtime.coordinator.run_once()
            print(f"📝 决策完成: {len(result.instructions)} 条指令")
            await asyncio.sleep(60)  # 等待下一个周期
    
    asyncio.run(main())
