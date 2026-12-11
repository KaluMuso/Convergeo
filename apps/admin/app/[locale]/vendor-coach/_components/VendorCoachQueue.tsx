"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";
import { EmptyBlock, LoadingBlock } from "../../_components/StateBlocks";

import { coachApi, DRAFT_FILTERS, type CoachDraft, type DraftDecision, type DraftStatus } from "./api";

export function VendorCoachQueue() {
  const t = useTranslations("admin.vendorCoach");
  const [status, setStatus] = useState<DraftStatus>("pending_review");
  const [items, setItems] = useState<CoachDraft[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setItems(
        await coachApi.request<CoachDraft[]>(`/admin/vendor-coach/drafts?status=${status}`),
      );
    } catch (err) {
      const failure = resolveQueueLoadFailure(err);
      setPermissionDenied(failure.permissionDenied);
      setError(t("errors.load"));
    } finally {
      setLoading(false);
    }
  }, [status, t]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-3">
      <p className="text-sm text-text-2">{t("draftHint")}</p>
      <label className="flex items-center gap-2 text-sm text-text-2">
        {t("filterLabel")}
        <select
          className="min-h-11 rounded-md border border-border bg-surface px-2 text-sm text-text"
          value={status}
          onChange={(event) => setStatus(event.target.value as DraftStatus)}
        >
          {DRAFT_FILTERS.map((value) => (
            <option key={value} value={value}>
              {t(`status.${value}`)}
            </option>
          ))}
        </select>
      </label>
      {loading ? (
        <LoadingBlock label={t("loading")} />
      ) : error ? (
        <AdminLoadFailure
          permissionDenied={permissionDenied}
          message={error}
          retryLabel={t("retry")}
          onRetry={() => void load()}
        />
      ) : items.length === 0 ? (
        <EmptyBlock title={t("empty")} />
      ) : (
        <ul className="m-0 list-none divide-y divide-border rounded-md border border-border bg-surface p-0">
          {items.map((item) => (
            <DraftRow key={item.id} item={item} onDone={() => void load()} />
          ))}
        </ul>
      )}
    </div>
  );
}

function DraftRow({ item, onDone }: { item: CoachDraft; onDone: () => void }) {
  const t = useTranslations("admin.vendorCoach");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function decide(decision: DraftDecision) {
    setBusy(true);
    setMessage(null);
    try {
      await coachApi.request(`/admin/vendor-coach/drafts/${item.id}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision }),
      });
      setMessage(t(decision === "approve" ? "approved" : "rejected"));
      onDone();
    } catch {
      setMessage(t("errors.action"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="space-y-2 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="m-0 text-base font-medium text-text">
          {item.vendor_name || item.vendor_id} · {item.period_key}
        </h3>
        <span className="text-xs text-text-2">{item.status}</span>
      </div>
      <p className="m-0 text-sm font-medium text-text">{item.subject}</p>
      <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-md bg-surface-2 p-3 text-sm text-text">
        {item.body_text}
      </pre>
      {item.status === "pending_review" ? (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            className="min-h-11 rounded-md bg-primary px-4 text-sm text-primary-fg"
            onClick={() => void decide("approve")}
          >
            {t("approve")}
          </button>
          <button
            type="button"
            disabled={busy}
            className="min-h-11 rounded-md border border-border px-4 text-sm text-text"
            onClick={() => void decide("reject")}
          >
            {t("reject")}
          </button>
        </div>
      ) : null}
      {message ? <p className="m-0 text-sm text-text-2">{message}</p> : null}
    </li>
  );
}