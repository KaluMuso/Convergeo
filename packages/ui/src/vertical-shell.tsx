import type { ReactNode } from "react";

export type VerticalShellProps = {
  children: ReactNode;
  /** Sticky bottom region (typically `VerticalStickyActionBar`). */
  actionBar?: ReactNode;
  className?: string;
  /** Extra bottom padding when an action bar is present (matches bar height). */
  contentClassName?: string;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

const ACTION_BAR_PADDING = "pb-[calc(5.5rem+env(safe-area-inset-bottom,0px))]";

/**
 * Shared mobile-first detail layout for commerce verticals: scrollable body +
 * optional fixed bottom action bar with safe-area padding.
 */
export function VerticalShell({
  children,
  actionBar,
  className,
  contentClassName,
}: VerticalShellProps) {
  return (
    <div
      className={cx("relative flex min-h-dvh flex-col bg-bg text-text", className)}
      data-testid="vertical-shell"
    >
      <div
        className={cx(
          "mx-auto flex w-full max-w-lg flex-1 flex-col gap-4 px-4 py-4",
          actionBar ? ACTION_BAR_PADDING : false,
          contentClassName,
        )}
      >
        {children}
      </div>
      {actionBar}
    </div>
  );
}
