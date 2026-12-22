"use client";

import { useTranslations } from "next-intl";

/**
 * Screen-reader text for route `loading.tsx` files. Loading files get no params and
 * the request config only ships `common`, so the label has to come from the
 * layout's client provider, which has `common` in the right locale.
 */
export function RouteLoadingLabel() {
  const t = useTranslations("common.common");
  return <span className="sr-only">{t("loading")}</span>;
}
