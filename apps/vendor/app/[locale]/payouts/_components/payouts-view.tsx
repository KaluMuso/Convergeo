"use client";

import { useSession } from "@vergeo/auth/use-session";
import { formatK } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { VendorErrorState } from "../../_components/async-state";
import { ListSkeleton } from "../../_components/vendor-skeletons";
import { Badge, Button } from "../../listings/new/_lib/ui";
import { payoutHoldNoticeBody } from "../_lib/payout-hold-notice";
import { createPayoutsClient } from "../_lib/payouts-client";

import type { PayoutBalances, PayoutHistoryItem } from "../_lib/payouts-client";

type PayoutsViewProps = {
  locale: string;
};

function currentMonthValue(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  return `${now.getFullYear()}-${month}`;
}

function isoDayValue(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

function defaultOrdersPayoutsRange(): { from: string; to: string } {
  const to = new Date();
  const from = new Date(to);
  from.setDate(from.getDate() - 29);
  return { from: isoDayValue(from), to: isoDayValue(to) };
}

function statusVariant(status: string) {
  if (status === "paid") {
    return "free";
  }
  if (status === "failed") {
    return "sold_out";
  }
  if (status === "processing") {
    return "selling_fast";
  }
  return "public";
}

function statusLabel(status: string, t: ReturnType<typeof useTranslations<"vendor">>): string {
  if (status === "paid") {
    return t("payouts.history.status.paid");
  }
  if (status === "failed") {
    return t("payouts.history.status.failed");
  }
  if (status === "processing") {
    return t("payouts.history.status.processing");
  }
  return t("payouts.history.status.pending");
}

/**
 * Always shows the ledger balances and history, even while the platform payout
 * switch is off (the API sets `payouts_paused` and the notice below explains it).
 * Display only: nothing on this screen moves money.
 */
export function PayoutsView({ locale }: PayoutsViewProps) {
  return <LivePayoutsView locale={locale} />;
}

function LivePayoutsView({ locale }: { locale: string }) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const [reloadKey, setReloadKey] = useState(0);
  const [balances, setBalances] = useState<PayoutBalances | null>(null);
  const [history, setHistory] = useState<PayoutHistoryItem[]>([]);
  const [month, setMonth] = useState(currentMonthValue);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [exportRange, setExportRange] = useState(defaultOrdersPayoutsRange);
  const [exportingOrdersPayouts, setExportingOrdersPayouts] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const payoutsClient = useMemo(() => createPayoutsClient(getToken), [getToken]);

  const load = useCallback(async () => {
    setError(null);
    const [balanceResult, historyResult] = await Promise.all([
      payoutsClient.getBalances(),
      payoutsClient.getHistory(),
    ]);
    setBalances(balanceResult);
    setHistory(historyResult.items);
  }, [payoutsClient]);

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!session) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    void load()
      .catch(() => {
        if (!cancelled) {
          setError(t("payouts.errors.loadFailed"));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [load, session, sessionLoading, t, reloadKey]);

  const handleOrdersPayoutsExport = async () => {
    setExportingOrdersPayouts(true);
    setError(null);
    try {
      const { blob, filename } = await payoutsClient.downloadOrdersPayoutsCsv(
        exportRange.from,
        exportRange.to,
      );
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch {
      setError(t("payouts.exportOrdersPayouts.errors.downloadFailed"));
    } finally {
      setExportingOrdersPayouts(false);
    }
  };

  const handleDownload = async () => {
    setDownloading(true);
    setError(null);
    try {
      const blob = await payoutsClient.downloadStatement(month);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `payout-statement-${month}.csv`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch {
      setError(t("payouts.errors.statementFailed"));
    } finally {
      setDownloading(false);
    }
  };

  if (loading) {
    return <ListSkeleton label={t("payouts.loading")} />;
  }

  if (error && !balances) {
    return (
      <VendorErrorState
        title={error}
        body={t("payouts.errors.retryHint")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => {
          setLoading(true);
          setReloadKey((value) => value + 1);
        }}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-col gap-1">
        <p className="text-sm text-text-2">{t("payouts.eyebrow")}</p>
        <h1 className="font-display text-2xl font-semibold">{t("payouts.title")}</h1>
        <p className="text-sm text-text-2">{t("payouts.intro")}</p>
        <p className="text-sm text-text-2" data-testid="payouts-fee-note">
          {t("payouts.feeNote")}
        </p>
      </header>

      {balances?.payouts_paused ? (
        <div
          className="rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm text-text"
          role="status"
          data-testid="payouts-paused-notice"
        >
          <p className="font-medium">{t("payouts.paused.noticeTitle")}</p>
          <p className="mt-1">{t("payouts.paused.noticeBody")}</p>
        </div>
      ) : null}

      {balances?.payout_msisdn ? (
        <p className="text-sm text-text-2" data-testid="payout-saved-number">
          {t("payouts.savedNumber", { last4: balances.payout_msisdn.slice(-4) })}
        </p>
      ) : null}

      {balances?.payouts_blocked ? (
        <div
          className="rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm text-text"
          role="status"
          data-testid="payout-hold-notice"
        >
          <p className="font-medium">{t("payouts.hold.noticeTitle")}</p>
          <p className="mt-1" data-testid="payout-hold-notice-body">
            {payoutHoldNoticeBody(t, balances.payout_hold_until, locale)}
          </p>
        </div>
      ) : null}

      {error ? (
        <p className="rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm text-danger">
          {error}
        </p>
      ) : null}

      {balances ? (
        <section className="grid gap-3 rounded-xl border border-border bg-surface p-4">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-text-3">
            {t("payouts.balances.heading")}
          </h2>
          <div className="grid gap-3">
            <div className="flex items-center justify-between gap-3" data-testid="payouts-earned">
              <span className="text-sm">{t("payouts.balances.earned")}</span>
              <span className="font-mono text-base font-semibold">
                {formatK(
                  balances.escrow_held_ngwee +
                    balances.released_available_ngwee +
                    (balances.reserved_ngwee ?? 0) +
                    balances.paid_out_ngwee,
                )}
              </span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm">{t("payouts.balances.escrowHeld")}</span>
              <span className="font-mono text-base font-semibold">
                {formatK(balances.escrow_held_ngwee)}
              </span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm">{t("payouts.balances.released")}</span>
              <span className="font-mono text-base font-semibold">
                {formatK(balances.released_available_ngwee)}
              </span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm">{t("payouts.balances.paidOut")}</span>
              <span className="font-mono text-base font-semibold">
                {formatK(balances.paid_out_ngwee)}
              </span>
            </div>
          </div>
          <p className="text-xs text-text-3">{t("payouts.balances.ledgerNote")}</p>
        </section>
      ) : null}

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-text-3">
            {t("payouts.history.heading")}
          </h2>
          <Link
            className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            href={`/${locale}/payouts/method`}
          >
            {t("payouts.method.link")}
          </Link>
        </div>
        {history.length === 0 ? (
          <p className="text-sm text-text-2">{t("payouts.history.empty")}</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {history.map((item) => (
              <li
                key={item.id}
                className="flex items-center justify-between gap-3 rounded-lg border border-border p-3"
              >
                <div className="min-w-0">
                  <p className="font-mono text-sm font-semibold">{formatK(item.amount_ngwee)}</p>
                  <time className="text-sm text-text" dateTime={item.created_at}>
                    {new Date(item.created_at).toLocaleDateString(locale, {
                      year: "numeric",
                      month: "short",
                      day: "numeric",
                    })}
                  </time>
                  <p className="truncate text-xs text-text-3">{item.lenco_reference}</p>
                </div>
                <Badge label={statusLabel(item.status, t)} variant={statusVariant(item.status)} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="flex flex-col gap-3 rounded-xl border border-border bg-surface p-4">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-text-3">
          {t("payouts.statement.heading")}
        </h2>
        <label className="flex flex-col gap-1 text-sm">
          <span>{t("payouts.statement.monthLabel")}</span>
          <input
            className="min-h-11 rounded-md border border-border bg-surface px-3"
            type="month"
            value={month}
            onChange={(event) => setMonth(event.target.value)}
          />
        </label>
        <Button
          disabled={downloading}
          loading={downloading}
          loadingLabel={t("payouts.statement.downloading")}
          onClick={() => void handleDownload()}
          type="button"
        >
          {t("payouts.statement.downloadCsv")}
        </Button>
        <p className="text-xs text-text-3">{t("payouts.statement.pdfStub")}</p>
      </section>

      <section
        className="flex flex-col gap-3 rounded-xl border border-border bg-surface p-4"
        data-testid="payouts-orders-export"
      >
        <h2 className="text-sm font-semibold uppercase tracking-wide text-text-3">
          {t("payouts.exportOrdersPayouts.heading")}
        </h2>
        <p className="text-xs text-text-3">{t("payouts.exportOrdersPayouts.hint")}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-sm">
            <span>{t("payouts.exportOrdersPayouts.fromLabel")}</span>
            <input
              className="min-h-11 rounded-md border border-border bg-surface px-3"
              type="date"
              value={exportRange.from}
              max={exportRange.to}
              onChange={(event) =>
                setExportRange((current) => ({ ...current, from: event.target.value }))
              }
            />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span>{t("payouts.exportOrdersPayouts.toLabel")}</span>
            <input
              className="min-h-11 rounded-md border border-border bg-surface px-3"
              type="date"
              value={exportRange.to}
              min={exportRange.from}
              max={isoDayValue(new Date())}
              onChange={(event) =>
                setExportRange((current) => ({ ...current, to: event.target.value }))
              }
            />
          </label>
        </div>
        <Button
          disabled={exportingOrdersPayouts}
          loading={exportingOrdersPayouts}
          loadingLabel={t("payouts.exportOrdersPayouts.downloading")}
          onClick={() => void handleOrdersPayoutsExport()}
          type="button"
        >
          {t("payouts.exportOrdersPayouts.downloadCsv")}
        </Button>
      </section>
    </div>
  );
}
