"use client";

import { MarketingRouteError } from "../_components/marketing-route-chrome";

export default function HelpArticleError(props: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return <MarketingRouteError {...props} testId="help-article-error" />;
}
