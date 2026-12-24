import { Skeleton } from "@vergeo/ui/src/skeleton";

export default function WelcomeLoading() {
  return (
    <div
      className="motion-fade flex w-full min-w-0 flex-col gap-6"
      aria-hidden="true"
      data-testid="welcome-loading"
    >
      <div className="flex flex-col gap-3">
        <Skeleton shape="line" width="60%" height="1.25rem" className="mx-auto" />
        <Skeleton shape="line" width="80%" height="0.85rem" className="mx-auto" />
      </div>
      <Skeleton height="2.75rem" className="rounded-md" />
      <div className="flex flex-wrap gap-2">
        {Array.from({ length: 5 }, (_, i) => (
          <Skeleton key={i} height="2.5rem" width="6.5rem" className="rounded-pill" />
        ))}
      </div>
      <Skeleton height="2.75rem" className="rounded-md" />
    </div>
  );
}
