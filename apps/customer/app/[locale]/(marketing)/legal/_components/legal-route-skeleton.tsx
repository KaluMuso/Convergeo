import { Skeleton } from "@vergeo/ui/src/skeleton";

/** Legal long-form layout placeholder — no user-facing strings. */
export function LegalRouteSkeleton({ testId }: { testId: string }) {
  return (
    <div
      className="mx-auto w-full max-w-6xl px-4 py-6 motion-fade sm:px-6 lg:px-8 lg:py-10"
      aria-hidden="true"
      data-testid={testId}
    >
      <div className="mx-auto mb-6 max-w-3xl space-y-4 border-b border-border pb-6">
        <Skeleton shape="line" width="70%" height="2rem" />
        <Skeleton shape="line" width="40%" height="0.9rem" />
        <Skeleton height="4.5rem" className="rounded-lg" />
      </div>
      <div className="mx-auto mb-6 max-w-3xl rounded-lg border border-border bg-surface p-4 lg:p-5">
        <Skeleton shape="line" width="35%" height="1rem" className="mb-3" />
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} shape="line" width={`${55 + (i % 3) * 10}%`} height="0.85rem" />
          ))}
        </div>
      </div>
      <div className="mx-auto max-w-3xl space-y-6">
        {Array.from({ length: 3 }, (_, i) => (
          <div key={i} className="space-y-3">
            <Skeleton shape="line" width="50%" height="1.25rem" />
            <Skeleton shape="line" width="100%" height="0.85rem" />
            <Skeleton shape="line" width="95%" height="0.85rem" />
            <Skeleton shape="line" width="88%" height="0.85rem" />
          </div>
        ))}
      </div>
    </div>
  );
}
