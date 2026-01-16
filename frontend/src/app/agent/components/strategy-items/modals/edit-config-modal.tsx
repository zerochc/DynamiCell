import { Settings } from "lucide-react";
import type { FC } from "react";
import { useState } from "react";
import { useUpdateStrategyConfig } from "@/api/strategy";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import {
  Field,
  FieldError,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import CloseButton from "@/components/valuecell/button/close-button";
import { toast } from "sonner";

interface EditConfigModalProps {
  strategyId: string;
  currentDecideInterval: number;
  strategyName?: string;
  children?: React.ReactNode;
}

const EditConfigModal: FC<EditConfigModalProps> = ({
  strategyId,
  currentDecideInterval,
  strategyName,
  children,
}) => {
  const [open, setOpen] = useState(false);
  const [decideInterval, setDecideInterval] = useState(
    currentDecideInterval || 60,
  );
  const [error, setError] = useState<string>("");

  const { mutateAsync: updateConfig, isPending } = useUpdateStrategyConfig();

  const handleSubmit = async () => {
    // Validate
    if (decideInterval < 10 || decideInterval > 3600) {
      setError("Decision interval must be between 10 and 3600 seconds");
      return;
    }

    if (decideInterval === currentDecideInterval) {
      toast.info("Decision interval is the same as current value");
      return;
    }

    try {
      const result = await updateConfig({
        strategyId,
        decideInterval,
      });

      toast.success(
        result.data.msg ||
          "Configuration updated. Please restart the strategy to apply changes.",
      );

      setOpen(false);
      setError("");
    } catch (err: any) {
      const errorMsg =
        err?.response?.data?.detail || "Failed to update configuration";
      setError(errorMsg);
      toast.error(errorMsg);
    }
  };

  const handleReset = () => {
    setDecideInterval(currentDecideInterval);
    setError("");
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {children || (
          <Button variant="ghost" size="sm">
            <Settings className="size-4" />
          </Button>
        )}
      </DialogTrigger>

      <DialogContent
        className="max-w-md"
        showCloseButton={false}
        aria-describedby={undefined}
      >
        <DialogTitle className="flex items-center justify-between px-1">
          <h2 className="font-semibold text-lg">Edit Strategy Configuration</h2>
          <CloseButton
            onClick={() => {
              setOpen(false);
              handleReset();
            }}
          />
        </DialogTitle>

        <div className="space-y-4 px-1 py-2">
          {strategyName && (
            <div className="rounded-lg bg-gray-50 p-3">
              <p className="text-gray-500 text-sm">Strategy</p>
              <p className="mt-1 font-medium text-gray-900">{strategyName}</p>
            </div>
          )}

          <FieldGroup>
            <Field>
              <FieldLabel>Decision Interval (seconds)</FieldLabel>
              <Input
                type="number"
                min={10}
                max={3600}
                step={10}
                value={decideInterval}
                onChange={(e) => {
                  setDecideInterval(Number(e.target.value));
                  setError("");
                }}
                placeholder="60"
              />
              <div className="mt-1 text-gray-500 text-xs">
                Current: {currentDecideInterval}s | Range: 10-3600s
              </div>
              {error && <FieldError>{error}</FieldError>}
            </Field>
          </FieldGroup>

          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
            <p className="font-medium text-amber-900 text-sm">
              ⚠️ Restart Required
            </p>
            <p className="mt-1 text-amber-800 text-xs">
              You need to stop and restart the strategy for changes to take
              effect.
            </p>
          </div>
        </div>

        <div className="mt-4 flex gap-3 px-1">
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setOpen(false);
              handleReset();
            }}
            className="flex-1 border-gray-100 py-4 font-semibold text-base"
          >
            Cancel
          </Button>
          <Button
            type="button"
            disabled={isPending || decideInterval === currentDecideInterval}
            onClick={handleSubmit}
            className="flex-1 py-4 font-semibold text-base text-white hover:bg-gray-800"
          >
            {isPending && <Spinner />}
            Save
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
};

export default EditConfigModal;
