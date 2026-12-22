"use client";

import { MarketingRouteError } from "../../help/_components/marketing-route-chrome";

export default function PrivacyError(props: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return <MarketingRouteError {...props} testId="privacy-error" />;
}
