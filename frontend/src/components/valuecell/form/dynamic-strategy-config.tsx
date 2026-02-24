import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import type {
    DynamicStrategyConfig,
    BaseStrategyType,
    SwitchMode,
    RiskMode,
} from "@/types/strategy";

interface DynamicStrategyConfigFormProps {
    value: DynamicStrategyConfig;
    onChange: (config: DynamicStrategyConfig) => void;
}

const BASE_STRATEGIES: { value: BaseStrategyType; label: string }[] = [
    { value: "TREND", label: "趋势策略" },
    { value: "GRID", label: "网格策略" },
    { value: "BREAKOUT", label: "突破策略" },
    { value: "ARBITRAGE", label: "套利策略" },
];

const SWITCH_MODES: { value: SwitchMode; label: string }[] = [
    { value: "SCORE", label: "评分自动切换" },
    { value: "MANUAL", label: "手动指定" },
];

const RISK_MODES: { value: RiskMode; label: string }[] = [
    { value: "AGGRESSIVE", label: "激进" },
    { value: "NEUTRAL", label: "中性" },
    { value: "DEFENSIVE", label: "防守" },
];

export function DynamicStrategyConfigForm({
    value,
    onChange,
}: DynamicStrategyConfigFormProps) {
    const updateConfig = (updates: Partial<DynamicStrategyConfig>) => {
        onChange({ ...value, ...updates });
    };

    const toggleStrategy = (strategy: BaseStrategyType) => {
        const newStrategies = value.baseStrategy.includes(strategy)
            ? value.baseStrategy.filter((s) => s !== strategy)
            : [...value.baseStrategy, strategy];
        updateConfig({ baseStrategy: newStrategies });
    };

    const updateWeight = (key: keyof typeof value.scoreWeights, val: number) => {
        updateConfig({
            scoreWeights: {
                ...value.scoreWeights,
                [key]: val,
            },
        });
    };

    return (
        <div className="space-y-6 rounded-lg border p-4">
            <div className="space-y-3">
                <Label className="text-base font-semibold">基础策略池</Label>
                <p className="text-sm text-muted-foreground">
                    选择可用的基础策略类型
                </p>
                <div className="grid grid-cols-2 gap-3">
                    {BASE_STRATEGIES.map((strategy) => (
                        <div key={strategy.value} className="flex items-center space-x-2">
                            <Checkbox
                                id={strategy.value}
                                checked={value.baseStrategy.includes(strategy.value)}
                                onCheckedChange={() => toggleStrategy(strategy.value)}
                            />
                            <Label
                                htmlFor={strategy.value}
                                className="cursor-pointer font-normal"
                            >
                                {strategy.label}
                            </Label>
                        </div>
                    ))}
                </div>
            </div>

            <div className="space-y-3">
                <Label className="text-base font-semibold">切换模式</Label>
                <Select
                    value={value.switchMode}
                    onValueChange={(val: SwitchMode) =>
                        updateConfig({ switchMode: val })
                    }
                >
                    <SelectTrigger>
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {SWITCH_MODES.map((mode) => (
                            <SelectItem key={mode.value} value={mode.value}>
                                {mode.label}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
            </div>

            {value.switchMode === "SCORE" && (
                <div className="space-y-4">
                    <Label className="text-base font-semibold">评分权重配置</Label>
                    <p className="text-sm text-muted-foreground">
                        调整各市场指标的权重（总和应为 1.0）
                    </p>

                    <div className="space-y-4">
                        <div className="space-y-2">
                            <div className="flex justify-between">
                                <Label>波动率权重</Label>
                                <span className="text-sm text-muted-foreground">
                                    {value.scoreWeights.volatility.toFixed(2)}
                                </span>
                            </div>
                            <input
                                type="range"
                                className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
                                value={value.scoreWeights.volatility * 100}
                                onChange={(e) =>
                                    updateWeight("volatility", Number(e.target.value) / 100)
                                }
                                max={100}
                                step={1}
                            />
                        </div>

                        <div className="space-y-2">
                            <div className="flex justify-between">
                                <Label>趋势强度权重</Label>
                                <span className="text-sm text-muted-foreground">
                                    {value.scoreWeights.trendStrength.toFixed(2)}
                                </span>
                            </div>
                            <input
                                type="range"
                                className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
                                value={value.scoreWeights.trendStrength * 100}
                                onChange={(e) =>
                                    updateWeight("trendStrength", Number(e.target.value) / 100)
                                }
                                max={100}
                                step={1}
                            />
                        </div>

                        <div className="space-y-2">
                            <div className="flex justify-between">
                                <Label>成交量比率权重</Label>
                                <span className="text-sm text-muted-foreground">
                                    {value.scoreWeights.volumeRatio.toFixed(2)}
                                </span>
                            </div>
                            <input
                                type="range"
                                className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
                                value={value.scoreWeights.volumeRatio * 100}
                                onChange={(e) =>
                                    updateWeight("volumeRatio", Number(e.target.value) / 100)
                                }
                                max={100}
                                step={1}
                            />
                        </div>

                        <div className="space-y-2">
                            <div className="flex justify-between">
                                <Label>市场情绪权重</Label>
                                <span className="text-sm text-muted-foreground">
                                    {value.scoreWeights.marketSentiment.toFixed(2)}
                                </span>
                            </div>
                            <input
                                type="range"
                                className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
                                value={value.scoreWeights.marketSentiment * 100}
                                onChange={(e) =>
                                    updateWeight("marketSentiment", Number(e.target.value) / 100)
                                }
                                max={100}
                                step={1}
                            />
                        </div>

                        <div className="rounded-md bg-muted p-3 text-sm">
                            <span className="font-medium">权重总和: </span>
                            <span
                                className={
                                    Math.abs(
                                        Object.values(value.scoreWeights).reduce(
                                            (sum, w) => sum + w,
                                            0
                                        ) - 1.0
                                    ) > 0.01
                                        ? "text-destructive"
                                        : "text-green-600"
                                }
                            >
                                {Object.values(value.scoreWeights)
                                    .reduce((sum, w) => sum + w, 0)
                                    .toFixed(2)}
                            </span>
                        </div>
                    </div>
                </div>
            )}

            <div className="space-y-3">
                <Label className="text-base font-semibold">风险偏好</Label>
                <Select
                    value={value.riskMode}
                    onValueChange={(val: RiskMode) => updateConfig({ riskMode: val })}
                >
                    <SelectTrigger>
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {RISK_MODES.map((mode) => (
                            <SelectItem key={mode.value} value={mode.value}>
                                {mode.label}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
            </div>
        </div>
    );
}
