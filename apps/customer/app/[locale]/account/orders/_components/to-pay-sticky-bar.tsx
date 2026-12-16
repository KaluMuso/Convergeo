"use client";

import { formatK } from "@vergeo/i18n";
import { Button } from "@vergeo/ui/src/button";
import { glassClass } from "@vergeo/ui/src/glass";

type ToPayStickyBarProps = {
  locale: string;
  amountNgwee: number;
  orderCount: number;
  label: string;
  summaryTemplate: string;
  payingLabel: string;
  disabled: boolean;
  loading: boolean;
  onPayAll: () => void;
};

export function ToPayStickyBar({
  locale,
  amountNgwee,
  orderCount,
  label,
  summaryTemplate,
  payingLabel,
  disabled,
  loading,
  onPayAll,
}: ToPayStickyBarProps) {
  const amount = formatK(amountNgwee, { locale: `${locale}-ZM` });
  const summary = summaryTemplate
    .replace("{amount}", amount)
    .replace("{count}", String(orderCount));

  return (
    <div
      className={`${glassClass("bar-bottom")} fixed inset-x-0 bottom-0 z-30 border-t border-border px-4 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]`}
      data-testid="to-pay-sticky-bar"
    >
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-3">
        <p className="min-w-0 text-sm text-text-2">{summary}</p>
        <Button
          type="button"
          size="lg"
          className="shrink-0"
          disabled={disabled}
          loading={loading}
          loadingLabel={payingLabel}
          onClick={onPayAll}
          data-testid="to-pay-sticky-pay-all"
        >
          {label}
        </Button>
      </div>
    </div>
  );
}
