import { ApiError } from "@vergeo/config";
import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { redirect } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { AccountListBoundary } from "../../_components/account-list-boundary";
import { getAccountListSession } from "../../_components/account-list-server";
import { buildToPayLabels } from "../_components/build-to-pay-labels";
import { createOrdersApiClient } from "../_components/orders-api";
import { OrdersSubnav } from "../_components/orders-subnav";
import { ToPayPanel } from "../_components/to-pay-panel";
import { filterAwaitingGroups } from "../_components/to-pay-utils";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const account = await loadNamespace(locale as Locale, "account");
  const ordersNav = account.orders as { tabs: { toPay: string } } | undefined;
  return {
    title: ordersNav?.tabs.toPay ?? "To pay",
    robots: { index: false, follow: false },
  };
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function AccountOrdersToPayPage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const { accountId, accessToken } = await getAccountListSession(locale);
  const baseMessages = await getMessages();
  const accountMessages = await loadNamespace(locale as Locale, "account");
  const messages = {
    ...baseMessages,
    account: accountMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({ locale, messages, namespace: "orders" }) as {
    (key: string): string;
  };
  const toPayLabels = buildToPayLabels(locale, accountMessages as AbstractIntlMessages);

  const api = createOrdersApiClient(() => accessToken);
  let groups: Awaited<ReturnType<typeof api.listOrders>>["groups"] = [];
  try {
    ({ groups } = await api.listOrders());
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) {
      throw error;
    }
    const content = (
      <section className="py-6" data-testid="orders-to-pay-error">
        <EmptyState
          title={t("error.title")}
          body={t("error.body")}
          action={
            <LinkButton
              href={`/${locale}/account/orders/to-pay`}
              variant="primary"
              className="px-5 text-sm"
              LinkComponent={Link}
            >
              {t("error.retry")}
            </LinkButton>
          }
        />
      </section>
    );
    return <AccountListBoundary accountId={accountId}>{content}</AccountListBoundary>;
  }

  const awaitingGroups = filterAwaitingGroups(groups);
  // Nothing to pay (always so while pay-later is off, and right after paying).
  if (awaitingGroups.length === 0) {
    redirect(`/${locale}/account/orders`);
  }
  const tabs = (accountMessages.orders as { tabs: { aria: string; all: string; toPay: string } })
    .tabs;

  const content = (
    <section className="space-y-4 sm:space-y-6">
      <header className="space-y-1">
        <h2 className="font-display text-h2 text-display-ink">{tabs.toPay}</h2>
      </header>

      <OrdersSubnav
        locale={locale}
        active="toPay"
        awaitingCount={awaitingGroups.length}
        labels={tabs}
      />

      <ToPayPanel
        locale={locale}
        accessToken={accessToken}
        groups={awaitingGroups}
        labels={toPayLabels}
      />
    </section>
  );

  return <AccountListBoundary accountId={accountId}>{content}</AccountListBoundary>;
}
