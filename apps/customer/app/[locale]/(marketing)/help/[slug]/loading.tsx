import { getTranslations } from "next-intl/server";

import { MarketingRouteLoading } from "../_components/marketing-route-chrome";

export default async function Loading() {
  const t = await getTranslations("marketing.help");
  return (
    <MarketingRouteLoading
      testId="help-article-loading"
      label={t("article.loading")}
      variant="article"
    />
  );
}
