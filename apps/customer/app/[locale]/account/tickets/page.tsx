import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { createTranslator, NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { getAccountAccessToken } from "../_components/account-server";

import { TicketTransferClaimBanner } from "./_components/claim-banner";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const messages = await loadNamespace(locale as Locale, "account");
  const nav = messages.nav as { tickets: string };
  return {
    title: nav.tickets,
    robots: { index: false, follow: false },
  };
}

type WalletTicketSummary = {
  id: string;
  status: string;
  event: {
    id: string;
    title: string;
    venue: string | null;
    slug: string;
  };
  instance: {
    id: string;
    starts_at: string;
  };
  ticket_type: {
    id: string;
    name: string;
    kind: string;
  };
};

/** Null when the tickets could not be loaded, which is not the same as having none. */
async function fetchWalletTickets(accessToken: string): Promise<WalletTicketSummary[] | null> {
  const base = getApiBaseUrl();
  if (!base) {
    return null;
  }
  try {
    const response = await fetch(`${base}/account/tickets`, {
      headers: {
        Authorization: `Bearer ${accessToken}`,
        Accept: "application/json",
      },
      cache: "no-store",
    });
    if (!response.ok) {
      return null;
    }
    const body = (await response.json()) as { tickets?: WalletTicketSummary[] };
    return body.tickets ?? [];
  } catch {
    return null;
  }
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function AccountTicketsPage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const accessToken = await getAccountAccessToken(locale);
  const baseMessages = await getMessages();
  const eventsMessages = await loadNamespace(locale as Locale, "events");
  const messages = {
    ...baseMessages,
    events: eventsMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({
    locale,
    messages,
    namespace: "events.wallet",
  }) as (key: string, values?: Record<string, string | number>) => string;

  const tickets = await fetchWalletTickets(accessToken);

  // Inbound-transfer claim banner (M10-P07). Wrapped in its own provider so the
  // client component gets the `events` namespace regardless of the default
  // client message bundle. Shown above both states — a recipient claiming their
  // first ticket has an empty wallet, so it must render in the empty state too.
  const claimBanner = (
    <NextIntlClientProvider locale={locale} messages={{ events: eventsMessages }}>
      <TicketTransferClaimBanner />
    </NextIntlClientProvider>
  );

  if (tickets === null) {
    return (
      <section
        role="alert"
        className="space-y-4 rounded border border-border bg-surface p-4 py-8 text-center lg:p-5"
      >
        <h2 className="font-display text-h2 text-display-ink">{t("loadFailedTitle")}</h2>
        <p className="text-sm text-text-2">{t("loadFailedBody")}</p>
        <a
          href={`/${locale}/account/tickets`}
          className="inline-flex min-h-11 items-center rounded border border-primary px-5 text-sm font-medium text-primary"
        >
          {t("retry")}
        </a>
      </section>
    );
  }

  if (tickets.length === 0) {
    return (
      <div className="space-y-6">
        {claimBanner}
        <section className="space-y-4 rounded border border-border bg-surface p-4 py-8 text-center lg:p-5">
          <h2 className="font-display text-h2 text-display-ink">{t("emptyTitle")}</h2>
          <p className="text-sm text-text-2">{t("emptyBody")}</p>
          <LinkButton
            href={`/${locale}/events`}
            variant="primary"
            className="px-5 text-sm"
            LinkComponent={Link}
          >
            {t("emptyCta")}
          </LinkButton>
        </section>
      </div>
    );
  }

  return (
    <section className="space-y-4 sm:space-y-6">
      {claimBanner}
      <header className="space-y-1">
        <h2 className="font-display text-h2 text-display-ink">{t("title")}</h2>
      </header>

      <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {tickets.map((ticket) => {
          const startsAt = new Date(ticket.instance.starts_at).toLocaleString(locale, {
            dateStyle: "medium",
            timeStyle: "short",
            timeZone: "Africa/Lusaka",
          });
          const statusKey = ticket.status as "issued" | "checked_in" | "transferred" | "void";

          return (
            <li
              key={ticket.id}
              className="flex flex-col gap-3 rounded border border-border bg-surface p-4 lg:p-5 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0 space-y-1">
                <p className="text-sm font-medium text-display-ink">{ticket.event.title}</p>
                <p className="text-xs text-text-2">
                  {ticket.ticket_type.name}
                  {ticket.event.venue ? ` · ${ticket.event.venue}` : ""}
                </p>
                <p className="text-xs text-text-2">{t("list.startsAt", { datetime: startsAt })}</p>
                <p className="text-xs font-medium text-primary">{t(`list.status.${statusKey}`)}</p>
              </div>
              <LinkButton
                href={`/${locale}/account/tickets/${ticket.id}`}
                variant="secondary"
                className="shrink-0 border-primary px-4 text-sm text-primary"
                LinkComponent={Link}
              >
                {t("list.viewTicket")}
              </LinkButton>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
