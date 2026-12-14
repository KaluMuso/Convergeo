"use client";

import { useSession } from "@vergeo/auth/use-session";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { ErrorState } from "@vergeo/ui/src/error-state";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { createCustomerClipsClient } from "../../../../../lib/customer-clips/client";
import {
  DELETABLE_CUSTOMER_CLIP_STATUSES,
  LIVE_CUSTOMER_CLIP_STATUSES,
  type CustomerClipMineList,
} from "../../../../../lib/customer-clips/types";

export function MyClipsList({ locale }: { locale: string }) {
  const t = useTranslations("customerClips");
  const { session, loading: sessionLoading } = useSession();
  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const client = useMemo(() => createCustomerClipsClient(getToken), [getToken]);

  const [data, setData] = useState<CustomerClipMineList | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [withdrawError, setWithdrawError] = useState(false);

  useEffect(() => {
    if (sessionLoading) return;
    if (!session) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setFailed(false);
    client
      .listMine()
      .then((result) => {
        if (!cancelled) setData(result);
      })
      .catch(() => {
        if (!cancelled) {
          setData(null);
          setFailed(true);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [client, reloadKey, session, sessionLoading]);

  const withdraw = useCallback(
    async (clipId: string) => {
      setBusyId(clipId);
      setWithdrawError(false);
      try {
        await client.withdraw(clipId);
        setReloadKey((key) => key + 1);
      } catch {
        setWithdrawError(true);
      } finally {
        setBusyId(null);
      }
    },
    [client],
  );

  if (loading || sessionLoading) {
    return (
      <p role="status" data-testid="my-clips-loading" className="text-sm text-muted">
        {t("mine.loading")}
      </p>
    );
  }

  if (failed) {
    return (
      <ErrorState
        title={t("mine.error.title")}
        retryLabel={t("mine.error.retry")}
        onRetry={() => setReloadKey((key) => key + 1)}
        data-testid="my-clips-error"
      />
    );
  }

  const items = data?.items ?? [];
  const exhausted = (data?.remaining_this_week ?? 0) <= 0;

  return (
    <section className="flex flex-col gap-4">
      <header className="flex flex-col gap-2">
        <h1 className="font-display text-h2 text-display-ink">{t("mine.title")}</h1>
        <p className="text-sm text-muted">{t("mine.intro")}</p>
        {data ? (
          <p data-testid="my-clips-quota" className="text-sm text-text">
            {exhausted
              ? t("mine.quota.exhausted", {
                  cap: data.weekly_cap,
                  days: data.window_days,
                })
              : t("mine.quota.label", {
                  remaining: data.remaining_this_week,
                  cap: data.weekly_cap,
                })}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Link
            href={`/${locale}/account/clips/share`}
            aria-disabled={exhausted}
            data-testid="my-clips-share-cta"
            className={`tap inline-flex min-h-11 items-center rounded-full px-4 py-2 text-sm font-medium ${
              exhausted
                ? "pointer-events-none border border-border bg-bg-2 text-muted"
                : "bg-primary text-[var(--primary-btn-fg)]"
            }`}
          >
            {t("mine.shareCta")}
          </Link>
          <Link
            href={`/${locale}/customer-clips`}
            data-testid="my-clips-feed-cta"
            className="tap inline-flex min-h-11 items-center rounded-full border border-border bg-surface px-4 py-2 text-sm text-text"
          >
            {t("mine.feedCta")}
          </Link>
        </div>
      </header>

      {withdrawError ? (
        <p role="alert" data-testid="my-clips-withdraw-error" className="text-sm text-danger">
          {t("mine.withdrawError")}
        </p>
      ) : null}

      {items.length === 0 ? (
        <EmptyState
          illustration="empty-cart"
          title={t("mine.empty.title")}
          body={t("mine.empty.body")}
          data-testid="my-clips-empty"
        />
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((clip) => {
            const live = LIVE_CUSTOMER_CLIP_STATUSES.has(clip.status);
            const canWithdraw = DELETABLE_CUSTOMER_CLIP_STATUSES.has(clip.status);
            const knownStatuses = new Set([
              "draft",
              "screening",
              "pending",
              "published",
              "rejected",
              "taken_down",
            ]);
            const statusKey = knownStatuses.has(clip.status)
              ? `mine.status.${clip.status}`
              : "mine.status.pending";
            return (
              <li
                key={clip.id}
                data-testid="my-clip-row"
                data-clip-status={clip.status}
                className="rounded-2 border border-border bg-surface p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    data-testid="my-clip-status"
                    className={`rounded-full px-2 py-1 text-xs font-medium ${
                      live ? "bg-success/15 text-success" : "bg-bg-2 text-text"
                    }`}
                  >
                    {t(statusKey)}
                  </span>
                  {clip.duration_s ? (
                    <span className="text-xs text-muted">
                      {t("mine.durationSeconds", { seconds: clip.duration_s })}
                    </span>
                  ) : null}
                </div>
                {clip.caption ? <p className="mt-2 text-sm text-text">{clip.caption}</p> : null}
                {clip.rejection_reason ? (
                  <p data-testid="my-clip-rejection" className="mt-2 text-sm text-danger">
                    {t("mine.rejection", { reason: clip.rejection_reason })}
                  </p>
                ) : null}
                {canWithdraw ? (
                  <button
                    type="button"
                    data-testid="my-clip-withdraw"
                    disabled={busyId === clip.id}
                    onClick={() => {
                      if (window.confirm(t("mine.withdrawConfirm"))) {
                        void withdraw(clip.id);
                      }
                    }}
                    className="tap mt-3 min-h-11 rounded-full border border-border bg-bg-2 px-4 py-2 text-sm text-text disabled:opacity-50"
                  >
                    {busyId === clip.id ? t("mine.withdrawing") : t("mine.withdraw")}
                  </button>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
