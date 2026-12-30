"use client";

import { formatK, formatLusakaDateTime } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { useAdminPermissions } from "../../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";
import { DisputeSlaBadge } from "../../../disputes/_components/DisputeSlaBadge";
import { ordersApi } from "../../_components/api";
import { shortOrderRef } from "../../_components/OrderSearch";

import { ReturnPhotos } from "./ReturnPhotos";
import { returnStatusLabel } from "./returns-board-status";

type Row = {
  id: string;
  status: string;
  lane: number;
  order_id: string | null;
  item_title: string | null;
  item_total_ngwee: number;
  photo_count: number;
  customer_display_name: string | null;
  customer_phone: string | null;
  vendor_display_name: string | null;
  sla_badge: string | null;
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
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-sm font-medium">{returnStatusLabel(row.status, row.lane, t)}</p>
              {/* The 48 hours are for the shop's answer: no badge once nobody is waiting for it. */}
              {row.sla_badge ? <DisputeSlaBadge badge={row.sla_badge} /> : null}
            </div>
            <p className="text-sm">
              {row.item_title ?? row.id.slice(0, 8)} ·{" "}
              {t("itemTotal", { amount: formatK(row.item_total_ngwee) })}
            </p>
            <p className="text-xs text-muted">{row.lane === 1 ? t("faulty") : t("changedMind")}</p>
            <p className="text-xs text-muted">
              {t("buyer", {
                name: row.customer_display_name ?? t("noName"),
                phone: row.customer_phone ?? t("noPhone"),
              })}
            </p>
            {row.vendor_display_name ? (
              <p className="text-xs text-muted">{t("shop", { name: row.vendor_display_name })}</p>
            ) : null}
          </div>
          <div className="flex flex-col items-end gap-1 text-xs text-muted">
            <span>{formatLusakaDateTime(new Date(row.created_at), locale)}</span>
            {row.order_id && !canOpenOrder ? <span>{shortOrderRef(row.order_id)}</span> : null}
            {row.order_id && canOpenOrder ? (
              <Link
                href={`/${locale}/orders/${row.order_id}`}
                className="text-sm font-medium text-primary hover:underline"
              >
                {t("openOrder")} {shortOrderRef(row.order_id)}
              </Link>
            ) : null}
          </div>
          <ReturnPhotos returnId={row.id} count={row.photo_count} />
        </li>
      ))}
    </ul>
  );
}
