import { getTranslations } from "next-intl/server";

import { MarketingRouteLoading } from "../help/_components/marketing-route-chrome";

export default async function Loading() {
  const t = await getTranslations("marketing.bookAVisit");
  return (
    <MarketingRouteLoading testId="book-a-visit-loading" label={t("loading")} variant="form" />
  );
}
