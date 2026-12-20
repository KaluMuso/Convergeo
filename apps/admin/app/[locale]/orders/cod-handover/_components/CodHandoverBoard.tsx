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

type Row = {
  order_id: string;
  dispatch_id: string;
  dispatch_status: string;
  cod_amount_ngwee: number;
  order_status: string;
  vendor_display_name: string;
  requested_at: string;
};

const KNOWN_STATUSES = new Set(["requested", "accepted", "picked_up"]);

type CodHandoverBoardProps = { locale: string };

export function CodHandoverBoard({ locale }: CodHandoverBoardProps) {
  const t = useTranslations("admin.boards.views.codHandover");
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
      const payload = await ordersApi.request<{
        items: Row[];
        has_more?: boolean;
      }>("/admin/boards/cod-handover");
      setItems(payload.items ?? []);
      setHasMore(payload.has_more === true);
    } catch (err) {
      const classified = classifyAdminRequestError(err);
      setPermissionDenied(classified.kind === "permission");
      setError(classified.kind === "permission" ? t("permissionDenied") : t("error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return <Skeleton height="8rem" />;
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
  if (items.length === 0) {
    return <EmptyState title={t("empty")} />;
  }

  return (
    <div className="space-y-3">
      {hasMore ? (
        <p
          role="status"
          className="rounded-lg border border-border bg-surface p-3 text-sm"
          data-testid="cod-handover-has-more"
        >
          {t("hasMore", { count: items.length })}
        </p>
      ) : null}
      <ul
        className="divide-y divide-border rounded-lg border border-border bg-surface"
        data-testid="cod-handover-board"
      >
        {items.map((row) => (
          <li
            key={row.dispatch_id}
            className="flex flex-wrap items-center justify-between gap-3 p-4"
          >
            <div className="min-w-0 space-y-1">
              <p className="font-mono text-sm font-medium">{shortOrderRef(row.order_id)}</p>
              <p className="text-xs text-muted">{row.vendor_display_name}</p>
              <p className="text-xs text-muted">
                {formatLusakaDateTime(new Date(row.requested_at), locale)}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <StatusChip
                label={
                  KNOWN_STATUSES.has(row.dispatch_status)
                    ? t(`statuses.${row.dispatch_status}`)
                    : row.dispatch_status
                }
                tone={orderStatusTone(row.dispatch_status)}
              />
              <span className="text-sm text-muted">
                {row.cod_amount_ngwee > 0
                  ? t("codAmount", {
                      amount: formatK(row.cod_amount_ngwee, { locale }),
                    })
                  : t("paidAtDoor")}
              </span>
              <Link
                href={`/${locale}/orders/${row.order_id}`}
                className="text-sm font-medium text-primary hover:underline"
              >
                {t("openOrder")}
              </Link>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
