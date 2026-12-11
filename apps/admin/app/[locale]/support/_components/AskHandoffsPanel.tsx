"use client";

import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { type AskHandoff, supportApi } from "./api";

type AskHandoffsPanelProps = {
  onLookupCustomer: (customerId: string) => void;
};

export function AskHandoffsPanel({ onLookupCustomer }: AskHandoffsPanelProps) {
  const t = useTranslations("admin.support.handoffs");
  const [items, setItems] = useState<AskHandoff[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await supportApi.request<{ items: AskHandoff[] }>("/admin/support/handoffs");
      setItems(data.items);
    } catch {
      setError(t("loadError"));
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const copyDraft = async (handoff: AskHandoff) => {
    try {
      await navigator.clipboard.writeText(handoff.agent_draft_en);
      setCopiedId(handoff.id);
      window.setTimeout(() => setCopiedId((current) => (current === handoff.id ? null : current)), 2000);
    } catch {
      // clipboard may be unavailable; agent can still select manually
    }
  };

  return (
    <section className="space-y-3 rounded-lg border border-border p-4" aria-labelledby="ask-handoffs-title">
      <div>
        <h2 id="ask-handoffs-title" className="text-base font-semibold text-text">
          {t("title")}
        </h2>
        <p className="text-sm text-muted">{t("subtitle")}</p>
      </div>

      {error ? <p className="text-sm text-danger">{error}</p> : null}

      {loading ? (
        <div className="space-y-2" data-testid="ask-handoffs-loading" aria-busy="true">
          <Skeleton height="5rem" />
          <Skeleton height="5rem" />
        </div>
      ) : null}

      {!loading && items.length === 0 ? (
        <EmptyState data-testid="ask-handoffs-empty" title={t("empty")} />
      ) : null}

      {!loading && items.length > 0 ? (
        <ul className="space-y-3" data-testid="ask-handoffs-list">
          {items.map((handoff) => (
            <li key={handoff.id} className="space-y-2 rounded-md border border-border p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-muted">
                  {t("customer")}: {handoff.customer_id.slice(0, 8)}…
                </span>
                {handoff.order_id ? (
                  <span className="text-muted">
                    {t("order")}: {handoff.order_id.slice(0, 8)}…
                  </span>
                ) : null}
              </div>
              <p>
                <span className="font-medium text-text">{t("customerMessage")}: </span>
                {handoff.query}
              </p>
              <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded bg-surface-2 p-2 text-xs text-text">
                {handoff.agent_draft_en}
              </pre>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  className="inline-flex min-h-10 items-center rounded-md border border-border px-3"
                  onClick={() => void copyDraft(handoff)}
                >
                  {copiedId === handoff.id ? t("copied") : t("copyDraft")}
                </button>
                <button
                  type="button"
                  className="inline-flex min-h-10 items-center rounded-md bg-primary px-3 text-[var(--primary-btn-fg)]"
                  onClick={() => onLookupCustomer(handoff.customer_id)}
                >
                  {t("lookupCustomer")}
                </button>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}