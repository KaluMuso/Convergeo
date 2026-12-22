import { RouteLoadingLabel } from "../_components/route-loading-label";

import { FeedSkeletonShell } from "./_components/feed-states";

export default function Loading() {
  return <FeedSkeletonShell label={<RouteLoadingLabel />} />;
}
