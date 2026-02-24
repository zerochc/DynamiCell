import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useGetStrategyHoldings } from "@/api/strategy";
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DialogTrigger,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select";
import { Label } from "@/components/ui/label";
import { Loader2 } from "lucide-react";

interface ClosePositionModalProps {
    strategyId: number;
    onConfirm: (symbol: string, ratio: number) => void;
    children: React.ReactNode;
}

export function ClosePositionModal({
    strategyId,
    onConfirm,
    children,
}: ClosePositionModalProps) {
    const { t } = useTranslation();
    const [open, setOpen] = useState(false);
    const [selectedSymbol, setSelectedSymbol] = useState<string>("");
    const [closeRatio, setCloseRatio] = useState<number>(1.0);

    // 当 Modal 打开时获取持仓列表
    const { data: positions = [], isLoading, refetch } = useGetStrategyHoldings(
        open ? strategyId : undefined
    );

    // 从持仓列表中提取 symbols
    const symbols = positions.map((p) => p.symbol);

    // 当 Modal 打开时刷新持仓数据
    useEffect(() => {
        if (open) {
            refetch();
        }
    }, [open, refetch]);

    // 重置选中的 symbol（当 symbols 变化时）
    useEffect(() => {
        if (symbols.length > 0 && !symbols.includes(selectedSymbol)) {
            setSelectedSymbol("");
        }
    }, [symbols, selectedSymbol]);

    const handleConfirm = () => {
        if (selectedSymbol) {
            onConfirm(selectedSymbol, closeRatio);
            setOpen(false);
            // 重置状态
            setSelectedSymbol("");
            setCloseRatio(1.0);
        }
    };

    return (
        <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild>{children}</DialogTrigger>
            <DialogContent className="sm:max-w-[425px]">
                <DialogHeader>
                    <DialogTitle>平仓</DialogTitle>
                    <DialogDescription>
                        选择要平仓的币种和平仓比例
                    </DialogDescription>
                </DialogHeader>
                {isLoading ? (
                    <div className="flex items-center justify-center py-8">
                        <Loader2 className="size-6 animate-spin text-muted-foreground" />
                        <span className="ml-2 text-muted-foreground">加载持仓中...</span>
                    </div>
                ) : symbols.length === 0 ? (
                    <div className="py-8 text-center text-muted-foreground">
                        当前策略没有持仓
                    </div>
                ) : (
                    <div className="grid gap-4 py-4">
                        <div className="grid gap-2">
                            <Label htmlFor="symbol">币种</Label>
                            <Select value={selectedSymbol} onValueChange={setSelectedSymbol}>
                                <SelectTrigger id="symbol">
                                    <SelectValue placeholder="选择币种" />
                                </SelectTrigger>
                                <SelectContent>
                                    {symbols.map((symbol) => (
                                        <SelectItem key={symbol} value={symbol}>
                                            {symbol}
                                        </SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </div>
                        <div className="grid gap-2">
                            <Label htmlFor="ratio">平仓比例</Label>
                            <Select
                                value={closeRatio.toFixed(2)}
                                onValueChange={(v) => setCloseRatio(Number.parseFloat(v))}
                            >
                                <SelectTrigger id="ratio">
                                    <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="0.25">25%</SelectItem>
                                    <SelectItem value="0.50">50%</SelectItem>
                                    <SelectItem value="0.75">75%</SelectItem>
                                    <SelectItem value="1.00">100% (全部平仓)</SelectItem>
                                </SelectContent>
                            </Select>
                        </div>
                    </div>
                )}
                <DialogFooter>
                    <Button variant="outline" onClick={() => setOpen(false)}>
                        取消
                    </Button>
                    <Button
                        onClick={handleConfirm}
                        disabled={!selectedSymbol || symbols.length === 0}
                        variant="destructive"
                    >
                        确认平仓
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
