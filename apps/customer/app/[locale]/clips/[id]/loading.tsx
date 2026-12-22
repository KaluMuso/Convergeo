import { Skeleton } from "@vergeo/ui/src/skeleton";

import { RouteLoadingLabel } from "../../_components/route-loading-label";

export default function Loading() {
  return (
    <main
      className="mx-auto flex w-full max-w-lg flex-col gap-4 overflow-x-hidden p-4"
      role="status"
      aria-live="polite"
      data-testid="clip-detail-loading"
    >
      <RouteLoadingLabel />
      <div aria-hidden="true" className="flex flex-col gap-4">
        <Skeleton shape="line" width="60%" height="1.5rem" />
        <Skeleton shape="block" className="aspect-video w-full rounded-2" />
        <Skeleton shape="line" width="90%" />
        <Skeleton shape="line" width="70%" />
      </div>
    </main>
  );
}
