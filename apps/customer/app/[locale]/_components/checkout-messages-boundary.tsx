"use client";

import { loadNamespace, type Locale } from "@vergeo/i18n";
import { NextIntlClientProvider, useMessages, type AbstractIntlMessages } from "next-intl";
import { useEffect, useMemo, useState, type ReactNode } from "react";

/**
 * Loads the `checkout` namespace in the browser (an async chunk) instead of shipping
 * it in every shop page's RSC payload, then renders `children` inside a provider that
 * has it. Children render only once the messages are present, so a consumer never sees
 * raw key paths. Intended for the lazily-mounted mini-cart host.
 */
export default function CheckoutMessagesBoundary({
  locale,
  children,
}: {
  locale: string;
  children: ReactNode;
}) {
  const parent = useMessages();
  const [checkout, setCheckout] = useState<AbstractIntlMessages | null>(null);

  useEffect(() => {
    let cancelled = false;
    void loadNamespace(locale as Locale, "checkout")
      .then((messages) => {
        if (!cancelled) setCheckout(messages as AbstractIntlMessages);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [locale]);

  const merged = useMemo(
    () => (checkout ? ({ ...parent, checkout } as AbstractIntlMessages) : null),
    [parent, checkout],
  );

  if (!merged) return null;
  return (
    <NextIntlClientProvider locale={locale} messages={merged}>
      {children}
    </NextIntlClientProvider>
  );
}
