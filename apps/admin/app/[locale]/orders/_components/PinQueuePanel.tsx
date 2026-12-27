"use client";

import { ApiError } from "@vergeo/config";
import { formatLusakaDateTime } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { useAdminPermissions } from "../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../_components/admin-request";
import { AdminLoadFailure } from "../../_components/AdminLoadFailure";

import { ordersApi } from "./api";
import { shortOrderRef } from "./OrderSearch";

type Row = {
  order_id: string;
  reason: "wrong_tries_limit" | "shipped_7_days";
  admin_review_at: string | null;
  total_failed_attempts: number;
};

/** The API answers with at most this many rows and doesn't say when there are more. */
const PAGE_LIMIT = 200;

type Props = { locale: string };

/**
 * Delivery orders held because the buyer's PIN was never entered: the shop is not paid until a
 * full admin settles them. Nothing shows while delivery PINs are switched off (the list is
 * empty), or for an admin who may not settle them. A load error is always shown.
 */
export function PinQueuePanel({ locale }: Props) {
  const t = useTranslations("admin.orders.pinQueue");
  // The API refuses everyone else and writes the refusal to the audit log, so don't ask.
  const isFullAdmin = useAdminPermissions()?.unrestricted === true;
  const [rows, setRows] = useState<Row[]>([]);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      const payload = await ordersApi.request<{ orders?: Row[] }>("/admin/dispatch/pin-queue");
      setRows(payload.orders ?? []);
    } catch (err) {
      setRows([]);
      // A 404 is an API that does not have delivery PINs yet.
      const absent = err instanceof ApiError && err.status === 404;
      setFailed(!absent && classifyAdminRequestError(err).kind !== "permission");
    }
  }, []);

  useEffect(() => {
    if (isFullAdmin) void load();
  }, [isFullAdmin, load]);

  if (!isFullAdmin) return null;
  if (failed) {
    return (
      <AdminLoadFailure
        permissionDenied={false}
        message={t("error")}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }
  if (rows.length === 0) return null;

  return (
    <section
      className="space-y-3 rounded-lg border border-warning/40 bg-warning/5 p-4"
      data-testid="pin-queue"
      aria-labelledby="pin-queue-heading"
    >
      <div className="space-y-1">
        <h2 id="pin-queue-heading" className="text-base font-semibold">
          {t("title", { count: rows.length })}
        </h2>
        <p className="text-sm text-muted">{t("intro")}</p>
      </div>
      {rows.length >= PAGE_LIMIT ? (
        <p role="status" className="text-sm" data-testid="pin-queue-has-more">
          {t("hasMore", { count: rows.length })}
        </p>
      ) : null}
      <ul className="divide-y divide-border rounded-md border border-border bg-surface">
        {rows.map((row) => (
          <li key={row.order_id} className="flex flex-wrap items-center justify-between gap-3 p-3">
            <div className="min-w-0 space-y-1">
              <p className="font-mono text-sm font-medium">{shortOrderRef(row.order_id)}</p>
              <p className="text-sm">
                {row.reason === "wrong_tries_limit"
                  ? t("wrongTries", { count: row.total_failed_attempts })
                  : t("shippedSevenDays")}
              </p>
              {row.admin_review_at ? (
                <p className="text-xs text-muted">
                  {t("waitingSince", {
                    at: formatLusakaDateTime(new Date(row.admin_review_at), locale),
                  })}
                </p>
              ) : null}
            </div>
            <Link
              href={`/${locale}/orders/${row.order_id}`}
              className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 text-sm font-medium text-[var(--primary-btn-fg)]"
            >
              {t("openOrder")}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
