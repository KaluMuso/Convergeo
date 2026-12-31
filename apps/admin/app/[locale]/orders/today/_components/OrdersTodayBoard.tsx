"use client";

import { formatK, formatLusakaDateTime } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import { orderStatusTone, StatusChip } from "@vergeo/ui/src/status-chip";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";
import { ordersApi } from "../../_components/api";
import { shortOrderRef } from "../../_components/OrderSearch";

const STATUS_KEYS = [
  "placed",
  "confirmed",
  "processing",
  "ready",
  "shipped",
  "delivered",
  "completed",
  "cancelled",
] as const;

type OrdersByStatus = Record<(typeof STATUS_KEYS)[number], number>;

type BoardPayload = {
  day: string;
  by_status: OrdersByStatus;
  orders: Array<{
    id: string;
    status: string;
    total_ngwee: number;
    vendor_display_name: string;
    created_at: string;
  }>;
};

type OrdersTodayBoardProps = {
  locale: string;
};

export function OrdersTodayBoard({ locale }: OrdersTodayBoardProps) {
  const t = useTranslations("admin.boards.views.ordersToday");
  const [data, setData] = useState<BoardPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const payload = await ordersApi.request<BoardPayload>("/admin/boards/orders-today");
      setData(payload);
    } catch (err) {
      const classified = classifyAdminRequestError(err);
      setPermissionDenied(classified.kind === "permission");
      setError(classified.kind === "permission" ? t("permissionDenied") : t("error"));
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <div className="space-y-4" data-testid="orders-today-loading" aria-busy="true">
        <p className="sr-only">{t("loading")}</p>
        <Skeleton height="6rem" />
        <Skeleton height="12rem" />
      </div>
    );
  }

  if (error) {
    return (
      <AdminLoadFailure
        permissionDenied={permissionDenied}
        message={error}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }

  if (!data) {
    return (
      <AdminLoadFailure
        permissionDenied={permissionDenied}
        message={error ?? t("unavailable")}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }

  const totalToday = STATUS_KEYS.reduce((sum, key) => sum + (data.by_status[key] ?? 0), 0);

  return (
    <div className="space-y-6" data-testid="orders-today-board">
      <p className="text-sm text-muted">{t("dayLabel", { day: data.day })}</p>

      <section aria-labelledby="orders-today-status-heading" className="space-y-2">
        <h2 id="orders-today-status-heading" className="text-sm font-semibold text-text">
          {t("statusHeading")}
        </h2>
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {STATUS_KEYS.map((status) => (
            <li
              key={status}
              className="flex items-center justify-between rounded-md border border-border bg-surface px-3 py-2 text-sm"
            >
              <span className="text-muted">{t(`statuses.${status}`)}</span>
              <span className="font-mono font-medium">{data.by_status[status] ?? 0}</span>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="orders-today-list-heading" className="space-y-3">
        <h2 id="orders-today-list-heading" className="text-sm font-semibold text-text">
          {t("listHeading")}
        </h2>
        {totalToday === 0 ? (
          <EmptyState title={t("empty")} />
        ) : (
          <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
            {data.orders.map((order) => (
              <li key={order.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div className="min-w-0 space-y-1">
                  <p className="font-mono text-sm font-medium text-text">
                    {shortOrderRef(order.id)}
                  </p>
                  <p className="truncate text-xs text-muted">{order.vendor_display_name}</p>
                  <p className="text-xs text-muted">
                    {formatLusakaDateTime(new Date(order.created_at), locale)}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusChip label={order.status} tone={orderStatusTone(order.status)} />
                  <span className="font-mono text-sm">
                    {formatK(order.total_ngwee, { locale })}
                  </span>
                  <Link
                    href={`/${locale}/orders/${order.id}`}
                    className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline"
                  >
                    {t("openOrder")}
                  </Link>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
