"use client";

import { formatK, formatLusakaDateTimeWithYear } from "@vergeo/i18n";
import { DataTableView } from "@vergeo/ui/src/data-table";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { payoutsEnabled } from "../../../../lib/payout-posture";
import { AdminListLoading } from "../../_components/admin-list-kit/AdminListLoading";
import { AdminListTableShell } from "../../_components/admin-list-kit/AdminListTableShell";
import { AdminListToolbar } from "../../_components/admin-list-kit/AdminListToolbar";
import { rowInDateRange } from "../../_components/admin-list-kit/filter-rows";
import {
  readAdminListUrl,
  replaceAdminListUrl,
  type AdminListUrlState,
} from "../../_components/admin-list-kit/url-state";
import { useAdminDataTableLabels } from "../../_components/admin-list-kit/use-data-table-labels";
import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";
import { EmptyBlock } from "../../_components/StateBlocks";

import { type DisputeQueueItem, type QueueSort, disputesApi } from "./api";
import { DisputeSlaBadge } from "./DisputeSlaBadge";

type DisputeQueueProps = {
  locale: string;
};

function apiSort(state: AdminListUrlState): QueueSort {
  return state.sort === "value" ? "value" : "age";
}

/**
 * The search runs on the server: the phone shown in the table may be masked, so matching a
 * full number in the browser would miss rows.
 */
export function disputeQueuePath(state: AdminListUrlState): string {
  const search = state.q.trim();
  const query = search ? `&q=${encodeURIComponent(search)}` : "";
  return `/admin/disputes?sort=${apiSort(state)}${query}`;
}

export function DisputeQueue({ locale }: DisputeQueueProps) {
  const t = useTranslations("admin.disputes.queue");
  const tKit = useTranslations("admin.listKit.toolbar");
  const tableLabels = useAdminDataTableLabels();
  const [items, setItems] = useState<DisputeQueueItem[]>([]);
  const [draft, setDraft] = useState<AdminListUrlState>(() =>
    typeof window === "undefined" ? readAdminListUrl("") : readAdminListUrl(window.location.search),
  );
  const [applied, setApplied] = useState<AdminListUrlState>(draft);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const initialised = useRef(false);
  const latestLoad = useRef(0);

  const load = useCallback(
    async (listState: AdminListUrlState) => {
      const loadId = ++latestLoad.current;
      setLoading(true);
      setError(null);
      setPermissionDenied(false);
      try {
        const data = await disputesApi.request<DisputeQueueItem[]>(disputeQueuePath(listState));
        if (loadId !== latestLoad.current) return; // a newer search is already running
        setItems(data);
      } catch (err) {
        if (loadId !== latestLoad.current) return;
        const failure = resolveQueueLoadFailure(err);
        setPermissionDenied(failure.permissionDenied);
        setError(t(failure.messageKey));
      } finally {
        if (loadId === latestLoad.current) setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    if (initialised.current) return;
    initialised.current = true;
    const fromUrl = readAdminListUrl(window.location.search);
    setDraft(fromUrl);
    setApplied(fromUrl);
    void load(fromUrl);
  }, [load]);

  const applyFilters = (next: AdminListUrlState) => {
    setDraft(next);
    setApplied(next);
    replaceAdminListUrl(next);
    void load(next);
  };

  const visibleItems = useMemo(() => {
    return items.filter((item) =>
      rowInDateRange(item.created_at, applied.dateFrom, applied.dateTo),
    );
  }, [items, applied]);

  const columns = useMemo(
    () => [
      {
        id: "order",
        header: t("order"),
        sortLabel: t("order"),
        sortable: true,
        getSortValue: (row: DisputeQueueItem) => row.order_id,
        cell: (row: DisputeQueueItem) => (
          <span className="font-mono text-xs">
            {t("orderIdShort", { id: row.order_id.slice(0, 8) })}
          </span>
        ),
      },
      {
        id: "vendor",
        header: t("vendor"),
        sortLabel: t("vendor"),
        sortable: true,
        getSortValue: (row: DisputeQueueItem) => row.vendor_display_name,
        cell: (row: DisputeQueueItem) => (
          <div>
            <div className="font-medium">{row.vendor_display_name}</div>
            <div className="text-xs text-muted">{row.customer_phone ?? "—"}</div>
          </div>
        ),
      },
      {
        id: "value",
        header: t("value"),
        sortLabel: t("value"),
        sortable: true,
        getSortValue: (row: DisputeQueueItem) => row.order_total_ngwee,
        cell: (row: DisputeQueueItem) => formatK(row.order_total_ngwee),
        cellClassName: "font-mono tabular-nums",
      },
      {
        id: "opened",
        header: t("opened"),
        sortLabel: t("opened"),
        sortable: true,
        getSortValue: (row: DisputeQueueItem) => row.created_at,
        cell: (row: DisputeQueueItem) => (
          <span className="block max-w-[11rem] break-words [overflow-wrap:anywhere] sm:max-w-none">
            {formatLusakaDateTimeWithYear(new Date(row.created_at), locale)}
          </span>
        ),
      },
      {
        id: "sla",
        header: t("slaColumn"),
        cell: (row: DisputeQueueItem) => <DisputeSlaBadge badge={row.sla_badge} />,
      },
      {
        id: "actions",
        header: "",
        cell: (row: DisputeQueueItem) => (
          <Link
            href={`/${locale}/disputes/${row.id}`}
            className="inline-flex min-h-11 items-center rounded-md border border-primary px-4 text-sm font-medium text-primary"
          >
            {t("review")}
          </Link>
        ),
        cellClassName: "text-right",
      },
    ],
    [locale, t],
  );

  const sortToolbar = (
    <label className="space-y-1 text-sm">
      <span className="text-muted">{t("sortLabel")}</span>
      <select
        className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
        value={draft.sort === "value" ? "value" : "age"}
        onChange={(event) =>
          setDraft((prev) => ({ ...prev, sort: event.target.value === "value" ? "value" : "age" }))
        }
      >
        <option value="age">{t("sortAge")}</option>
        <option value="value">{t("sortValue")}</option>
      </select>
    </label>
  );

  if (loading && items.length === 0) {
    return <AdminListLoading label={t("loading")} testId="disputes-queue-loading" />;
  }

  if (error) {
    return (
      <AdminLoadFailure
        permissionDenied={permissionDenied}
        message={error}
        hint={permissionDenied ? t("permissionDeniedHint") : undefined}
        retryLabel={t("retry")}
        onRetry={() => void load(applied)}
      />
    );
  }

  return (
    <div className="space-y-4">
      {!payoutsEnabled() ? (
        <p
          role="note"
          data-testid="payouts-disabled-banner"
          className="rounded-md border border-warning/40 bg-warning/5 p-3 text-sm text-text"
        >
          {t("payoutsOffBanner")}
        </p>
      ) : null}

      <AdminListToolbar
        searchLabel={tKit("search")}
        searchPlaceholder={tKit("searchPlaceholder")}
        searchValue={draft.q}
        onSearchChange={(value) => setDraft((prev) => ({ ...prev, q: value }))}
        dateFromLabel={tKit("dateFrom")}
        dateFromValue={draft.dateFrom}
        onDateFromChange={(value) => setDraft((prev) => ({ ...prev, dateFrom: value }))}
        dateToLabel={tKit("dateTo")}
        dateToValue={draft.dateTo}
        onDateToChange={(value) => setDraft((prev) => ({ ...prev, dateTo: value }))}
        submitLabel={tKit("apply")}
        resetLabel={tKit("reset")}
        busy={loading}
        onSubmit={() => applyFilters(draft)}
        onReset={() => {
          const cleared = {
            q: "",
            status: "",
            dateFrom: "",
            dateTo: "",
            sort: "age",
            sortDir: "asc" as const,
          };
          setDraft(cleared);
          applyFilters(cleared);
        }}
      >
        {sortToolbar}
      </AdminListToolbar>

      {loading ? <AdminListLoading label={t("loading")} rows={2} /> : null}

      {!loading && visibleItems.length === 0 ? (
        <EmptyBlock title={t("empty")} body={t("emptyHint")} />
      ) : null}

      {!loading && visibleItems.length > 0 ? (
        <>
          <AdminListTableShell
            data-testid="disputes-queue-table"
            mobile={
              <ul className="space-y-3" data-testid="disputes-queue-cards">
                {visibleItems.map((item) => (
                  <li key={item.id} className="rounded-lg border border-border bg-surface p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 space-y-1">
                        <p className="font-medium text-text">{item.vendor_display_name}</p>
                        <p className="font-mono text-xs text-text-2">
                          {t("orderIdShort", { id: item.order_id.slice(0, 8) })}
                        </p>
                        <p className="text-xs text-text-3">{item.customer_phone ?? "—"}</p>
                        <p className="font-mono text-sm text-text">
                          {formatK(item.order_total_ngwee)}
                        </p>
                        <p className="text-xs text-text-3">
                          <span className="break-words [overflow-wrap:anywhere]">
                            {formatLusakaDateTimeWithYear(new Date(item.created_at), locale)}
                          </span>
                        </p>
                      </div>
                      <DisputeSlaBadge badge={item.sla_badge} />
                    </div>
                    <Link
                      className="mt-3 inline-flex min-h-11 items-center rounded-md border border-primary px-4 text-sm font-medium text-primary"
                      href={`/${locale}/disputes/${item.id}`}
                    >
                      {t("review")}
                    </Link>
                  </li>
                ))}
              </ul>
            }
          >
            <DataTableView
              rows={visibleItems}
              columns={columns}
              rowKey={(row) => row.id}
              labels={tableLabels}
              pageSize={15}
              tableClassName="admin-data-table min-w-full"
              empty={{ title: t("empty"), body: t("emptyHint") }}
            />
          </AdminListTableShell>
        </>
      ) : null}
    </div>
  );
}
