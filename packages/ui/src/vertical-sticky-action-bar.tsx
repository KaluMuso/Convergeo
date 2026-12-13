import type { ReactNode } from "react";

import { glassClass } from "./glass";
import { PriceBlock } from "./price-block";

export type VerticalStickyActionBarProps = {
  priceNgwee?: number;
  priceOldNgwee?: number;
  priceAriaLabel: string;
  actionLabel: string;
  actionDisabled?: boolean;
  actionHint?: string;
  onAction?: () => void;
  secondarySlot?: ReactNode;
  className?: string;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/** Sticky bottom bar: glass chrome, opaque price well, primary CTA. */
export function VerticalStickyActionBar({
  priceNgwee,
  priceOldNgwee,
  priceAriaLabel,
  actionLabel,
  actionDisabled = false,
  actionHint,
  onAction,
  secondarySlot,
  className,
}: VerticalStickyActionBarProps) {
  const showPrice = priceNgwee !== undefined;

  return (
    <div
      className={cx(
        "pointer-events-auto fixed inset-x-0 bottom-0 z-40",
        "pb-[env(safe-area-inset-bottom,0px)]",
        className,
      )}
      data-testid="vertical-sticky-action-bar-slot"
    >
      <div
        className={cx(
          "mx-auto flex w-full max-w-lg items-stretch gap-3 px-4 py-3",
          glassClass("bar-bottom"),
        )}
        data-testid="vertical-sticky-action-bar"
      >
        {showPrice ? (
          <p
            className="m-0 flex min-w-0 flex-1 flex-col justify-center rounded-lg bg-surface px-3 py-2 shadow-1"
            aria-label={priceAriaLabel}
            data-testid="vertical-action-price"
          >
            <PriceBlock ngwee={priceNgwee} oldNgwee={priceOldNgwee} />
          </p>
        ) : (
          <div className="flex min-w-0 flex-1 items-center" aria-hidden>
            &nbsp;
          </div>
        )}

        <div className="flex min-w-0 flex-[1.2] flex-col justify-center gap-1">
          {secondarySlot ? <div className="flex justify-end gap-2">{secondarySlot}</div> : null}
          <button
            type="button"
            className={cx(
              "inline-flex h-11 min-h-11 w-full items-center justify-center rounded px-4 text-body font-medium",
              "bg-primary text-[var(--primary-btn-fg)] hover:bg-[var(--primary-btn-hover)]",
              "focus-visible:outline-none focus-visible:shadow-focusRing",
              "disabled:cursor-not-allowed disabled:bg-text-3 disabled:text-surface disabled:opacity-60",
            )}
            disabled={actionDisabled}
            aria-disabled={actionDisabled}
            onClick={onAction}
            data-testid="vertical-primary-action"
          >
            {actionLabel}
          </button>
          {actionHint ? (
            <p className="m-0 text-center text-xs text-text-3" data-testid="vertical-action-hint">
              {actionHint}
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}
