import { Skeleton } from "@vergeo/ui/src/skeleton";

/**
 * Order detail loading shell — matches the page header layout without fetching order data.
 */
export function OrderDetailPageSkeleton({ loadingLabel }: { loadingLabel: string }) {
  return (
    <div data-testid="order-detail-loading" aria-busy="true">
      <p className="sr-only" aria-live="polite">
        {loadingLabel}
      </p>
      <ActiveOrderDetailSkeleton />
    </div>
  );
}

function ActiveOrderDetailSkeleton() {
  return (
    <section className="flex flex-col gap-4 sm:gap-6 lg:grid lg:grid-cols-[2fr_1fr] lg:items-start lg:gap-6">
      <header className="space-y-2 lg:col-span-2 min-w-0">
        <Skeleton shape="line" width="7rem" height="1.25rem" />
        <Skeleton shape="line" width="11rem" height="1.75rem" />
        <Skeleton shape="line" width="9rem" />
        <Skeleton shape="line" width="14rem" />
      </header>
      <div className="flex flex-col gap-4 motion-stagger lg:col-start-1" aria-hidden="true">
        <Skeleton height="12rem" />
        <Skeleton height="8rem" />
      </div>
      <aside className="flex flex-col gap-4 motion-stagger lg:col-start-2" aria-hidden="true">
        <Skeleton height="10rem" />
        <Skeleton height="6rem" />
      </aside>
    </section>
  );
}
