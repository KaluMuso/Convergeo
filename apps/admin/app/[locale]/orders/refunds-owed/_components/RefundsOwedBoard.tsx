"use client";

import { formatLusakaDateTime } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";
import { ordersApi } from "../../_components/api";
import { shortOrderRef } from "../../_components/OrderSearch";

type Row = {
  order_id: string;
  vendor_name: string;
  cancelled_at: string;
  due_at: string;
  hours_left: number;
  overdue: boolean;
  refund_started: boolean;
  released_to_shop?: boolean;
};

type Board = { promise_hours: number; has_more?: boolean; items: Row[] };

/** Whole hours and minutes left (or late), for example "5 h 30 min". */
function span(hours: number): { h: number; m: number } {
  const total = Math.round(Math.abs(hours) * 60);
  return { h: Math.floor(total / 60), m: total % 60 };
}

export function RefundsOwedBoard({ locale }: { locale: string }) {
  const t = useTranslations("admin.boards.views.refundsOwed");
  const [board, setBoard] = useState<Board | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      setBoard(await ordersApi.request<Board>("/admin/boards/refunds-owed"));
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

  if (loading) return <Skeleton height="8rem" />;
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
  const items = board?.items ?? [];
  if (items.length === 0) {
    return (
      <div className="space-y-3">
        <EmptyState title={t("empty")} />
        <p className="text-sm text-muted">{t("byHandNote")}</p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">{t("promise", { hours: board?.promise_hours ?? 24 })}</p>
      <p className="text-sm text-muted">{t("byHandNote")}</p>
      {board?.has_more ? (
        <p role="status" className="text-sm font-medium text-danger">
          {t("cutOff")}
        </p>
      ) : null}
      <ul
        className="divide-y divide-border rounded-lg border border-border bg-surface"
        data-testid="refunds-owed-board"
      >
        {items.map((row) => {
          const { h, m } = span(row.hours_left);
          return (
            <li
              key={row.order_id}
              className="flex flex-wrap items-center justify-between gap-3 p-4"
              data-testid="refunds-owed-row"
            >
              <div className="min-w-0 space-y-1">
                <p className="break-words text-sm font-medium">{row.vendor_name}</p>
                <p className="text-xs text-muted">
                  {t("cancelledAt", {
                    at: formatLusakaDateTime(new Date(row.cancelled_at), locale),
                  })}
                </p>
                <p className="text-xs text-muted">
                  {t("dueBy", { at: formatLusakaDateTime(new Date(row.due_at), locale) })}
                </p>
                {row.released_to_shop ? (
                  <p className="text-xs font-medium text-danger">{t("releasedToShop")}</p>
                ) : null}
                {row.refund_started ? (
                  <p className="text-xs text-muted">{t("refundStarted")}</p>
                ) : null}
              </div>
              <div className="flex flex-col items-end gap-1 text-xs">
                <span
                  className={row.overdue ? "font-semibold text-danger" : "text-muted"}
                  data-testid="refunds-owed-time"
                >
                  {row.overdue ? t("late", { h, m }) : t("left", { h, m })}
                </span>
                <Link
                  href={`/${locale}/orders/${row.order_id}`}
                  className="text-sm font-medium text-primary hover:underline"
                >
                  {t("openOrder")} {shortOrderRef(row.order_id)}
                </Link>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
