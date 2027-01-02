"use client";

import { formatLusakaDateTimeWithYear } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { rolesApi } from "../../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";

type Row = {
  id: string;
  template: string | null;
  status: string;
  attempts: number;
  next_retry_at: string | null;
  created_at: string;
  destination_masked: string | null;
};

export function WhatsAppOutboxBoard({ locale }: { locale: string }) {
  const t = useTranslations("admin.boards.views.whatsappOutbox");
  const [items, setItems] = useState<Row[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const payload = await rolesApi.request<{ items: Row[] }>("/admin/boards/whatsapp-outbox");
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
      data-testid="whatsapp-outbox-board"
    >
      {items.map((row) => (
        <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
          <div className="min-w-0 space-y-1">
            <p className="font-mono text-xs text-muted">{row.template ?? "—"}</p>
            <p className="capitalize">{row.status}</p>
            {row.destination_masked ? (
              <p className="text-xs text-muted">
                {t("destination", { masked: row.destination_masked })}
              </p>
            ) : null}
          </div>
          <div className="text-right text-xs text-muted">
            <p className="break-words [overflow-wrap:anywhere]">
              {formatLusakaDateTimeWithYear(new Date(row.created_at), locale)}
            </p>
            <p>{t("attempts", { count: row.attempts })}</p>
            {row.next_retry_at ? (
              <p>
                {t("nextRetry", {
                  at: formatLusakaDateTimeWithYear(new Date(row.next_retry_at), locale),
                })}
              </p>
            ) : null}
          </div>
        </li>
      ))}
    </ul>
  );
}
