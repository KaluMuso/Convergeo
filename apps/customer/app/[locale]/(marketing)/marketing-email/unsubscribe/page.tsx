import { loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { setRequestLocale } from "next-intl/server";

import { MARKETING_MAIN_SHELL_CLASS } from "../../../../../lib/marketing-main-shell";
import { UnsubscribeAlert } from "../../alerts/unsubscribe/_components/unsubscribe-alert";

import type { Metadata } from "next";

/** Shape of the signed token in offer emails; the API checks the signature. */
const TOKEN_SHAPE = /^[A-Za-z0-9_-]{64}$/;

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ token?: string | string[] }>;
};

async function getUnsubscribeTranslator(locale: string) {
  const marketing = await loadNamespace(locale as Locale, "marketing");
  return createTranslator({
    locale,
    messages: { marketing } as AbstractIntlMessages,
    namespace: "marketing.offersUnsubscribe",
  }) as unknown as (key: string) => string;
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const t = await getUnsubscribeTranslator(locale);
  return {
    title: t("title"),
    robots: { index: false, follow: false },
    // The link holds a personal token: never pass it on to other sites.
    referrer: "no-referrer",
  };
}

export default async function UnsubscribeOffersPage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getUnsubscribeTranslator(locale);
  const { token } = await searchParams;

  return (
    <main id="marketing-main" className={`${MARKETING_MAIN_SHELL_CLASS} max-w-md py-10`}>
      <UnsubscribeAlert
        endpoint="/marketing-email/unsubscribe"
        token={typeof token === "string" && TOKEN_SHAPE.test(token) ? token : null}
        labels={{
          heading: t("heading"),
          body: t("body"),
          button: t("button"),
          working: t("working"),
          doneHeading: t("doneHeading"),
          doneBody: t("doneBody"),
          invalidHeading: t("invalidHeading"),
          invalidBody: t("invalidBody"),
          failed: t("failed"),
        }}
      />
    </main>
  );
}
