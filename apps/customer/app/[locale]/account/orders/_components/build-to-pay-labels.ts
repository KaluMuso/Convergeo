import { createTranslator } from "next-intl";

import type { ToPayLabels } from "./to-pay-labels";
import type { AbstractIntlMessages } from "next-intl";

export function buildToPayLabels(
  locale: string,
  accountMessages: AbstractIntlMessages,
): ToPayLabels {
  const t = createTranslator({
    locale,
    messages: { account: accountMessages },
    namespace: "account.orders.toPay",
  }) as {
    (key: string): string;
    raw(key: string): unknown;
  };

  return {
    emptyTitle: t("empty.title"),
    emptyBody: t("empty.body"),
    countdownHeadline: t("countdown.headline"),
    within: {
      withinMinutes: t("countdown.withinMinutes"),
      withinHoursOnly: t("countdown.withinHoursOnly"),
      withinHoursMinutes: t("countdown.withinHoursMinutes"),
      withinDaysHoursMinutes: t("countdown.withinDaysHoursMinutes"),
      expired: t("countdown.expired"),
    },
    payWithinAriaLabel: (time) => t("countdown.ariaLabel").replace("{time}", time),
    expired: t("expired"),
    priceTotal: t("priceTotal"),
    vendorLine: t("vendorLine"),
    itemCount: t("itemCount"),
    viewOrder: t("viewOrder"),
    phoneLabel: t("phone.label"),
    phoneHelp: t("phone.help"),
    phonePlaceholder: t("phone.placeholder"),
    networkLegend: t("networkLegend"),
    railMtn: t("rail.mtn"),
    railAirtel: t("rail.airtel"),
    payAll: t("payAll"),
    payOne: t("payOne"),
    paying: t("paying"),
    stickySummary: t("stickySummary"),
    inProgress: t("inProgress"),
    cancelPrompt: t("cancel.prompt"),
    cancelConfirmTitle: t("cancel.confirmTitle"),
    cancelConfirmBody: t("cancel.confirmBody"),
    cancelConfirmAction: t("cancel.confirmAction"),
    cancelConfirmDismiss: t("cancel.confirmDismiss"),
    cancelling: t("cancel.cancelling"),
    cancelError: t("cancel.error"),
    cancelCollected: t("cancel.collected"),
    errors: {
      invalidPhone: t("errors.invalidPhone"),
      railMismatch: t("errors.railMismatch"),
      railZamtel: t("errors.railZamtel"),
      inFlight: t("errors.inFlight"),
      generic: t("errors.generic"),
    },
  };
}
