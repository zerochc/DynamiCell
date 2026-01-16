import { useState, type FC } from "react";
import { TrendingDown } from "lucide-react";
import {
    AlertDialog,
    AlertDialogAction,
    AlertDialogCancel,
    AlertDialogContent,
    AlertDialogDescription,
    AlertDialogFooter,
    AlertDialogHeader,
    AlertDialogTitle,
    AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select";
import { useGetStrategyHoldings } from "@/api/strategy";

interface ClosePositionModalProps {
    strategyId: string;
    strategyName: string;
    onConfirm: (symbol: string, ratio: number) => void;
}

export const ClosePositionModal: FC<ClosePositionModalProps> = ({
    strategyId,
    strategyName,
    onConfirm,
}) => {
    const [open, setOpen] = useState(false);
    const [selectedSymbol, setSelectedSymbol] = useState<string>("");
    const [closeRatio, setCloseRatio] = useState<string>("100");

    const { data: positions = [] } = useGetStrategyHoldings(strategyId);

    const handleConfirm = () => {
        if (!selectedSymbol) {
            return;
        }

        const ratio = parseFloat(closeRatio) / 100;
        if (ratio > 0 && ratio <= 1) {
            onConfirm(selectedSymbol, ratio);
            setOpen(false);
            // Reset form
            setSelectedSymbol("");
            setCloseRatio("100");
        }
    };

    return (
        <AlertDialog open={open} onOpenChange={setOpen}>
            <AlertDialogTrigger asChild>
                <Button
                    variant="ghost"
                    size="sm"
                    className="flex items-center gap-2 rounded-md px-2.5 py-1"
                >
                    <TrendingDown className="size-4" />
                    <p className="font-medium text-gray-700 text-sm">Close</p>
                </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
                <AlertDialogHeader>
                    <AlertDialogTitle>Close Position?</AlertDialogTitle>
                    <AlertDialogDescription>
                        <div className="space-y-4 py-4">
                            <p>
                                Select which position to close and the close ratio for strategy
                                "{strategyName}".
                            </p>

                            {positions.length === 0 ? (
                                <>
                                    <p className="text-sm text-yellow-600">
                                        ⚠️ No positions found in strategy cache. You can manually enter the symbol below.
                                    </p>
                                    <div className="space-y-2">
                                        <Label htmlFor="manual-symbol">Symbol (Manual Input)</Label>
                                        <Input
                                            id="manual-symbol"
                                            value={selectedSymbol}
                                            onChange={(e) => setSelectedSymbol(e.target.value.toUpperCase())}
                                            placeholder="e.g., BTC/USDT"
                                        />
                                        <p className="text-xs text-gray-500">
                                            Enter the symbol in BTC/USDT format. The system will fetch the latest position from the exchange.
                                        </p>
                                    </div>
                                </>
                            ) : (
                                <>
                                    <div className="space-y-2">
                                        <Label htmlFor="symbol">Symbol</Label>
                                        <Select
                                            value={selectedSymbol}
                                            onValueChange={setSelectedSymbol}
                                        >
                                            <SelectTrigger id="symbol">
                                                <SelectValue placeholder="Select a symbol" />
                                            </SelectTrigger>
                                            <SelectContent>
                                                {positions.map((position) => (
                                                    <SelectItem
                                                        key={position.symbol}
                                                        value={position.symbol}
                                                    >
                                                        {position.symbol} ({position.type}) -{" "}
                                                        {position.quantity} units
                                                    </SelectItem>
                                                ))}
                                            </SelectContent>
                                        </Select>
                                    </div>
                                </>
                            )}

                            <div className="space-y-2">
                                <Label htmlFor="ratio">Close Ratio (%)</Label>
                                <Input
                                    id="ratio"
                                    type="number"
                                    min="1"
                                    max="100"
                                    value={closeRatio}
                                    onChange={(e) => setCloseRatio(e.target.value)}
                                    placeholder="1-100"
                                />
                            </div>

                            <p className="text-sm text-gray-500">
                                ⚠️ This will execute a market order. The strategy will
                                continue running after closure.
                            </p>
                        </div>
                    </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                    <AlertDialogCancel>Cancel</AlertDialogCancel>
                    <AlertDialogAction
                        onClick={handleConfirm}
                        disabled={!selectedSymbol}
                    >
                        Confirm Close
                    </AlertDialogAction>
                </AlertDialogFooter>
            </AlertDialogContent>
        </AlertDialog>
    );
};
