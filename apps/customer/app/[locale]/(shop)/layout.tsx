import { loadNamespace, type Locale } from "@vergeo/i18n";
import { IconAccount, IconAsk, IconHome, IconOrders, IconSearch } from "@vergeo/ui/src/icons";
import { createTranslator, NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { loadMergeRecoveryLabels } from "../../../lib/merge-recovery-labels.server";
import { fetchPilotHideConfig } from "../../../lib/pilot-hide-config";
import { CustomerAuthBarrier } from "../_components/customer-auth-barrier";
import { LazyCheckoutMessages } from "../_components/lazy-checkout-messages";
import { TopUtilityBarSlot } from "../_components/top-utility-bar-slot";

import { BottomNavClient } from "./_components/bottom-nav-client";
import { LazyCartHostSlotOnOtherRoutes } from "./_components/cart/lazy-cart-host-slot-on-other-routes";
import { LazyInstallPrompt } from "./_components/lazy-install-prompt";
import { ServiceInfoBar } from "./_components/service-info-bar";
import { ShopHeaderSlot } from "./_components/shop-header-slot";

type ShopLayoutProps = {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
};

export default async function ShopLayout({ children, params }: ShopLayoutProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const pilotHide = await fetchPilotHideConfig();

  const baseMessages = await getMessages();
  // `checkout` is intentionally NOT here: the mini-cart host loads it lazily
  // (LazyCheckoutMessages) and /cart + /checkout supply it via their own layouts.
  const [catalogMessages, searchMessages, navMessages] = await Promise.all([
    loadNamespace(locale as Locale, "catalog"),
    loadNamespace(locale as Locale, "search"),
    loadNamespace(locale as Locale, "nav"),
  ]);
  const messages = {
    ...baseMessages,
    catalog: catalogMessages,
    search: searchMessages,
    nav: navMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({ locale, messages, namespace: "nav" });
  const tCatalog = createTranslator({ locale, messages, namespace: "catalog" });
  const mergeRecoveryLabels = await loadMergeRecoveryLabels(locale as Locale);
  const bottomItems = [
    {
      key: "home",
      icon: <IconHome />,
      label: t("shop.home"),
      href: `/${locale}`,
    },
    {
      key: "browse",
      icon: <IconSearch />,
      label: t("shop.browse"),
      href: `/${locale}/search`,
    },
    ...(pilotHide.askVergeo
      ? [
          {
            key: "ask",
            icon: <IconAsk />,
            label: t("shop.ask"),
            href: `/${locale}/ask`,
          },
        ]
      : []),
    {
      key: "orders",
      icon: <IconOrders />,
      label: t("shop.orders"),
      href: `/${locale}/account/orders`,
    },
    {
      key: "account",
      icon: <IconAccount />,
      label: t("shop.account"),
      href: `/${locale}/account`,
    },
  ];

  return (
    <NextIntlClientProvider locale={locale} messages={messages}>
      <CustomerAuthBarrier labels={mergeRecoveryLabels} />
      <TopUtilityBarSlot locale={locale} />
      <ShopHeaderSlot locale={locale} />
      <ServiceInfoBar
        labels={{
          ariaLabel: tCatalog("home.serviceBar.ariaLabel"),
          message: tCatalog("home.serviceBar.message"),
        }}
      />
      <main
        id="shop-main"
        tabIndex={-1}
        className="shop-main mx-auto min-h-svh w-full max-w-[1400px] flex-1 px-3 pb-20 pt-2 focus-visible:outline-none md:px-5 md:pt-3 lg:px-6 lg:pb-12 lg:pt-4"
      >
        {children}
      </main>
      <BottomNavClient items={bottomItems} ariaLabel={t("shop.bottomAriaLabel")} locale={locale} />
      <LazyCheckoutMessages locale={locale}>
        <LazyCartHostSlotOnOtherRoutes locale={locale} />
      </LazyCheckoutMessages>
      {/* Lets a returning PWA user explicitly activate a waiting worker. */}
      <LazyInstallPrompt />
    </NextIntlClientProvider>
  );
}
