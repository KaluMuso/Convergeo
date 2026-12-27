import { AnalyticsProvider } from "@vergeo/analytics/provider";
import {
  isSeoIndexableLocale,
  loadNamespace,
  LOCALES,
  robotsForLocalePublication,
  type Locale,
} from "@vergeo/i18n";
import { fontVariables } from "@vergeo/ui/fonts";
import { Footer } from "@vergeo/ui/src/footer";
import { SeasonalThemeStyle } from "@vergeo/ui/src/seasonal-theme";
import { getMetadataBase } from "@vergeo/ui/src/seo/metadata";
import { ThemeProvider } from "@vergeo/ui/src/theme-provider";
import { ThemeScript } from "@vergeo/ui/src/theme-script";
import { ToastProvider } from "@vergeo/ui/src/toast";
import { notFound } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { NextIntlClientProvider } from "next-intl";
import { getMessages, getTranslations, setRequestLocale } from "next-intl/server";

import { fetchPilotHideConfig } from "../../lib/pilot-hide-config";
import { PilotHideProvider } from "../../lib/pilot-hide-context";
import { SecondaryLink } from "../../lib/secondary-link";
import { defaultSocialImages } from "../../lib/seo/social-image";
import { fetchStorefrontConfig } from "../../lib/storefront-config";
import { SentryInit } from "../sentry-init";

import { buildWhatsappLink } from "./(marketing)/contact/_components/config";
import { type LegalTranslator } from "./(marketing)/legal/_components/legal-shell";
import { ChunkErrorRecovery } from "./_components/chunk-error-recovery";
import { LazyFloatingActions } from "./_components/lazy-floating-actions";
import { LocaleSwitcher } from "./_components/locale-switcher";
import { MotionReady } from "./_components/motion-ready";
import { PageViewTracker } from "./_components/page-view-tracker";
import { ServiceWorkerRegister } from "./_components/service-worker-register";

import type { FloatingActionsLabels } from "./_components/floating-actions";
import type { Metadata, Viewport } from "next";

import "../globals.css";

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

type LayoutProps = {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

/**
 * Locale-wide SEO publication gate (CUST-SEO-02).
 * Unapproved locales (bem/nya until native review) stay routable but noindex,follow.
 * Child routes may still set stricter robots (e.g. search noindex,nofollow).
 */
export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  const [t, storefront] = await Promise.all([
    getTranslations({ locale, namespace: "common" }),
    fetchStorefrontConfig(),
  ]);
  const appName = t("app.name");
  const productsOnlyPilot = !storefront.servicesLive && !storefront.eventsLive;
  const description = productsOnlyPilot
    ? t("meta.defaultDescriptionProducts")
    : t("meta.defaultDescription");

  const defaultTitle = productsOnlyPilot ? t("meta.defaultTitleProducts") : t("meta.defaultTitle");

  const base: Metadata = {
    metadataBase: getMetadataBase(),
    title: {
      template: `%s | ${appName}`,
      default: defaultTitle,
    },
    description,
    applicationName: appName,
    icons: {
      icon: [
        { url: "/favicon.ico", sizes: "any" },
        // Light/dark browser chrome get a tuned mark (soft contour vs. soft glow).
        {
          url: "/brand/convergeo-icon-light-32.png",
          sizes: "32x32",
          type: "image/png",
          media: "(prefers-color-scheme: light)",
        },
        {
          url: "/brand/convergeo-icon-dark-32.png",
          sizes: "32x32",
          type: "image/png",
          media: "(prefers-color-scheme: dark)",
        },
        {
          url: "/brand/convergeo-icon-192.png",
          sizes: "192x192",
          type: "image/png",
        },
        {
          url: "/brand/convergeo-icon-512.png",
          sizes: "512x512",
          type: "image/png",
        },
      ],
      apple: [
        {
          url: "/brand/convergeo-icon-180.png",
          sizes: "180x180",
          type: "image/png",
        },
      ],
      shortcut: "/favicon.ico",
    },
    openGraph: {
      siteName: appName,
      type: "website",
      locale,
      title: defaultTitle,
      description,
      images: defaultSocialImages(locale),
    },
    twitter: {
      card: "summary_large_image",
      title: defaultTitle,
      description,
      images: defaultSocialImages(locale).map((image) => image.url),
    },
  };

  if (!isSeoIndexableLocale(locale)) {
    return {
      ...base,
      robots: robotsForLocalePublication(locale),
    };
  }

  return base;
}

export default async function LocaleLayout({ children, params }: LayoutProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    notFound();
  }

  setRequestLocale(locale);
  const [pilotHide, storefront] = await Promise.all([
    fetchPilotHideConfig(),
    fetchStorefrontConfig(),
  ]);
  const productsOnlyPilot = !storefront.servicesLive && !storefront.eventsLive;
  const baseMessages = await getMessages();
  const legalMessages = await loadNamespace(locale as Locale, "legal");
  // `legal` is server-rendered only (footer links) — strip it from the client
  // provider payload (~4 KB gz per page; docs/audit/nextjs-customer.md).
  const { legal: _legalOmit, ...clientNamespaces } = baseMessages as AbstractIntlMessages;
  const messages = clientNamespaces as AbstractIntlMessages;
  const legalScoped = {
    ...baseMessages,
    legal: legalMessages,
  } as AbstractIntlMessages;

  const tLegal = createTranslator({
    locale,
    messages: legalScoped,
    namespace: "legal",
  }) as unknown as LegalTranslator;
  const tCommon = createTranslator({
    locale,
    messages,
    namespace: "common",
  }) as unknown as LegalTranslator;
  const year = new Date().getFullYear();
  const fabCopy = ((messages.common as AbstractIntlMessages | undefined)?.fab ?? {}) as Record<
    string,
    string
  >;
  const fabLabels: FloatingActionsLabels = {
    ask: fabCopy.ask ?? "",
    askTitle: fabCopy.askTitle ?? "",
    askHint: fabCopy.askHint ?? "",
    askPlaceholder: fabCopy.askPlaceholder ?? "",
    send: fabCopy.send ?? "",
    voiceStart: fabCopy.voiceStart ?? "",
    voiceStop: fabCopy.voiceStop ?? "",
    listening: fabCopy.listening ?? "",
    voiceUnsupported: fabCopy.voiceUnsupported ?? "",
    voiceDenied: fabCopy.voiceDenied ?? "",
    close: fabCopy.close ?? "",
    showFooter: fabCopy.showFooter ?? "",
    hideFooter: fabCopy.hideFooter ?? "",
  };
  // Translated toast copy for emitToastKey() call sites (no i18n hook needed there).
  const toastCopy = ((messages.common as AbstractIntlMessages | undefined)?.toast ?? {}) as Record<
    string,
    unknown
  >;
  const appName = tCommon("app.name");
  const localeSwitcherLabels = {
    ariaLabel: tCommon("locale.switchAria"),
    names: {
      en: tCommon("locale.names.en"),
      bem: tCommon("locale.names.bem"),
      nya: tCommon("locale.names.nya"),
      fr: tCommon("locale.names.fr"),
      zh: tCommon("locale.names.zh"),
      sw: tCommon("locale.names.sw"),
    },
  };

  const whatsappHref = buildWhatsappLink();

  const footerColumns = [
    {
      key: "legal",
      heading: tLegal("footer.legalHeading"),
      links: [
        {
          key: "terms",
          href: `/${locale}/legal/terms`,
          label: tLegal("footer.links.terms"),
        },
        {
          key: "privacy",
          href: `/${locale}/legal/privacy`,
          label: tLegal("footer.links.privacy"),
        },
        {
          key: "returns",
          href: `/${locale}/legal/returns`,
          label: tLegal("footer.links.returns"),
        },
        {
          key: "vendorAgreement",
          href: `/${locale}/legal/vendor-agreement`,
          label: tLegal("footer.links.vendorAgreement"),
        },
      ],
    },
    {
      key: "help",
      heading: tLegal("footer.helpHeading"),
      links: [
        {
          key: "help",
          href: `/${locale}/help`,
          label: tLegal("footer.links.help"),
        },
        {
          key: "contact",
          href: `/${locale}/contact`,
          label: tLegal("footer.links.contact"),
        },
        {
          key: "about",
          href: `/${locale}/about`,
          label: tLegal("footer.links.about"),
        },
        // Config-driven: only present when NEXT_PUBLIC_SUPPORT_WHATSAPP is set.
        ...(whatsappHref
          ? [
              {
                key: "whatsapp",
                href: whatsappHref,
                label: tLegal("footer.links.whatsapp"),
              },
            ]
          : []),
      ],
    },
    {
      key: "sell",
      heading: tLegal("footer.sellHeading"),
      links: [
        {
          key: "sell",
          href: `/${locale}/sell`,
          label: tLegal("footer.links.sell"),
        },
        {
          key: "bookAVisit",
          href: `/${locale}/book-a-visit`,
          label: tLegal("footer.links.bookAVisit"),
        },
      ],
    },
  ];

  return (
    <html lang={locale} className={fontVariables()} suppressHydrationWarning>
      <head>
        {/* Pre-paint theme bootstrap — sets <html data-theme> before first paint
            so the token palette (and body bg/text) never flash. Default choice
            is system (ThemeScript collapses missing/invalid storage to OS). */}
        <ThemeScript />
        {/* Seasonal brand re-skin (SELECTION.md §8). Operator-selected via the
            NEXT_PUBLIC_SEASONAL_THEME env (single knob both apps read) —
            server-rendered inline CSS, so the seasonal palette is present on
            first paint with no flash and no client cost. Overrides win by
            specificity (see seasonalThemeCss), and the dark block applies once
            <ThemeScript /> stamps data-theme. Default preset ⇒ renders null. */}
        <SeasonalThemeStyle preset={process.env.NEXT_PUBLIC_SEASONAL_THEME} />
      </head>
      <body className="flex min-h-dvh flex-col font-body antialiased">
        <ThemeProvider>
          {/* `checkout` ships only under cart/checkout routes (+ lazy mini-cart); see scoped-messages. */}
          <NextIntlClientProvider messages={clientNamespaces as AbstractIntlMessages}>
            <ToastProvider dismissLabel={tCommon("toast.dismiss")} copy={toastCopy}>
              {/* Lazy Sentry loader — renders null; pulls the SDK into an async chunk. */}
              <SentryInit />
              {/* Probe `/sw.js` before registering — never register a missing worker. */}
              <ServiceWorkerRegister />
              <ChunkErrorRecovery />
              {/* Consent-aware GA4 mirror; SSR-safe (renders null, no CLS). GA4 fires
                only on consent — the anonymized server log is the source of truth. */}
              <AnalyticsProvider measurementId={process.env.NEXT_PUBLIC_GA4_MEASUREMENT_ID} />
              {/* analytics_v2 page_view (no-op unless NEXT_PUBLIC_ANALYTICS_V2_TRACKING=1). */}
              <PageViewTracker />
              {/* After first paint, allow route entrance motion (skipped on SSR HTML). */}
              <MotionReady />
              <PilotHideProvider value={pilotHide}>
                <div className="flex flex-1 flex-col">{children}</div>
                {/* Footer inline on most pages; on home it becomes an overlay sheet
                behind the floating toggle (keeps the infinite feed clear). */}
                <LazyFloatingActions
                  locale={locale}
                  labels={fabLabels}
                  showAskVergeo={pilotHide.askVergeo}
                  footer={
                    <Footer
                      appName={appName}
                      copyright={tLegal("footer.copyright", { year, appName })}
                      columns={footerColumns}
                      paymentNote={tCommon("paymentTrust.footerPaymentNote")}
                      tagline={
                        productsOnlyPilot
                          ? tCommon("meta.defaultDescriptionProducts")
                          : tCommon("meta.defaultDescription")
                      }
                      // Pilot is cash on delivery only: no escrow claim site-wide.
                      sealLabel={tCommon("paymentTrust.footerSeal")}
                      LinkComponent={SecondaryLink}
                      trailing={
                        <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:gap-4">
                          <LocaleSwitcher locale={locale} labels={localeSwitcherLabels} />
                          <p className="m-0 text-micro" style={{ color: "var(--panel-muted)" }}>
                            <SecondaryLink
                              href={`/${locale}/account/preferences`}
                              className="inline-flex min-h-11 items-center underline-offset-2 hover:underline"
                              style={{ color: "var(--panel-muted)" }}
                            >
                              {tCommon("theme.displayPreferences")}
                            </SecondaryLink>
                          </p>
                        </div>
                      }
                    />
                  }
                />
              </PilotHideProvider>
            </ToastProvider>
          </NextIntlClientProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
