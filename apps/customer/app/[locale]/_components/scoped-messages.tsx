"use client";

import {
  useLocale,
  useMessages,
  NextIntlClientProvider,
  type AbstractIntlMessages,
} from "next-intl";
import { useMemo, type ReactNode } from "react";

/**
 * Adds namespaces to the nearest client i18n provider for one subtree, keeping every
 * namespace the parent already supplies. Lets a route group ship an extra namespace
 * (e.g. `checkout` on /cart and /checkout) without it riding on every other page's
 * serialized payload.
 */
export function ExtraMessages({
  extra,
  children,
}: {
  extra: AbstractIntlMessages;
  children: ReactNode;
}) {
  const parent = useMessages();
  const locale = useLocale();
  const merged = useMemo(() => ({ ...parent, ...extra }) as AbstractIntlMessages, [parent, extra]);
  return (
    <NextIntlClientProvider locale={locale} messages={merged}>
      {children}
    </NextIntlClientProvider>
  );
}
