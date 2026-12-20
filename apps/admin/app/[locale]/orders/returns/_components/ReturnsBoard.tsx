"use client";

import { formatLusakaDateTime } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";
import { useAdminPermissions } from "../../../../../lib/roles-api";
import { ordersApi } from "../../_components/api";
import { shortOrderRef } from "../../_components/OrderSearch";

type Row = {
  id: string;
  status: string;
  lane: number;
  order_id: string | null;
  item_title: string | null;
  created_at: string;
};

export function ReturnsBoard({ locale }: { locale: string }) {
  const t = useTranslations("admin.boards.views.returnsInProgress");
  const grants = useAdminPermissions();
  // Order details need finance or logistics; support-only operators see a plain reference.
  const canOpenOrder =
    grants !== null &&
    (grants.unrestricted ||
      ["finance.read", "finance.operate", "logistics.manage"].some((p) =>
        grants.permissions.includes(p),
      ));
  const [items, setItems] = useState<Row[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const payload = await ordersApi.request<{ items: Row[] }>("/admin/boards/returns");
      setItems(payload.items ?? []);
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
  if (items.length === 0) return <EmptyState title={t("empty")} />;

  return (
    <ul
      className="divide-y divide-border rounded-lg border border-border bg-surface"
      data-testid="returns-board"
    >
      {items.map((row) => (
        <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-medium capitalize">{row.status}</p>
            <p className="text-xs text-muted">{row.item_title ?? row.id.slice(0, 8)}</p>
            <p className="text-xs text-muted">{t("lane", { lane: row.lane })}</p>
          </div>
          <div className="flex flex-col items-end gap-1 text-xs text-muted">
            <span>{formatLusakaDateTime(new Date(row.created_at), locale)}</span>
            {row.order_id && !canOpenOrder ? (
              <span>{shortOrderRef(row.order_id)}</span>
            ) : null}
            {row.order_id && canOpenOrder ? (
              <Link
                href={`/${locale}/orders/${row.order_id}`}
                className="text-sm font-medium text-primary hover:underline"
              >
                {t("openOrder")} {shortOrderRef(row.order_id)}
              </Link>
            ) : null}
          </div>
        </li>
      ))}
    </ul>
  );
}
