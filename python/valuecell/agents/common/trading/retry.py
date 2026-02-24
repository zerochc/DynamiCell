"""
通用重试机制 (Generic Retry Mechanism)

提供异步操作的通用重试功能，支持重试时间追踪，确保重试时间不计入业务周期计算。
用于混合策略中的数据获取和 AI 预测等关键操作。
"""

from __future__ import annotations

import asyncio
from typing import Callable, Optional, TypeVar

from loguru import logger

T = TypeVar('T')


class DataFetchError(Exception):
    """数据获取失败的专用异常"""
    pass


class RetryContext:
    """
    重试上下文 - 记录重试状态及时间消耗
    
    用于追踪异步操作的重试状态，确保重试时间不计入业务周期计算。
    """
    
    def __init__(self) -> None:
        self.in_retry_mode: bool = False
        self.retry_count: int = 0
        self.last_success_time: Optional[float] = None
        self.total_retry_time: float = 0.0  # 累计重试耗时（秒）
        self._retry_start_time: Optional[float] = None
    
    def start_retry(self) -> None:
        """开始重试，记录开始时间"""
        if not self.in_retry_mode:
            self.in_retry_mode = True
            self._retry_start_time = asyncio.get_event_loop().time()
    
    def end_retry(self) -> None:
        """结束重试，累计重试耗时"""
        if self.in_retry_mode and self._retry_start_time:
            retry_duration = asyncio.get_event_loop().time() - self._retry_start_time
            self.total_retry_time += retry_duration
            logger.info(
                f"✅ Retry session ended: duration={retry_duration:.1f}s, "
                f"total_retry_time={self.total_retry_time:.1f}s"
            )
        
        self.in_retry_mode = False
        self._retry_start_time = None
        self.retry_count = 0


async def retry_with_backoff(
    func: Callable[..., T],
    *args,
    max_retries: Optional[int] = None,
    retry_interval: int = 10,
    retry_context: Optional[RetryContext] = None,
    error_message: str = "Operation failed",
    **kwargs
) -> Optional[T]:
    """
    通用异步重试包装器
    
    对异步函数进行包装，失败时自动重试，成功后恢复。支持无限重试模式。
    
    Args:
        func: 要执行的异步函数
        *args: 位置参数
        max_retries: 最大重试次数，None=无限重试直到成功
        retry_interval: 重试间隔（秒）
        retry_context: 重试上下文对象，用于状态跟踪和时间记录
        error_message: 错误日志前缀
        **kwargs: 关键字参数
        
    Returns:
        函数执行结果，失败返回 None（仅在设置了 max_retries 时）
        
    Examples:
        # 无限重试直到成功（用于关键数据获取）
        data = await retry_with_backoff(
            fetch_market_data,
            symbols=["BTC/USDT"],
            retry_context=context,
            error_message="Failed to fetch market data"
        )
        
        # 有限重试（用于非关键操作）
        result = await retry_with_backoff(
            send_notification,
            max_retries=3,
            error_message="Failed to send notification"
        )
    """
    attempt = 0
    ctx = retry_context or RetryContext()
    
    while True:
        attempt += 1
        try:
            result = await func(*args, **kwargs)
            
            # 成功恢复
            if ctx.in_retry_mode:
                ctx.end_retry()
                logger.success(
                    f"✅ {error_message} - Recovered after {attempt} attempts"
                )
            
            ctx.last_success_time = asyncio.get_event_loop().time()
            return result
            
        except Exception as e:
            if not ctx.in_retry_mode:
                ctx.start_retry()
                logger.warning(
                    f"⚠️ {error_message}: {e}. "
                    f"Entering retry mode (interval: {retry_interval}s)"
                )
            
            ctx.retry_count += 1
            
            # 检查是否达到最大重试次数
            if max_retries is not None and attempt >= max_retries:
                ctx.end_retry()
                logger.error(
                    f"❌ {error_message} - Max retries ({max_retries}) exceeded. "
                    f"Last error: {e}"
                )
                return None
            
            # 每 5 次重试输出一次日志，避免刷屏
            if attempt % 5 == 0:
                logger.warning(
                    f"🔄 Still retrying: {error_message} - Attempt {attempt}"
                )
            
            await asyncio.sleep(retry_interval)
