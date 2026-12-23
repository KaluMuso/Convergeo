import type { ReactNode } from "react";

import { ErrorState } from "./error-state";
import { Skeleton } from "./skeleton";

export type PageStateBoundaryState = "loading" | "error" | "empty" | "ready";

export type PageStateBoundaryProps = {
  state: PageStateBoundaryState;
  /** Landmark id for skip links (e.g. marketing-main). */
  mainId?: string;
  "data-testid"?: string;
  className?: string;
  /** Shown when state is `loading`. */
  loadingFallback?: ReactNode;
  /** Shown when state is `empty`. */
  empty?: ReactNode;
  /** Error copy + retry when state is `error`. */
  errorTitle?: string;
  errorBody?: string;
  retryLabel?: string;
  onRetry?: () => void;
  errorAction?: ReactNode;
  children?: ReactNode;
};

const defaultShellClass = "mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8 lg:py-10";

function DefaultPageLoading() {
  return (
    <div className="motion-fade mx-auto flex max-w-3xl flex-col gap-4">
      <Skeleton shape="block" className="h-10 w-2/3 max-w-md" />
      <Skeleton shape="block" className="h-4 w-full max-w-lg" />
      <Skeleton shape="block" className="h-4 w-5/6 max-w-md" />
      <div className="motion-stagger mt-4 flex flex-col gap-3">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} shape="block" className="h-16 w-full rounded-lg" />
        ))}
      </div>
    </div>
  );
}

/**
 * Shared page shell for loading, error, empty, and ready content.
 * Keeps a stable `<main>` landmark for marketing/legal/help routes.
 */
export function PageStateBoundary({
  state,
  mainId,
  "data-testid": dataTestId,
  className = "",
  loadingFallback,
  empty,
  errorTitle,
  errorBody,
  retryLabel,
  onRetry,
  errorAction,
  children,
}: PageStateBoundaryProps) {
  const shellClass = `${defaultShellClass} ${className}`.trim();

  if (state === "loading") {
    return (
      <main
        id={mainId}
        data-testid={dataTestId ?? "page-state-loading"}
        aria-busy="true"
        className={shellClass}
      >
        {loadingFallback ?? <DefaultPageLoading />}
      </main>
    );
  }

  if (state === "error") {
    return (
      <main id={mainId} data-testid={dataTestId ?? "page-state-error"} className={shellClass}>
        <ErrorState
          title={errorTitle ?? ""}
          body={errorBody}
          retryLabel={retryLabel}
          onRetry={onRetry}
          action={errorAction}
          data-testid={dataTestId ? `${dataTestId}-alert` : undefined}
        />
      </main>
    );
  }

  if (state === "empty") {
    return (
      <main id={mainId} data-testid={dataTestId ?? "page-state-empty"} className={shellClass}>
        {empty}
      </main>
    );
  }

  return (
    <main id={mainId} data-testid={dataTestId} className={shellClass}>
      {children}
    </main>
  );
}
