import { useGetMarketStateAndScores } from "@/api/strategy";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import type { Strategy } from "@/types/strategy";
import { TrendingDown, TrendingUp, Activity, BarChart3 } from "lucide-react";

interface MarketStateScoresProps {
  strategy: Strategy;
}

export function MarketStateScores({ strategy }: MarketStateScoresProps) {
  // 只有启用动态策略时才显示
  if (!strategy.enable_dynamic_strategy || !strategy.dynamic_config) {
    return null;
  }

  const { baseStrategy, riskMode } = strategy.dynamic_config;
  const symbol = strategy.symbol;
  
  // 将 baseStrategy 数组转换为逗号分隔的字符串
  const baseStrategiesStr = baseStrategy?.join(",") || "TREND,GRID,BREAKOUT,ARBITRAGE";

  const { data: marketData, isLoading } = useGetMarketStateAndScores(
    symbol,
    baseStrategiesStr,
    riskMode,
    strategy.exchange_id,
  );

  if (isLoading) {
    return (
      <Card className="w-full">
        <CardHeader>
          <CardTitle>市场状态分析</CardTitle>
          <CardDescription>加载中...</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-32 w-full" />
        </CardContent>
      </Card>
    );
  }

  if (!marketData) {
    return null;
  }

  const { currentState, strategyScores, recommendedStrategy, marketIndicators } =
    marketData;

  // 获取评分最高的策略
  const topStrategy = strategyScores.reduce(
    (max, current) => (current.score > max.score ? current : max),
    strategyScores[0],
  );

  return (
    <Card className="w-full">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Activity className="h-5 w-5" />
          市场状态分析
        </CardTitle>
        <CardDescription>{currentState}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {/* 推荐策略 */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-medium text-sm">推荐策略</span>
            <Badge variant="default" className="text-sm">
              {recommendedStrategy}
            </Badge>
          </div>
        </div>

        {/* 策略评分 */}
        <div className="space-y-3">
          <span className="font-medium text-sm">策略评分</span>
          <div className="space-y-2">
            {strategyScores.map((strategy) => (
              <div key={strategy.name} className="space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-sm text-gray-600">{strategy.name}</span>
                  <span className="font-medium text-sm">{strategy.score.toFixed(1)}</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-gray-200">
                  <div
                    className={`h-full transition-all ${
                      strategy.name === topStrategy.name
                        ? "bg-blue-500"
                        : "bg-gray-400"
                    }`}
                    style={{ width: `${strategy.score}%` }}
                  />
                </div>
                {strategy.reason && (
                  <p className="text-xs text-gray-500">{strategy.reason}</p>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* 市场指标 */}
        <div className="space-y-3">
          <span className="font-medium text-sm">市场指标</span>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1 rounded-lg border p-3">
              <div className="flex items-center gap-2 text-xs text-gray-500">
                <TrendingUp className="h-4 w-4" />
                波动率
              </div>
              <div className="font-semibold text-lg">
                {(marketIndicators.volatility * 100).toFixed(1)}%
              </div>
            </div>

            <div className="space-y-1 rounded-lg border p-3">
              <div className="flex items-center gap-2 text-xs text-gray-500">
                <Activity className="h-4 w-4" />
                趋势强度
              </div>
              <div className="font-semibold text-lg">
                {(marketIndicators.trendStrength * 100).toFixed(1)}%
              </div>
            </div>

            <div className="space-y-1 rounded-lg border p-3">
              <div className="flex items-center gap-2 text-xs text-gray-500">
                <BarChart3 className="h-4 w-4" />
                成交量比率
              </div>
              <div className="font-semibold text-lg">
                {marketIndicators.volumeRatio.toFixed(2)}x
              </div>
            </div>

            <div className="space-y-1 rounded-lg border p-3">
              <div className="flex items-center gap-2 text-xs text-gray-500">
                {marketIndicators.marketSentiment > 0.5 ? (
                  <TrendingUp className="h-4 w-4" />
                ) : (
                  <TrendingDown className="h-4 w-4" />
                )}
                市场情绪
              </div>
              <div className="font-semibold text-lg">
                {(marketIndicators.marketSentiment * 100).toFixed(1)}%
              </div>
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

