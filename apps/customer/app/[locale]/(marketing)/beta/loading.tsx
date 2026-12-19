import { getTranslations } from "next-intl/server";

import { MarketingRouteLoading } from "../help/_components/marketing-route-chrome";

export default async function Loading() {
  const t = await getTranslations("marketing.beta");
  return <MarketingRouteLoading testId="beta-loading" label={t("loading")} variant="form" />;
}
