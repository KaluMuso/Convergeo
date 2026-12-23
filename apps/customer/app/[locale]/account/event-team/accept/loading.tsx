import { Skeleton } from "@vergeo/ui/src/skeleton";

export default function EventTeamAcceptLoading() {
  return (
    <div
      data-testid="event-team-accept-route-loading"
      className="mx-auto flex w-full max-w-xl flex-col gap-4 px-4 py-8"
      aria-busy="true"
      aria-hidden="true"
    >
      <Skeleton shape="block" className="h-7 w-56" />
      <Skeleton shape="block" className="h-4 w-full max-w-md" />
      <Skeleton shape="block" className="h-11 w-full max-w-md" />
      <Skeleton shape="block" className="h-11 w-36" />
    </div>
  );
}
