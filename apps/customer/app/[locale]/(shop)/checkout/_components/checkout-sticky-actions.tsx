import type { ReactNode } from "react";

type CheckoutStickyActionsProps = {
  children: ReactNode;
  /** Extra bottom padding so long forms clear the tab bar / home indicator. */
  className?: string;
};

/**
 * Keeps primary checkout CTAs visible on long steps at 360px without horizontal
 * scroll. Pairs with step bodies that use `pb-28` when sticky actions are present.
 */
export function CheckoutStickyActions({ children, className }: CheckoutStickyActionsProps) {
  return (
    <div
      className={
        "sticky bottom-0 z-20 -mx-4 mt-4 border-t border-border bg-surface/95 px-4 py-3 backdrop-blur-sm supports-[backdrop-filter]:bg-surface/85 pb-[max(0.75rem,env(safe-area-inset-bottom))]" +
        (className ? ` ${className}` : "")
      }
      data-testid="checkout-sticky-actions"
    >
      <div className="mx-auto flex w-full max-w-lg flex-col gap-2">{children}</div>
    </div>
  );
}
