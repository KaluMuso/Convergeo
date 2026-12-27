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

  // Texts with a {placeholder} are filled in later, so they are read without formatting.
  const template = (key: string) => String(t.raw(key));

  return {
    countdownHeadline: t("countdown.headline"),
    within: {
      withinMinutes: template("countdown.withinMinutes"),
      withinHoursOnly: template("countdown.withinHoursOnly"),
      withinHoursMinutes: template("countdown.withinHoursMinutes"),
      withinDaysHoursMinutes: template("countdown.withinDaysHoursMinutes"),
      expired: t("countdown.expired"),
    },
    payWithinAriaLabel: template("countdown.ariaLabel"),
    priceTotal: t("priceTotal"),
    vendorLine: template("vendorLine"),
    itemCount: template("itemCount"),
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
