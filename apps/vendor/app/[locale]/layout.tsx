import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { fontVariables } from "@vergeo/ui/fonts";
import { ThemeProvider } from "@vergeo/ui/src/theme-provider";
import { ThemeScript } from "@vergeo/ui/src/theme-script";
import { ToastProvider } from "@vergeo/ui/src/toast";
import { notFound } from "next/navigation";
import { NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { resolveVendorNavCapabilities } from "../../lib/nav-capabilities";
import { isVendorTypeViewsEnabled, resolveVendorBusinessType } from "../../lib/route-capabilities";
import { BASE_SPEC, pickMessages, specNamespaces } from "../../lib/route-messages";
import { SentryInit } from "../sentry-init";

import { VendorShell } from "./_components/vendor-shell";

import type { Metadata, Viewport } from "next";

import "../globals.css";

export const metadata: Metadata = {
  title: {
    template: "%s · Convergeo Vendor",
    default: "Convergeo Vendor",
  },
  icons: {
    icon: [
      { url: "/favicon.ico", sizes: "any" },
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
};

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

export default async function LocaleLayout({ children, params }: LayoutProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    notFound();
  }

  setRequestLocale(locale);
  // Only the shell chrome ships here (BASE_SPEC: nav, business switcher, trial banner,
  // bell). Each route segment layout adds the branches its views read through
  // <RouteMessages>; shipping every catalog on every page cost ~170KB raw of RSC payload.
  // Capabilities run in the same batch as the catalogs so the slowest probe is not
  // serialised behind them.
  const baseNamespaces = specNamespaces(BASE_SPEC);
  const [baseMessages, baseLoaded, navCapabilities, vendorTypeViews, businessType] =
    await Promise.all([
      getMessages(),
      Promise.all(baseNamespaces.map((namespace) => loadNamespace(locale as Locale, namespace))),
      resolveVendorNavCapabilities(),
      isVendorTypeViewsEnabled(),
      resolveVendorBusinessType(),
    ]);
  const messages: Record<string, unknown> = { ...baseMessages };
  baseNamespaces.forEach((namespace, index) => {
    messages[namespace] = pickMessages(
      baseLoaded[index] ?? {},
      BASE_SPEC[namespace as keyof typeof BASE_SPEC],
    );
  });

  // Translated toast copy for emitToastKey() call sites (common.toast).
  const toastCopy = (
    (baseMessages as Record<string, unknown>).common as Record<string, unknown> | undefined
  )?.toast as Record<string, unknown> | undefined;
  const toastDismiss = typeof toastCopy?.dismiss === "string" ? toastCopy.dismiss : undefined;

  return (
    <html lang={locale} className={fontVariables()} suppressHydrationWarning>
      <head>
        {/* Pre-paint theme bootstrap — avoids a light/dark flash before hydration. */}
        <ThemeScript />
      </head>
      <body className="font-body antialiased">
        <ThemeProvider>
          <NextIntlClientProvider messages={messages as AbstractIntlMessages}>
            {/* Lazy Sentry loader — renders null; pulls the SDK into an async chunk. */}
            <SentryInit />
            {/* Authenticated chrome; header + nav, bare children on the login route. */}
            <ToastProvider dismissLabel={toastDismiss} copy={toastCopy}>
              <VendorShell
                locale={locale}
                capabilities={navCapabilities}
                vendorTypeViews={vendorTypeViews}
                businessType={businessType}
              >
                {children}
              </VendorShell>
            </ToastProvider>
          </NextIntlClientProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
