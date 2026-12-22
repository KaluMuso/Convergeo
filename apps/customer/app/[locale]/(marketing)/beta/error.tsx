"use client";

import { MarketingRouteError } from "../help/_components/marketing-route-chrome";

export default function BetaError(props: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return <MarketingRouteError {...props} testId="beta-error" />;
}
