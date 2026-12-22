"use client";

import { MarketingRouteError } from "../help/_components/marketing-route-chrome";

export default function BookAVisitError(props: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return <MarketingRouteError {...props} testId="book-a-visit-error" />;
}
