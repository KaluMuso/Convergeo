"use client";

import { ErrorState } from "@vergeo/ui/src/error-state";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { useSession } from "../../../../lib/customer-session";

import { AccountListSyncLoading } from "./account-list-sync-loading";

/** How long to wait on “Updating your account…” before offering Try again. */
export const ACCOUNT_LIST_SYNC_TIMEOUT_MS = 8_000;

/** Hide an already-mounted server list as soon as its authenticated identity changes. */
export function AccountListBoundary({
  accountId,
  children,
}: {
  accountId: string;
  children: ReactNode;
}) {
  const { session, loading, generation } = useSession();
  const router = useRouter();
  const t = useTranslations("account.listStates");
  const [hydrated, setHydrated] = useState(false);
  const [syncTimedOut, setSyncTimedOut] = useState(false);
  const [syncRetryEpoch, setSyncRetryEpoch] = useState(0);
  const refreshedGeneration = useRef<number | null>(null);

  // A stale RSC payload can mount after an account change. Recheck before its
  // first browser paint, including when this boundary has never mounted before.
  useLayoutEffect(() => setHydrated(true), []);

  const matches = !loading && session?.user.id === accountId;
  const awaitingSync = hydrated && !matches;

  useEffect(() => {
    if (!awaitingSync) {
      setSyncTimedOut(false);
      return;
    }
    const timeoutId = window.setTimeout(() => setSyncTimedOut(true), ACCOUNT_LIST_SYNC_TIMEOUT_MS);
    return () => window.clearTimeout(timeoutId);
  }, [awaitingSync, generation, syncRetryEpoch]);

  useEffect(() => {
    if (!hydrated || loading || matches || refreshedGeneration.current === generation) return;
    refreshedGeneration.current = generation;
    router.refresh();
  }, [generation, hydrated, loading, matches, router]);

  // Keep the authenticated server HTML for SSR. After hydration, only the
  // matching browser identity may see this server payload or its action links.
  if (!hydrated || matches) {
    return children;
  }
  if (syncTimedOut) {
    return (
      <ErrorState
        title={t("loadFailedTitle")}
        body={t("loadFailedBody")}
        retryLabel={t("retry")}
        onRetry={() => {
          setSyncTimedOut(false);
          setSyncRetryEpoch((epoch) => epoch + 1);
          router.refresh();
        }}
        data-testid="account-list-sync-error"
        className="w-full rounded-xl border border-border bg-surface py-10"
      />
    );
  }
  return <AccountListSyncLoading />;
}
