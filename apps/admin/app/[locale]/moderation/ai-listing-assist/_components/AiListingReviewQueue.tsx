"use client";

import { notify } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../../_components/queue-load-failure";
import { flagsApi } from "../../flags/_components/api";

type ReviewFlag = {
  id: string;
  flag_kind: string;
  summary: string;
  listing_id: string | null;
  product_id: string | null;
  created_at: string;
};

export function AiListingReviewQueue() {
  const t = useTranslations("admin.aiListingAssist.queue");
  const [items, setItems] = useState<ReviewFlag[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const data = await flagsApi.request<ReviewFlag[]>("/admin/ai-listing-assist/review-flags");
      setItems(data);
    } catch (err) {
      const failure = resolveQueueLoadFailure(err);
      setPermissionDenied(failure.permissionDenied);
      setError(t(failure.messageKey));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const dismiss = async (id: string) => {
    await flagsApi.request(`/admin/ai-listing-assist/review-flags/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status: "dismissed" }),
    });
    notify.success(t("dismissed"));
    await load();
  };

  if (loading) {
    return <p className="text-sm text-muted-foreground">{t("loading")}</p>;
  }

  if (error) {
    return (
      <AdminLoadFailure message={error} permissionDenied={permissionDenied} onRetry={() => load()} />
    );
  }

  if (items.length === 0) {
    return <p className="text-sm text-muted-foreground">{t("empty")}</p>;
  }

  return (
    <ul className="divide-y divide-border rounded-lg border border-border">
      {items.map((item) => (
        <li key={item.id} className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="font-medium text-foreground">{item.summary}</p>
            <p className="text-xs text-muted-foreground">
              {t("kind", { kind: item.flag_kind })}
              {item.listing_id ? ` · ${item.listing_id}` : null}
            </p>
          </div>
          <button
            type="button"
            className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-muted"
            onClick={() => void dismiss(item.id)}
          >
            {t("dismiss")}
          </button>
        </li>
      ))}
    </ul>
  );
}