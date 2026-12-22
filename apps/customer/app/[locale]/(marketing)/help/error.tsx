"use client";

import { MarketingRouteError } from "./_components/marketing-route-chrome";

export default function HelpError(props: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return <MarketingRouteError {...props} testId="help-error" />;
}
