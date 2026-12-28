import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { PageHeader } from "@vergeo/ui/src/page-header";
import Link from "next/link";
import { createTranslator, NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { BottomNavClient } from "../(shop)/_components/bottom-nav-client";
import { LazyCartHostSlot } from "../(shop)/_components/cart/lazy-cart-host-slot";
import { buildShopBottomNavItems } from "../(shop)/_components/shop-bottom-nav-items";
import { ShopHeaderSlot } from "../(shop)/_components/shop-header-slot";
import { SkipLink } from "../(shop)/_components/skip-link";
import { loyaltyPointsEnabled } from "../../../lib/loyalty/flag-server";
import { loadMergeRecoveryLabels } from "../../../lib/merge-recovery-labels.server";
import { fetchPilotHideConfig } from "../../../lib/pilot-hide-config";
import { socialContactsEnabled } from "../../../lib/social/flag-server";
import { getStorefrontAvailability } from "../../../lib/storefront-availability";
import { CustomerAuthBarrier } from "../_components/customer-auth-barrier";
import { TopUtilityBarSlot } from "../_components/top-utility-bar-slot";

import { ACCOUNT_BOTTOM_NAV_ENABLED } from "./_components/account-feature-flags";
import { AccountNav } from "./_components/account-nav";
import { requireAuthenticatedAccount } from "./_components/account-server";

import type { Metadata } from "next";

export const metadata: Metadata = {
  robots: {
    index: false,
    follow: false,
  },
};

type AccountLayoutProps = {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
};

export default async function AccountLayout({ children, params }: AccountLayoutProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  await requireAuthenticatedAccount(locale);
  const [showPeople, showRewards, pilotHide, availability] = await Promise.all([
    socialContactsEnabled(),
    loyaltyPointsEnabled(),
    fetchPilotHideConfig(),
    getStorefrontAvailability(),
  ]);

  const baseMessages = await getMessages();
  const [accountMessages, commonMessages, navMessages, ordersMessages, checkoutMessages] =
    await Promise.all([
      loadNamespace(locale as Locale, "account"),
      loadNamespace(locale as Locale, "common"),
      loadNamespace(locale as Locale, "nav"),
      loadNamespace(locale as Locale, "orders"),
      loadNamespace(locale as Locale, "checkout"),
    ]);
  const messages = {
    ...baseMessages,
    account: accountMessages,
    common: commonMessages,
    nav: navMessages,
    orders: ordersMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({ locale, messages, namespace: "account" });
  const tNav = createTranslator({ locale, messages, namespace: "nav" });
  const mergeRecoveryLabels = await loadMergeRecoveryLabels(locale as Locale);

  const bottomItems = buildShopBottomNavItems({
    locale,
    askVergeo: pilotHide.askVergeo,
    labels: {
      home: tNav("shop.home"),
      browse: tNav("shop.browse"),
      ask: tNav("shop.ask"),
      orders: tNav("shop.orders"),
      account: tNav("shop.account"),
    },
  });

  return (
    <div className="flex min-h-dvh flex-col">
      <CustomerAuthBarrier labels={mergeRecoveryLabels} />
      <SkipLink mainId="account-main" label={tNav("skipToContent")} />
      <TopUtilityBarSlot locale={locale} />
      {/* Same header as the shop pages (All Categories, search, Shops/Services/Events). */}
      <ShopHeaderSlot locale={locale} />
      <div className="mx-auto w-full max-w-[1400px] flex-1 px-4 pb-[calc(6rem+env(safe-area-inset-bottom,0px))] pt-6 sm:px-6 lg:px-6 lg:pb-12">
        <main id="account-main" tabIndex={-1} className="focus-visible:outline-none">
          <PageHeader
            title={t("title")}
            actions={
              <Link
                href={`/${locale}`}
                className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline"
              >
                {t("hub.backToShop")}
              </Link>
            }
            className="mb-2"
          />
          <AccountNav
            locale={locale}
            showPeople={showPeople}
            showRewards={showRewards}
            showSaved={pilotHide.wishlist}
            showBusiness={pilotHide.businessBuyers}
            showTickets={availability.events}
            showJobs={availability.services}
            showQuotes={availability.services}
            labels={{
              ariaLabel: t("title"),
              overview: t("nav.overview"),
              orders: t("nav.orders"),
              returns: t("nav.returns"),
              rewards: t("nav.rewards"),
              tickets: t("nav.tickets"),
              jobs: t("nav.jobs"),
              quotes: t("nav.quotes"),
              enquiries: t("nav.enquiries"),
              saved: t("nav.saved"),
              following: t("nav.following"),
              people: showPeople ? t("nav.people") : undefined,
              addresses: t("nav.addresses"),
              preferences: t("nav.preferences"),
              profile: t("nav.profile"),
              business: t("nav.business"),
              privacy: t("nav.privacy"),
              signOut: t("nav.signOut"),
              signingOut: t("nav.signingOut"),
            }}
          />
          {/*
           * Client i18n context for account pages. The root provider only carries
           * `common`, so fully-client pages here (e.g. privacy) that call
           * useTranslations("account.*") need the `account` namespace supplied
           * explicitly — otherwise every key renders as MISSING_MESSAGE. The
           * jobs/tickets subtrees add their own `services`/`events` providers.
           */}
          <NextIntlClientProvider
            locale={locale}
            messages={{
              account: accountMessages,
              common: commonMessages,
              orders: ordersMessages,
              nav: navMessages,
            }}
          >
            {children}
          </NextIntlClientProvider>
        </main>
      </div>
      {/* The header cart button opens the mini-cart drawer, which lives in this host. */}
      <NextIntlClientProvider
        locale={locale}
        messages={{ checkout: checkoutMessages, common: commonMessages }}
      >
        <LazyCartHostSlot locale={locale} />
      </NextIntlClientProvider>
      {ACCOUNT_BOTTOM_NAV_ENABLED ? (
        <BottomNavClient
          items={bottomItems}
          ariaLabel={tNav("shop.bottomAriaLabel")}
          locale={locale}
        />
      ) : null}
    </div>
  );
}
