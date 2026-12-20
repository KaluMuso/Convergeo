"use client";

import { formatLusakaDateTime } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { rolesApi } from "../../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";

type Row = {
  id: string;
  category: string | null;
  status: string;
  quote_count: number;
  preferred_date: string | null;
  created_at: string;
};

export function OpenRequestsBoard({ locale }: { locale: string }) {
  const t = useTranslations("admin.boards.views.serviceRequests");
  const [items, setItems] = useState<Row[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const payload = await rolesApi.request<{ items: Row[] }>("/admin/boards/service-requests");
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
      data-testid="open-requests-board"
    >
      {items.map((row) => (
        <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-medium capitalize">{row.status}</p>
            <p className="text-xs text-muted">{row.category ?? "—"}</p>
            {row.preferred_date ? <p className="text-xs text-muted">{row.preferred_date}</p> : null}
          </div>
          <div className="text-right text-xs text-muted">
            <p>{formatLusakaDateTime(new Date(row.created_at), locale)}</p>
            <p className="font-mono text-sm text-text">{t("quotes", { count: row.quote_count })}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}
