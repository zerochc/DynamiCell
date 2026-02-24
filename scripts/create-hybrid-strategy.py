#!/usr/bin/env python3
"""
通过 API 创建混合策略

这个脚本绕过前端，直接调用后端 API 创建混合策略
"""

import requests
import json

# 配置
API_BASE_URL = "http://localhost:8000"

def create_hybrid_strategy():
    """创建混合策略"""
    
    # 策略配置
    strategy_config = {
        "llm_model_config": {
            "provider": "openai",  # 或 "google"
            "model_id": "gpt-4",
            "api_key": "YOUR_OPENAI_API_KEY"  # ⚠️ 替换为你的 API Key
        },
        "exchange_config": {
            "exchange_id": "binance",
            "trading_mode": "LIVE",  # 或 "VIRTUAL"
            "market_type": "SWAP",
            "api_key": "YOUR_BINANCE_API_KEY",      # ⚠️ 替换
            "secret_key": "YOUR_BINANCE_SECRET",    # ⚠️ 替换
            "testnet": True  # 建议先用测试网
        },
        "trading_config": {
            # 基础配置
            "symbols": ["SOL/USDT", "BTC/USDT"],
            "initial_capital": 1000.0,
            "initial_free_cash": 1000.0,
            "max_leverage": 5.0,
            "decide_interval": 60,
            
            # ⭐ 混合策略配置
            "hybrid_strategy_enabled": True,
            "ai_prediction_interval_sec": 300,  # 5分钟
            "ai_min_confidence": 0.7,
            "retry_interval_sec": 10,
            
            # 止盈止损
            "take_profit_pct": 22.0,
            "stop_loss_pct": -20.0,
            
            # 分批止盈
            "partial_tp_enabled": True,
            "partial_tp_threshold_pct": 15.0,
            "partial_tp_close_ratio": 0.3,
            "trailing_stop_drawdown_pct": 3.0
        },
        "strategy_agent_request": {
            "name": "混合策略-SOL/BTC",
            "description": "AI预测(5分钟) + 网格执行(60秒)"
        }
    }
    
    # 发送请求
    print("🚀 正在创建混合策略...")
    print(f"📡 API: {API_BASE_URL}/api/strategy-agent/start")
    
    response = requests.post(
        f"{API_BASE_URL}/api/strategy-agent/start",
        json=strategy_config,
        headers={"Content-Type": "application/json"}
    )
    
    if response.status_code == 200:
        result = response.json()
        print("✅ 策略创建成功！")
        print(f"📋 策略ID: {result.get('data', {}).get('strategy_id')}")
        print(f"📊 配置: {json.dumps(result, indent=2, ensure_ascii=False)}")
        return result
    else:
        print(f"❌ 创建失败: {response.status_code}")
        print(f"错误信息: {response.text}")
        return None


if __name__ == "__main__":
    print("=" * 50)
    print("  混合策略创建工具")
    print("=" * 50)
    print()
    print("⚠️  请先修改脚本中的以下配置：")
    print("  1. OPENAI_API_KEY 或 GEMINI_API_KEY")
    print("  2. BINANCE_API_KEY")
    print("  3. BINANCE_SECRET_KEY")
    print()
    
    input("按 Enter 继续...")
    
    result = create_hybrid_strategy()
    
    if result:
        print()
        print("🎉 下一步:")
        print("  1. 访问前端查看策略: http://localhost:3000/agent")
        print("  2. 查看日志: docker-compose logs -f")
        print("  3. 监控策略执行情况")
