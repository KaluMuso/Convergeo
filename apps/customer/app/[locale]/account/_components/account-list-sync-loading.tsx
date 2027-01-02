"use client";

import { Skeleton } from "@vergeo/ui/src/skeleton";
import { useTranslations } from "next-intl";

/** Shown while the browser session and server-rendered account payload are out of sync. */
export function AccountListSyncLoading() {
  const t = useTranslations("account.listStates");
  return (
    <div
      role="status"
      aria-live="polite"
      aria-busy="true"
      className="space-y-3 rounded border border-border bg-surface p-4 lg:p-5"
      data-testid="account-list-sync-loading"
    >
      <span className="sr-only">{t("refreshing")}</span>
      <Skeleton shape="line" height="1.25rem" width="45%" />
      <Skeleton shape="block" height="5rem" />
      <Skeleton shape="block" height="5rem" />
    </div>
  );
}
