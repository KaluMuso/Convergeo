"use client";

import { formatK, formatLusakaDateTime } from "@vergeo/i18n";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { classifyAdminRequestError } from "../../_components/admin-request";
import { AdminLoadFailure } from "../../_components/AdminLoadFailure";

import { ordersApi } from "./api";
import { shortOrderRef } from "./OrderSearch";

type Row = {
  order_id: string;
  order_status: string;
  total_ngwee: number;
  vendor_display_name: string;
  placed_at: string;
};

type Props = { locale: string };

/**
 * Cash delivery orders that cannot be sent until an admin calls the customer.
 * Hidden when nothing is waiting or the admin may not confirm calls; a load error is shown.
 */
export function CodConfirmCallsPanel({ locale }: Props) {
  const t = useTranslations("admin.orders.codConfirmCalls");
  const [items, setItems] = useState<Row[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const payload = await ordersApi.request<{ items: Row[]; has_more?: boolean }>(
        "/admin/boards/cod-confirm-calls",
      );
      setItems(payload.items ?? []);
      setHasMore(payload.has_more === true);
    } catch (err) {
      const classified = classifyAdminRequestError(err);
      setPermissionDenied(classified.kind === "permission");
      setError(t("error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) return <Skeleton height="4rem" />;
  // An admin who cannot confirm calls has no use for this list: show nothing, not a warning.
  if (permissionDenied) return null;
  if (error) {
    return (
      <AdminLoadFailure
        permissionDenied={false}
        message={error}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }
  if (items.length === 0) return null;

  return (
    <section
      className="space-y-3 rounded-lg border border-warning/40 bg-warning/5 p-4"
      data-testid="cod-confirm-calls"
      aria-label={t("title", { count: items.length })}
    >
      <div className="space-y-1">
        <h2 className="text-base font-semibold">{t("title", { count: items.length })}</h2>
        <p className="text-sm text-muted">{t("intro")}</p>
      </div>
      {hasMore ? (
        <p role="status" className="text-sm" data-testid="cod-confirm-calls-has-more">
          {t("hasMore", { count: items.length })}
        </p>
      ) : null}
      <ul className="divide-y divide-border rounded-md border border-border bg-surface">
        {items.map((row) => (
          <li key={row.order_id} className="flex flex-wrap items-center justify-between gap-3 p-3">
            <div className="min-w-0 space-y-1">
              <p className="font-mono text-sm font-medium">{shortOrderRef(row.order_id)}</p>
              <p className="text-xs text-muted">{row.vendor_display_name}</p>
              <p className="text-xs text-muted">
                {t("waitingSince", {
                  at: formatLusakaDateTime(new Date(row.placed_at), locale),
                })}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-sm text-muted">
                {formatK(row.total_ngwee, { locale })}
              </span>
              <Link
                href={`/${locale}/orders/${row.order_id}`}
                className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 text-sm font-medium text-[var(--primary-btn-fg)]"
              >
                {t("openOrder")}
              </Link>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
