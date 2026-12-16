"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";

import { adminCustomerClipsApi, type CustomerClipQueueItem } from "./customer-clip-api";

export function CustomerClipQueue({ locale }: { locale: string }) {
  const t = useTranslations("admin.clips.customer.queue");
  const tRoot = useTranslations("admin.clips");
  const [items, setItems] = useState<CustomerClipQueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const result = await adminCustomerClipsApi.queue("pending");
      setItems(result.items);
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

  if (loading) {
    return (
      <p className="text-sm text-muted" data-testid="admin-customer-clips-loading">
        {tRoot("loading")}
      </p>
    );
  }

  if (error) {
    return (
      <AdminLoadFailure
        permissionDenied={permissionDenied}
        message={error}
        retryLabel={tRoot("error.retry")}
        onRetry={() => void load()}
      />
    );
  }

  if (items.length === 0) {
    return (
      <div
        data-testid="admin-customer-clips-empty"
        className="rounded-lg border border-dashed border-border p-6 text-center"
      >
        <p className="font-medium text-text">{t("empty.title")}</p>
        <p className="mt-1 text-sm text-muted">{t("empty.body")}</p>
      </div>
    );
  }

  return (
    <ul className="flex flex-col gap-3" data-testid="admin-customer-clips-queue">
      {items.map((item) => (
        <li
          key={item.clip_id}
          data-testid="admin-customer-clip-row"
          data-sla-breached={item.sla_breached ? "true" : "false"}
          className="flex flex-col gap-2 rounded-2 border border-border bg-surface p-3"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-text">
              {t("author")}: {item.author_label ?? item.user_id}
            </span>
            <span
              data-testid="admin-customer-clip-age"
              className={`rounded-full px-2 py-1 text-xs ${
                item.sla_breached ? "bg-danger/15 text-danger" : "bg-bg-2 text-muted"
              }`}
            >
              {item.sla_breached
                ? t("slaBreached")
                : t("age", { hours: Math.round(item.age_hours) })}
            </span>
            <span className="rounded-full bg-bg-2 px-2 py-1 text-xs text-muted">
              {t("strikes", { count: item.strike_count })}
            </span>
            {!item.media_ready ? (
              <span
                data-testid="admin-customer-clip-media-warning"
                className="rounded-full bg-warning/15 px-2 py-1 text-xs text-warning"
              >
                {t("mediaNotReady")}
              </span>
            ) : null}
          </div>

          {item.caption ? <p className="text-sm text-text">{item.caption}</p> : null}

          <Link
            href={`/${locale}/clips/customer/${item.clip_id}`}
            className="tap inline-flex min-h-11 w-fit items-center rounded-full bg-primary px-4 py-2 text-sm font-medium text-[var(--primary-btn-fg)]"
            data-testid="admin-customer-clip-open"
          >
            {t("open")}
          </Link>
        </li>
      ))}
    </ul>
  );
}
