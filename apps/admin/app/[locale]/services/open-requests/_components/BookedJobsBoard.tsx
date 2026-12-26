"use client";

import { formatK, formatLusakaDateTime } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { rolesApi } from "../../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";

type BookedJob = {
  id: string;
  order_id: string;
  provider: string;
  category_label: string;
  stage: "unpaid" | "to_do" | "to_confirm" | "completed";
  total_ngwee: number;
  preferred_date: string | null;
  since: string;
};

export function BookedJobsBoard({ locale }: { locale: string }) {
  const t = useTranslations("admin.boards.views.bookedJobs");
  const tRequests = useTranslations("admin.boards.views.serviceRequests");
  const [items, setItems] = useState<BookedJob[] | null>(null);
  const [failure, setFailure] = useState<"permission" | "error" | null>(null);

  const load = useCallback(async () => {
    setItems(null);
    setFailure(null);
    try {
      const payload = await rolesApi.request<{ items: BookedJob[] }>("/admin/boards/booked-jobs");
      setItems(payload.items);
    } catch (err) {
      setFailure(classifyAdminRequestError(err).kind === "permission" ? "permission" : "error");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (failure) {
    return (
      <AdminLoadFailure
        permissionDenied={failure === "permission"}
        message={failure === "permission" ? tRequests("permissionDenied") : t("error")}
        retryLabel={tRequests("retry")}
        onRetry={() => void load()}
      />
    );
  }
  if (items === null) return <Skeleton height="8rem" />;
  if (items.length === 0) return <EmptyState title={t("empty")} />;

  return (
    <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
      {items.map((job) => (
        <li key={job.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-medium">{t(`stage.${job.stage}`)}</p>
            <Link
              href={`/${locale}/orders/${job.order_id}`}
              className="text-sm text-primary underline-offset-4 hover:underline"
            >
              {job.provider}
            </Link>
            <p className="text-xs text-muted">{job.category_label}</p>
            {job.preferred_date ? (
              <p className="text-xs text-muted">{t("day", { date: job.preferred_date })}</p>
            ) : null}
          </div>
          <div className="text-right text-xs text-muted">
            <p className="font-mono text-sm text-text">{formatK(job.total_ngwee)}</p>
            <p>{t("since", { date: formatLusakaDateTime(new Date(job.since), locale) })}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}
