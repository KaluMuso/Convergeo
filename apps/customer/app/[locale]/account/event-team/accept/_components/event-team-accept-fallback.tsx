import { Skeleton } from "@vergeo/ui/src/skeleton";

/** Suspense placeholder while search params hydrate the accept form. */
export function EventTeamAcceptFallback() {
  return (
    <div
      data-testid="event-team-accept-loading"
      className="flex max-w-md flex-col gap-3"
      aria-busy="true"
      aria-hidden="true"
    >
      <Skeleton shape="block" className="h-4 w-32" />
      <Skeleton shape="block" className="h-11 w-full" />
      <Skeleton shape="block" className="h-11 w-40" />
    </div>
  );
}
