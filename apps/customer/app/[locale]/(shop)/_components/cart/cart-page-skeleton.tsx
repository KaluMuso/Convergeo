import { Skeleton } from "@vergeo/ui/src/skeleton";

import type { CartEmptyTrustLabels } from "./cart-empty-trust-list";

export type CartPageEmptyFirstPaintProps = {
  locale: string;
  emptyTitle: string;
  emptyBody: string;
  emptyTrust: CartEmptyTrustLabels;
  browseCta: string;
  emptyReturnsCta: string;
};

/**
 * Cart page skeleton — shared by route `loading.tsx` and client-side cart fetch.
 * When `emptyFirstPaint` is set, paints the empty-cart shell + trust copy for LCP
 * instead of placeholder blocks (still `aria-busy` until the interactive cart hydrates).
 */
export function CartPageSkeleton({
  loadingLabel,
  omitTitle = false,
  emptyFirstPaint,
}: {
  loadingLabel?: string;
  omitTitle?: boolean;
  emptyFirstPaint?: CartPageEmptyFirstPaintProps;
}) {
  if (emptyFirstPaint) {
    const { locale, emptyTitle, emptyBody, emptyTrust, browseCta, emptyReturnsCta } =
      emptyFirstPaint;
    const trustItems = [
      { id: "escrow", label: emptyTrust.escrow, testId: "cart-trust-escrow" },
      { id: "delivery", label: emptyTrust.delivery, testId: "cart-trust-delivery" },
      { id: "pickup", label: emptyTrust.pickup, testId: "cart-trust-pickup" },
    ] as const;

    return (
      <div data-testid="cart-loading" aria-busy="true">
        {loadingLabel ? (
          <p className="sr-only" aria-live="polite">
            {loadingLabel}
          </p>
        ) : null}
        <section
          className="rounded-lg border border-border bg-bg-2/70 px-3 py-4 sm:px-6"
          data-testid="cart-empty-panel"
        >
          <div
            className="flex flex-col items-center gap-3 px-4 py-8 text-center"
            data-testid="cart-empty-state"
          >
            <h2 className="m-0 font-display text-h3 text-display-ink">{emptyTitle}</h2>
            <p className="m-0 text-sm text-text-2">{emptyBody}</p>
            <a
              href={`/${locale}`}
              className="inline-flex min-h-11 items-center justify-center rounded-md bg-primary px-4 text-sm font-semibold text-on-primary"
            >
              {browseCta}
            </a>
          </div>
          <ul
            className="mt-3 flex flex-col gap-2 border-t border-border pt-3 text-sm text-text"
            data-testid="cart-empty-trust-list"
          >
            {trustItems.map((item) => (
              <li key={item.id} data-testid={item.testId}>
                {item.label}
              </li>
            ))}
          </ul>
          <a
            href={`/${locale}/account/orders?from=returns`}
            className="mt-3 inline-flex min-h-11 w-full items-center justify-center text-center text-sm font-medium text-primary underline-offset-2 hover:underline sm:w-auto"
            data-testid="cart-empty-returns-link"
          >
            {emptyReturnsCta}
          </a>
        </section>
      </div>
    );
  }

  return (
    <div data-testid="cart-loading" aria-busy="true">
      {loadingLabel ? (
        <p className="sr-only" aria-live="polite">
          {loadingLabel}
        </p>
      ) : null}
      <div className="flex flex-col gap-3 motion-stagger" aria-hidden="true">
        {omitTitle ? null : <Skeleton shape="line" width="12rem" height="1.75rem" />}
        {[0, 1].map((groupIndex) => (
          <section key={groupIndex} className="flex flex-col gap-3">
            <Skeleton shape="line" width="10rem" />
            <Skeleton height="4rem" />
            {[0, 1].map((lineIndex) => (
              <div key={lineIndex} className="flex gap-3">
                <Skeleton width="4rem" height="4rem" />
                <div className="flex flex-1 flex-col gap-2 py-1">
                  <Skeleton shape="line" width="75%" />
                  <Skeleton shape="line" width="40%" />
                </div>
              </div>
            ))}
          </section>
        ))}
        <aside className="flex flex-col gap-3 rounded-lg border border-border p-4 lg:hidden">
          <Skeleton shape="line" width="8rem" height="1.25rem" />
          <Skeleton height="2.5rem" />
          <Skeleton height="3rem" />
        </aside>
      </div>
    </div>
  );
}
