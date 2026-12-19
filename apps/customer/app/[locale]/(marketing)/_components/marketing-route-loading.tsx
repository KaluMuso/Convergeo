import { Skeleton } from "@vergeo/ui/src/skeleton";

/**
 * Shared marketing/legal/help loading shell — keeps AppHeader chrome from the
 * parent layout while main content streams in.
 */
export function MarketingRouteLoading() {
  return (
    <main
      id="marketing-main"
      data-testid="marketing-loading"
      aria-busy="true"
      className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8 lg:py-10"
    >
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
    </main>
  );
}
