"use client";

import { MarketingRouteError } from "./_components/marketing-route-error";

type MarketingErrorProps = {
  error: Error & { digest?: string };
  reset: () => void;
};

export default function MarketingError({ error, reset }: MarketingErrorProps) {
  return <MarketingRouteError error={error} reset={reset} />;
}
