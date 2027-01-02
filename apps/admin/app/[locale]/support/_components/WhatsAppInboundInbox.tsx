"use client";

import { formatLusakaDateTime } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";

import { rolesApi } from "../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../_components/admin-request";
import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { EmptyBlock, LoadingBlock } from "../../_components/StateBlocks";

type Filter = "open" | "resolved";

type InboundMessage = {
  id: string;
  from_phone_masked: string;
  body: string | null;
  status: string;
  received_at: string;
};

type InboundMessageDetail = InboundMessage & {
  from_phone: string;
};

type InboxPayload = {
  inbox_enabled: boolean;
  items: InboundMessage[];
  has_more: boolean;
};

const BUTTON =
  "inline-flex min-h-11 items-center rounded-md border border-border bg-surface px-3 text-sm font-medium text-text disabled:opacity-60";
const FOCUS_RING = "focus-visible:outline-none focus-visible:shadow-focusRing";

function previewText(body: string | null, max = 140): string {
  if (!body) return "—";
  const oneLine = body.replace(/\s+/g, " ").trim();
  if (oneLine.length <= max) return oneLine;
  return `${oneLine.slice(0, max - 1)}…`;
}

function statusLabel(status: string, t: (key: string) => string): string {
  if (status === "resolved") return t("statusHandled");
  if (status === "auto_replied") return t("statusAutoReplied");
  return t("statusOpen");
}

export function WhatsAppInboundInbox({ locale }: { locale: string }) {
  const t = useTranslations("admin.support.whatsappInbox");
  const [filter, setFilter] = useState<Filter>("open");
  const [items, setItems] = useState<InboundMessage[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<InboundMessageDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [inboxEnabled, setInboxEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [marking, setMarking] = useState(false);
  const [markError, setMarkError] = useState<string | null>(null);
  /** Oldest loaded row — kept when handled messages leave the open list so load-more still works. */
  const [paginationCursor, setPaginationCursor] = useState<InboundMessage | null>(null);
  /** Bumped when the filter changes so in-flight list fetches cannot apply to the wrong tab. */
  const listGenerationRef = useRef(0);

  const selected = items.find((row) => row.id === selectedId) ?? null;

  const loadPage = useCallback(
    async (cursor: InboundMessage | null, append: boolean) => {
      const generationAtStart = listGenerationRef.current;
      if (append) setLoadingMore(true);
      else {
        setLoading(true);
        setError(null);
        setPermissionDenied(false);
      }
      try {
        const params = new URLSearchParams({
          status: filter,
          limit: "50",
        });
        if (cursor) {
          params.set("before", cursor.received_at);
          params.set("before_id", cursor.id);
        }
        const payload = await rolesApi.request<InboxPayload>(
          `/admin/support/whatsapp-inbox?${params}`,
          { cache: "no-store" },
        );
        if (generationAtStart !== listGenerationRef.current) return;
        if (!payload.inbox_enabled) {
          setInboxEnabled(false);
          setItems([]);
          setSelectedId(null);
          setDetail(null);
          setHasMore(false);
          return;
        }
        setInboxEnabled(true);
        const rows = Array.isArray(payload.items) ? payload.items : [];
        setItems((prev) => {
          const next = append ? [...prev, ...rows] : rows;
          if (rows.length > 0) {
            setPaginationCursor(rows[rows.length - 1] ?? null);
          } else if (!append) {
            setPaginationCursor(null);
          }
          return next;
        });
        setHasMore(Boolean(payload.has_more));
        if (!append) {
          setSelectedId(rows[0]?.id ?? null);
        }
      } catch (err) {
        if (append || generationAtStart !== listGenerationRef.current) return;
        const classified = classifyAdminRequestError(err);
        setPermissionDenied(classified.kind === "permission");
        setError(classified.kind === "permission" ? t("permissionDenied") : t("error"));
        setItems([]);
        setSelectedId(null);
        setDetail(null);
      } finally {
        if (generationAtStart === listGenerationRef.current) {
          setLoading(false);
          setLoadingMore(false);
        }
      }
    },
    [filter, t],
  );

  useEffect(() => {
    listGenerationRef.current += 1;
    setLoadingMore(false);
    void loadPage(null, false);
  }, [loadPage]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    void rolesApi
      .request<InboundMessageDetail>(`/admin/support/whatsapp-inbox/${selectedId}`, {
        cache: "no-store",
      })
      .then((row) => {
        if (!cancelled) setDetail(row);
      })
      .catch(() => {
        if (!cancelled) setDetail(null);
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  const markHandled = async () => {
    if (!selected || selected.status === "resolved") return;
    setMarking(true);
    setMarkError(null);
    try {
      const updated = await rolesApi.request<InboundMessage>(
        `/admin/support/whatsapp-inbox/${selected.id}/mark-handled`,
        { method: "POST" },
      );
      if (filter === "open") {
        setItems((prev) => {
          const next = prev.filter((row) => row.id !== updated.id);
          setSelectedId(next[0]?.id ?? null);
          return next;
        });
      } else {
        setItems((prev) => prev.map((row) => (row.id === updated.id ? updated : row)));
      }
    } catch {
      setMarkError(t("markFailed"));
    } finally {
      setMarking(false);
    }
  };

  if (loading) {
    return <LoadingBlock label={t("loading")} rows={3} />;
  }

  if (error) {
    return (
      <AdminLoadFailure
        permissionDenied={permissionDenied}
        message={error}
        retryLabel={t("retry")}
        onRetry={() => void loadPage(null, false)}
      />
    );
  }

  if (!inboxEnabled) {
    return (
      <div data-testid="whatsapp-inbound-off">
        <EmptyState title={t("inboxOff")} illustration="no-results" />
      </div>
    );
  }

  return (
    <div
      className="min-w-0 max-w-full space-y-4 overflow-x-clip"
      data-testid="whatsapp-inbound-inbox"
    >
      <div role="tablist" aria-label={t("filterLabel")} className="admin-segmented max-w-full">
        {(
          [
            { key: "open", label: t("filterOpen") },
            { key: "resolved", label: t("filterHandled") },
          ] as const
        ).map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={filter === tab.key}
            className={`${filter === tab.key ? "is-active" : "border border-transparent text-text"} ${FOCUS_RING}`}
            onClick={() => setFilter(tab.key)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {items.length === 0 ? (
        <div data-testid="whatsapp-inbound-empty">
          <EmptyBlock title={t("empty")} />
        </div>
      ) : (
        <div className="grid min-w-0 gap-4 lg:grid-cols-2">
          <ul
            className="divide-y divide-border rounded-lg border border-border bg-surface"
            data-testid="whatsapp-inbound-list"
          >
            {items.map((row) => (
              <li key={row.id}>
                <button
                  type="button"
                  className={`flex min-h-11 w-full flex-col gap-1 p-4 text-left text-sm text-text ${
                    selectedId === row.id ? "bg-primary-tint" : ""
                  }`}
                  onClick={() => setSelectedId(row.id)}
                >
                  <span className="text-xs text-muted">
                    {formatLusakaDateTime(new Date(row.received_at), locale)}
                  </span>
                  <span className="font-mono text-xs">{row.from_phone_masked}</span>
                  <span className="line-clamp-2 break-words [overflow-wrap:anywhere]">
                    {previewText(row.body)}
                  </span>
                  <span className="text-xs capitalize text-muted">
                    {statusLabel(row.status, t)}
                  </span>
                </button>
              </li>
            ))}
          </ul>

          <section
            className="min-w-0 space-y-4 rounded-lg border border-border bg-surface p-4"
            data-testid="whatsapp-inbound-detail"
            aria-live="polite"
          >
            {selected ? (
              <>
                <header className="space-y-1">
                  <h2 className="text-sm font-medium text-text">{t("detailTitle")}</h2>
                  <p className="text-xs text-muted">
                    {formatLusakaDateTime(new Date(selected.received_at), locale)}
                  </p>
                  <p
                    className="font-mono text-xs text-text"
                    data-testid="whatsapp-inbound-detail-phone"
                  >
                    {detailLoading
                      ? selected.from_phone_masked
                      : (detail?.from_phone ?? selected.from_phone_masked)}
                  </p>
                  <p className="text-xs text-muted">{statusLabel(selected.status, t)}</p>
                </header>
                <p
                  className="whitespace-pre-wrap break-words text-sm text-text [overflow-wrap:anywhere]"
                  data-testid="whatsapp-inbound-body"
                >
                  {selected.body ?? "—"}
                </p>
                {selected.status !== "resolved" ? (
                  <div className="space-y-2">
                    <button
                      type="button"
                      className={`${BUTTON} border-primary bg-primary text-[var(--primary-btn-fg)]`}
                      disabled={marking}
                      onClick={() => void markHandled()}
                    >
                      {marking ? t("marking") : t("markHandled")}
                    </button>
                    {markError ? <p className="text-sm text-danger">{markError}</p> : null}
                  </div>
                ) : null}
              </>
            ) : (
              <p className="text-sm text-muted">{t("pickMessage")}</p>
            )}
          </section>
        </div>
      )}

      {hasMore && paginationCursor ? (
        <button
          type="button"
          className={BUTTON}
          disabled={loadingMore}
          onClick={() => {
            void loadPage(paginationCursor, true);
          }}
        >
          {loadingMore ? t("loadingMore") : t("loadMore")}
        </button>
      ) : null}
    </div>
  );
}
