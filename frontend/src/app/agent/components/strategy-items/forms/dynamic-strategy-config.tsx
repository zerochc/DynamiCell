import { Checkbox } from "@/components/ui/checkbox";
import {
  Field,
  FieldError,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
// Slider component - using native input range for now
import type {
  BaseStrategyType,
  DynamicStrategyConfig,
  RiskMode,
  ScoreWeights,
  SwitchMode,
} from "@/types/strategy";
interface DynamicStrategyConfigFormProps {
  value: DynamicStrategyConfig;
  onChange: (config: DynamicStrategyConfig) => void;
}

export function DynamicStrategyConfigForm({
  value,
  onChange,
}: DynamicStrategyConfigFormProps) {
  const config = value;
    const baseStrategies: BaseStrategyType[] = [
      "TREND",
      "GRID",
      "BREAKOUT",
      "ARBITRAGE",
    ];

  const updateWeight = (key: keyof ScoreWeights, newValue: number) => {
    const current = config.scoreWeights;
    const newWeights = { ...current, [key]: newValue };

    // Normalize weights to sum to 1
    const sum = Object.values(newWeights).reduce((a, b) => a + b, 0);
    if (sum > 0) {
      Object.keys(newWeights).forEach((k) => {
        newWeights[k as keyof ScoreWeights] =
          newWeights[k as keyof ScoreWeights] / sum;
      });
    }

    onChange({ ...config, scoreWeights: newWeights });
  };

    return (
      <FieldGroup className="gap-4 border rounded-lg p-4">
        <FieldLabel className="text-lg font-semibold">
          动态策略配置
        </FieldLabel>

        <Field>
          <FieldLabel>基础策略池</FieldLabel>
          <div className="grid grid-cols-2 gap-3">
            {baseStrategies.map((strategy) => {
              const isSelected = config.baseStrategy?.includes(strategy);
              return (
                <div key={strategy} className="flex items-center space-x-2">
                  <Checkbox
                    id={strategy}
                    checked={isSelected}
                    onCheckedChange={(checked) => {
                      const current = config.baseStrategy || [];
                      if (checked) {
                        onChange({
                          ...config,
                          baseStrategy: [...current, strategy],
                        });
                      } else {
                        onChange({
                          ...config,
                          baseStrategy: current.filter((s) => s !== strategy),
                        });
                      }
                    }}
                  />
                  <Label
                    htmlFor={strategy}
                    className="text-sm font-normal cursor-pointer"
                  >
                    {strategy === "TREND" && "趋势动量"}
                    {strategy === "GRID" && "均值回归(网格)"}
                    {strategy === "BREAKOUT" && "突破追击"}
                    {strategy === "ARBITRAGE" && "恐慌/贪婪套利"}
                  </Label>
                </div>
              );
            })}
          </div>
        </Field>

        <Field>
          <FieldLabel>切换模式</FieldLabel>
          <Select
            value={config.switchMode}
            onValueChange={(value: SwitchMode) =>
              onChange({ ...config, switchMode: value })
            }
          >
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="SCORE">自动评分切换</SelectItem>
              <SelectItem value="MANUAL">手动指定</SelectItem>
            </SelectContent>
          </Select>
        </Field>

        <Field>
          <FieldLabel>风险偏好</FieldLabel>
          <Select
            value={config.riskMode}
            onValueChange={(value: RiskMode) =>
              onChange({ ...config, riskMode: value })
            }
          >
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="AGGRESSIVE">激进</SelectItem>
              <SelectItem value="NEUTRAL">中性</SelectItem>
              <SelectItem value="DEFENSIVE">防御</SelectItem>
            </SelectContent>
          </Select>
        </Field>

        <Field>
          {(() => {
            const weights = config.scoreWeights;
            const total = Object.values(weights).reduce((a, b) => a + b, 0);

            return (
              <>
                <FieldLabel>指标权重 (总和: {total.toFixed(2)})</FieldLabel>
                <div className="space-y-4">
                  <div>
                    <div className="flex justify-between mb-2">
                      <Label className="text-sm">波动率</Label>
                      <span className="text-sm text-gray-500">
                        {weights.volatility.toFixed(2)}
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={1}
                      step={0.01}
                      value={weights.volatility}
                      onChange={(e) =>
                        updateWeight("volatility", parseFloat(e.target.value))
                      }
                      className="w-full"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between mb-2">
                      <Label className="text-sm">趋势强度</Label>
                      <span className="text-sm text-gray-500">
                        {weights.trendStrength.toFixed(2)}
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={1}
                      step={0.01}
                      value={weights.trendStrength}
                      onChange={(e) =>
                        updateWeight("trendStrength", parseFloat(e.target.value))
                      }
                      className="w-full"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between mb-2">
                      <Label className="text-sm">成交量比率</Label>
                      <span className="text-sm text-gray-500">
                        {weights.volumeRatio.toFixed(2)}
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={1}
                      step={0.01}
                      value={weights.volumeRatio}
                      onChange={(e) =>
                        updateWeight("volumeRatio", parseFloat(e.target.value))
                      }
                      className="w-full"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between mb-2">
                      <Label className="text-sm">市场情绪</Label>
                      <span className="text-sm text-gray-500">
                        {weights.marketSentiment.toFixed(2)}
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={1}
                      step={0.01}
                      value={weights.marketSentiment}
                      onChange={(e) =>
                        updateWeight("marketSentiment", parseFloat(e.target.value))
                      }
                      className="w-full"
                    />
                  </div>
                </div>
              </>
            );
          })()}
        </Field>
      </FieldGroup>
    );
}
