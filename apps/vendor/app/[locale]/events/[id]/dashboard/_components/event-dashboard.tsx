"use client";

import { useSession } from "@vergeo/auth/use-session";
import { formatK } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { VendorErrorState } from "../../../../_components/async-state";
import { Button, Spinner } from "../../../../listings/new/_lib/ui";
import { createDashboardClient, type OrganiserEventStats } from "../_lib/dashboard-client";

import { EventOpsPanel } from "./event-ops-panel";

type EventDashboardProps = {
  locale: string;
  eventId: string;
};

const CHECK_IN_POLL_MS = 15_000;

export function EventDashboard({ locale, eventId }: EventDashboardProps) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const [stats, setStats] = useState<OrganiserEventStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const dashboardClient = useMemo(() => createDashboardClient(getToken), [getToken]);

  const loadStats = useCallback(
    async ({ silent }: { silent: boolean }) => {
      if (!silent) {
        setLoading(true);
      }
      setError(null);
      try {
        const next = await dashboardClient.getEventStats(eventId);
        setStats(next);
      } catch {
        if (!silent) {
          setStats(null);
        }
        setError(t("eventDashboard.errors.loadFailed"));
      } finally {
        if (!silent) {
          setLoading(false);
        }
      }
    },
    [dashboardClient, eventId, t],
  );

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!session) {
      setLoading(false);
      return;
    }
    void loadStats({ silent: false });
  }, [loadStats, session, sessionLoading]);

  // Live-ish poll for check-in progress while the dashboard is open.
  useEffect(() => {
    if (sessionLoading || !session) {
      return;
    }
    const interval = window.setInterval(() => {
      void loadStats({ silent: true });
    }, CHECK_IN_POLL_MS);
    return () => window.clearInterval(interval);
  }, [loadStats, session, sessionLoading]);

  if (sessionLoading || loading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center">
        <Spinner label={t("eventDashboard.loading")} />
        <span className="sr-only">{t("eventDashboard.loading")}</span>
      </div>
    );
  }

  if (!session) {
    return (
      <p className="text-sm text-muted" role="status">
        {t("eventDashboard.errors.unauthorized")}
      </p>
    );
  }

  if (error && !stats) {
    return (
      <VendorErrorState
        title={error}
        retryLabel={tCommon("common.retry")}
        data-testid="event-dashboard-error-state"
        onRetry={() => void loadStats({ silent: false })}
      />
    );
  }

  return (
    <div className="flex min-w-0 max-w-full flex-col gap-4 overflow-x-clip">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-xl font-semibold">{t("eventDashboard.heading")}</h1>
        <p className="text-sm text-muted">{t("eventDashboard.subheading")}</p>
      </div>

      <Link
        href={`/${locale}/events/${eventId}/edit`}
        className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2"
      >
        {t("eventDashboard.backToEvent")}
      </Link>

      {error && stats ? (
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <p className="flex-1 rounded-md bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">
            {error}
          </p>
          <Button
            type="button"
            variant="secondary"
            className="min-h-11 w-full shrink-0 sm:w-auto"
            loadingLabel=""
            onClick={() => void loadStats({ silent: false })}
          >
            {tCommon("common.retry")}
          </Button>
        </div>
      ) : null}

      {stats?.mass_refund_flagged ? (
        <p className="rounded-md bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">
          {t("eventDashboard.massRefundFlagged")}
        </p>
      ) : null}

      {stats ? (
        <>
          <section className="rounded-lg border border-border bg-surface p-3 shadow-sm">
            <h2 className="text-sm font-semibold">{t("eventDashboard.sections.revenue")}</h2>
            <p className="text-2xl font-semibold">{formatK(stats.revenue_ngwee)}</p>
          </section>

          {stats.velocity ? (
            <section className="rounded-lg border border-border bg-surface p-3 shadow-sm">
              <h2 className="text-sm font-semibold">{t("eventDashboard.sections.velocity")}</h2>
              <dl className="mt-1 flex flex-col gap-1 text-sm">
                <div className="flex items-center justify-between">
                  <dt className="text-muted">{t("eventDashboard.labels.soldLast24h")}</dt>
                  <dd className="font-medium">{stats.velocity.sold_last_24h}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-muted">{t("eventDashboard.labels.revenueLast24h")}</dt>
                  <dd className="font-medium">{formatK(stats.velocity.revenue_last_24h_ngwee)}</dd>
                </div>
                {stats.velocity.projected_sold !== null ? (
                  <div className="flex items-center justify-between">
                    <dt className="text-muted">{t("eventDashboard.labels.projectedSold")}</dt>
                    <dd className="font-medium">{stats.velocity.projected_sold}</dd>
                  </div>
                ) : null}
              </dl>
            </section>
          ) : null}

          {stats.acquisition && stats.acquisition.length > 0 ? (
            <section className="rounded-lg border border-border bg-surface p-3 shadow-sm">
              <h2 className="text-sm font-semibold">{t("eventDashboard.sections.acquisition")}</h2>
              <ul className="mt-1 flex flex-col gap-1 text-sm">
                {stats.acquisition.map((row) => (
                  <li key={row.source} className="flex min-w-0 items-center justify-between gap-2">
                    <span className="min-w-0 truncate text-muted">
                      {row.source === "direct"
                        ? t("eventDashboard.labels.direct")
                        : t("eventDashboard.labels.affiliateSource", { code: row.source })}
                    </span>
                    <span className="font-medium">
                      {t("eventDashboard.labels.acquisitionRow", {
                        orders: row.orders,
                        revenue: formatK(row.revenue_ngwee),
                      })}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          <section className="rounded-lg border border-border bg-surface p-3 shadow-sm">
            <h2 className="text-sm font-semibold">{t("eventDashboard.sections.checkIn")}</h2>
            <p className="text-sm text-muted">
              {t("eventDashboard.checkInProgress", {
                checkedIn: stats.check_in.checked_in,
                issued: stats.check_in.issued,
              })}
            </p>
            <Link
              href={`/${locale}/events/${eventId}/roster`}
              className="mt-2 inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2"
            >
              {t("eventDashboard.viewRoster")}
            </Link>
          </section>

          <section className="rounded-lg border border-border bg-surface p-3 shadow-sm">
            <h2 className="text-sm font-semibold">{t("eventDashboard.sections.escrow")}</h2>
            <dl className="mt-1 flex flex-col gap-1 text-sm">
              <div className="flex items-center justify-between">
                <dt className="text-muted">{t("eventDashboard.labels.pending")}</dt>
                <dd className="font-medium">{formatK(stats.escrow.pending_ngwee)}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-muted">{t("eventDashboard.labels.released")}</dt>
                <dd className="font-medium">{formatK(stats.escrow.released_ngwee)}</dd>
              </div>
            </dl>
          </section>

          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">{t("eventDashboard.sections.salesByType")}</h2>
            {stats.sales_by_type.length === 0 ? (
              <p className="text-sm text-muted">{t("eventDashboard.empty")}</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {stats.sales_by_type.map((row) => (
                  <li
                    key={row.ticket_type_id}
                    className="rounded-lg border border-border bg-surface p-3 shadow-sm"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="font-medium">{row.name}</p>
                      <p className="font-medium">{formatK(row.revenue_ngwee)}</p>
                    </div>
                    <p className="text-xs text-muted">
                      {t("eventDashboard.labels.soldCheckedIn", {
                        sold: row.sold,
                        checkedIn: row.checked_in,
                      })}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      ) : null}

      <EventOpsPanel eventId={eventId} getToken={getToken} locale={locale} />
    </div>
  );
}
