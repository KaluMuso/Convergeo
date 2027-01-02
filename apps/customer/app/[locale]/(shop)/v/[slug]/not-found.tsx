import { loadNamespace, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getLocale } from "next-intl/server";

export default async function ShopNotFound() {
  const locale = await getLocale();
  const t = createTranslator({
    locale,
    messages: {
      directory: await loadNamespace(locale as Locale, "directory"),
    } as AbstractIntlMessages,
    namespace: "directory",
  });
  return (
    <div className="mx-auto w-full max-w-3xl py-10" data-testid="vendor-not-found">
      <EmptyState
        title={t("profile.shopNotFoundTitle")}
        body={t("profile.shopNotFoundBody")}
        action={
          <LinkButton
            href={`/${locale}/vendors`}
            variant="primary"
            className="rounded-lg text-sm"
            LinkComponent={Link}
          >
            {t("profile.shopNotFoundBrowse")}
          </LinkButton>
        }
      />
    </div>
  );
}
