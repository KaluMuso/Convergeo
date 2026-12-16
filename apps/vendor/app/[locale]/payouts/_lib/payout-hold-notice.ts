import { formatLusakaDateTimeFromIso } from "@vergeo/i18n";

import type { useTranslations } from "next-intl";

type VendorT = ReturnType<typeof useTranslations<"vendor">>;

export function payoutHoldNoticeBody(
  t: VendorT,
  payoutHoldUntil: string | null | undefined,
  locale: string,
): string {
  const time = payoutHoldUntil ? formatLusakaDateTimeFromIso(payoutHoldUntil, locale) : null;
  return t("payouts.hold.noticeBody", { time: time ?? "" });
}
