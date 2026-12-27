import { apiErrorMessages } from "@vergeo/config";
import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../../../lib/page-title";
import { PendingPaymentShell, type PendingLabels } from "../../_components/ussd-wait";
import { groupRoutesFromQuery, type SearchParams } from "../../_lib/group-checkout";

import type { Metadata } from "next";

import { codTrustLine } from "@/lib/cod-trust";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "checkout", "checkout.pending.neutralTitle", {
    index: false,
    follow: false,
  });
}

type PageProps = {
  params: Promise<{ locale: string; groupId: string }>;
  searchParams?: Promise<SearchParams & { ticket?: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({
    locale,
    groupId: "00000000-0000-0000-0000-000000000000",
  }));
}

function buildPendingLabels(locale: string, messages: AbstractIntlMessages): PendingLabels {
  const t = createTranslator({ locale, messages, namespace: "checkout" });
  const commonT = createTranslator({ locale, messages, namespace: "common" });

  return {
    pageTitle: t("checkout.pending.pageTitle"),
    neutralTitle: t("checkout.pending.neutralTitle"),
    loading: t("checkout.pending.loading"),
    error: t("checkout.pending.error"),
    pollAria: t("checkout.pending.pollAria"),
    successRedirect: t("checkout.pending.successRedirect"),
    confirmingTitle: t("checkout.pending.confirmingTitle"),
    confirmingBody: t("checkout.pending.confirmingBody"),
    codTitle: t("checkout.pending.codTitle"),
    codBody: String(t.raw("checkout.pending.codBody")),
    codCta: t("checkout.pending.codCta"),
    youSaved: String(t.raw("checkout.pending.youSaved")),
    codConfirmation: {
      orderNumberLabel: t("checkout.pending.cod.orderNumberLabel"),
      amountDueLabel: t("checkout.pending.cod.amountDueLabel"),
      nextTitle: t("checkout.pending.cod.nextTitle"),
      step1Title: t("checkout.pending.cod.step1Title"),
      step1Body: t("checkout.pending.cod.step1Body"),
      step2Title: t("checkout.pending.cod.step2Title"),
      step2Body: t("checkout.pending.cod.step2Body"),
      step3Title: t("checkout.pending.cod.step3Title"),
      step3Body: t.raw("checkout.pending.cod.step3Body") as string,
      trustLine: codTrustLine(locale, messages),
      helpTitle: t("checkout.pending.cod.helpTitle"),
      helpBody: t("checkout.pending.cod.helpBody"),
      contactCta: t("checkout.pending.cod.contactCta"),
      continueShopping: t("checkout.pending.cod.continueShopping"),
    },
    apiErrors: apiErrorMessages((key) => commonT(key as never)),
    viewOrder: t("checkout.pending.viewOrder"),
    ticketUnavailableBody: t("checkout.pending.ticketUnavailableBody"),
    ussd: {
      title: t("checkout.ussd.title"),
      subtitle: String(t.raw("checkout.ussd.subtitle")),
      amountLabel: t("checkout.ussd.amountLabel"),
      mtnHelp: String(t.raw("checkout.ussd.mtnHelp")),
      airtelHelp: String(t.raw("checkout.ussd.airtelHelp")),
      genericHelp: String(t.raw("checkout.ussd.genericHelp")),
      waiting: t("checkout.ussd.waiting"),
      doNotClose: t("checkout.ussd.doNotClose"),
      noPromptTitle: t("checkout.ussd.noPromptTitle"),
      noPromptBody: String(t.raw("checkout.ussd.noPromptBody")),
      noPromptCheck: t("checkout.ussd.noPromptCheck"),
      noPromptCancel: t("checkout.ussd.noPromptCancel"),
      noPromptCancelling: t("checkout.ussd.noPromptCancelling"),
      noPromptCancelError: t("checkout.ussd.noPromptCancelError"),
      noPromptCollected: t("checkout.ussd.noPromptCollected"),
      networkMtn: t("checkout.ussd.networkMtn"),
      networkAirtel: t("checkout.ussd.networkAirtel"),
      pollAria: t("checkout.pending.pollAria"),
    },
    failed: {
      timeoutTitle: t("checkout.pending.timeoutTitle"),
      timeoutBody: t("checkout.pending.timeoutBody"),
      retry: t("checkout.pending.retry"),
      retrying: t("checkout.pending.retrying"),
      retryError: t("checkout.pending.retryError"),
      cancelledTitle: t("checkout.pending.cancelledTitle"),
      cancelledBody: t("checkout.pending.cancelledBody"),
      cancelledCta: t("checkout.pending.cancelledCta"),
    },
  };
}

export default async function PendingCheckoutPage({ params, searchParams }: PageProps) {
  const { locale, groupId } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const baseMessages = await getMessages();
  const checkoutMessages = await loadNamespace(locale as Locale, "checkout");
  const messages = {
    ...baseMessages,
    checkout: checkoutMessages,
  } as AbstractIntlMessages;
  const labels = buildPendingLabels(locale, messages);
  const ticketCheckout = (await searchParams)?.ticket === "1";

  return (
    <div className="lg:mx-auto lg:w-full lg:max-w-2xl">
      <PendingPaymentShell
        locale={locale}
        groupId={groupId}
        labels={labels}
        ticketCheckout={ticketCheckout}
        groupRoutes={groupRoutesFromQuery(locale, groupId, await searchParams)}
      />
    </div>
  );
}
