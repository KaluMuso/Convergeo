import { getTranslations } from "next-intl/server";

import { MarketingRouteLoading } from "../../help/_components/marketing-route-chrome";

export default async function Loading() {
  const t = await getTranslations("legal");
  return <MarketingRouteLoading testId="privacy-loading" label={t("loading")} variant="article" />;
}
