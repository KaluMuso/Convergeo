"use client";

import { formatLusakaDateTime } from "@vergeo/i18n";
import { DataTableView } from "@vergeo/ui/src/data-table";
import { IconTile } from "@vergeo/ui/src/icon-tile";
import { LcStore } from "@vergeo/ui/src/lucide-icons";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AdminListLoading } from "../../_components/admin-list-kit/AdminListLoading";
import { AdminListTableShell } from "../../_components/admin-list-kit/AdminListTableShell";
import { AdminListToolbar } from "../../_components/admin-list-kit/AdminListToolbar";
import { matchesQuery, rowInDateRange } from "../../_components/admin-list-kit/filter-rows";
import {
  readAdminListUrl,
  replaceAdminListUrl,
  type AdminListUrlState,
} from "../../_components/admin-list-kit/url-state";
import { useAdminDataTableLabels } from "../../_components/admin-list-kit/use-data-table-labels";
import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";
import { EmptyBlock } from "../../_components/StateBlocks";

import { type VendorQueueItem, kycApi, prefetchVendorKycDetail } from "./api";
import { KycReviewDialog } from "./KycReviewDialog";
import { SlaBadge } from "./SlaBadge";

type KycQueueProps = {
  locale: string;
};

function rowSearchText(item: VendorQueueItem): string {
  return [item.display_name, item.slug].join(" ");
}

export function KycQueue({ locale }: KycQueueProps) {
  const t = useTranslations("admin.kyc.queue");
  const tKit = useTranslations("admin.listKit.toolbar");
  const tableLabels = useAdminDataTableLabels();
  const [items, setItems] = useState<VendorQueueItem[]>([]);
  const [draft, setDraft] = useState<AdminListUrlState>(() =>
    typeof window === "undefined" ? readAdminListUrl("") : readAdminListUrl(window.location.search),
  );
  const [applied, setApplied] = useState<AdminListUrlState>(draft);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [selected, setSelected] = useState<VendorQueueItem | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const initialised = useRef(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const data = await kycApi.request<VendorQueueItem[]>("/admin/vendors?status=pending");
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
    if (initialised.current) return;
    initialised.current = true;
    const fromUrl = readAdminListUrl(window.location.search);
    setDraft(fromUrl);
    setApplied(fromUrl);
    void load();
  }, [load]);

  useEffect(() => {
    for (const item of items.slice(0, 3)) {
      if (item.kyc_record_id) {
        prefetchVendorKycDetail(item.vendor_id);
      }
    }
  }, [items]);

  const applyFilters = (next: AdminListUrlState) => {
    setDraft(next);
    setApplied(next);
    replaceAdminListUrl(next);
  };

  const visibleItems = useMemo(
    () =>
      items.filter(
        (item) =>
          matchesQuery(rowSearchText(item), applied.q) &&
          rowInDateRange(item.updated_at, applied.dateFrom, applied.dateTo),
      ),
    [items, applied],
  );

  const columns = useMemo(
    () => [
      {
        id: "vendor",
        header: t("vendor"),
        sortLabel: t("vendor"),
        sortable: true,
        getSortValue: (row: VendorQueueItem) => row.display_name,
        cell: (row: VendorQueueItem) => (
          <div className="flex min-w-0 items-center gap-2">
            <IconTile hue="teal" size={40} aria-hidden>
              <LcStore className="size-5" duotone />
            </IconTile>
            <div className="min-w-0">
              <div className="truncate font-medium text-text">{row.display_name}</div>
              <div className="truncate text-xs text-muted">
                {row.tier != null ? t("tier", { tier: row.tier }) : row.slug}
              </div>
            </div>
          </div>
        ),
      },
      {
        id: "submitted",
        header: t("submitted"),
        sortLabel: t("submitted"),
        sortable: true,
        getSortValue: (row: VendorQueueItem) => row.updated_at,
        cell: (row: VendorQueueItem) => (
          <span className="text-muted">
            {formatLusakaDateTime(new Date(row.updated_at), locale)}
          </span>
        ),
      },
      {
        id: "sla",
        header: t("slaColumn"),
        sortable: false,
        cell: (row: VendorQueueItem) =>
          row.sla_badge ? <SlaBadge badge={row.sla_badge} /> : <span>—</span>,
      },
      {
        id: "actions",
        header: "",
        cell: (row: VendorQueueItem) => (
          <button
            type="button"
            className="inline-flex min-h-11 items-center rounded-md border border-primary px-4 text-sm font-medium text-primary disabled:opacity-50"
            disabled={!row.kyc_record_id}
            onClick={() => setSelected(row)}
          >
            {t("review")}
          </button>
        ),
        cellClassName: "text-right",
      },
    ],
    [locale, t],
  );

  if (loading && items.length === 0) {
    return <AdminListLoading label={t("loading")} />;
  }

  if (error) {
    return (
      <AdminLoadFailure
        permissionDenied={permissionDenied}
        message={error}
        hint={permissionDenied ? t("permissionDeniedHint") : undefined}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }

  return (
    <div className="min-w-0 max-w-full space-y-3 overflow-x-clip" data-testid="kyc-queue-page">
      {message ? (
        <p role="status" className="text-sm text-success">
          {message}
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
            sort: "",
            sortDir: "asc" as const,
          };
          setDraft(cleared);
          applyFilters(cleared);
        }}
      />

      {loading ? <AdminListLoading label={t("loading")} rows={2} /> : null}

      {!loading && visibleItems.length === 0 ? (
        <EmptyBlock illustration="verify-id" title={t("empty")} body={t("emptyHint")} />
      ) : null}

      {!loading && visibleItems.length > 0 ? (
        <>
          <AdminListTableShell
            mobile={
              <ul className="m-0 flex list-none flex-col gap-3 p-0" data-testid="kyc-queue-cards">
                {visibleItems.map((item) => (
                  <li
                    key={item.vendor_id}
                    className="flex flex-col gap-3 rounded-xl border border-border bg-surface p-3"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <IconTile hue="teal" size={40} aria-hidden>
                        <LcStore className="size-5" duotone />
                      </IconTile>
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium text-text">{item.display_name}</div>
                        <div className="truncate text-xs text-muted">
                          {item.tier != null ? t("tier", { tier: item.tier }) : item.slug}
                        </div>
                      </div>
                      {item.sla_badge ? <SlaBadge badge={item.sla_badge} /> : null}
                    </div>
                    <div className="text-xs text-muted">
                      {t("submitted")}: {formatLusakaDateTime(new Date(item.updated_at), locale)}
                    </div>
                    <button
                      type="button"
                      className="inline-flex min-h-11 w-full items-center justify-center rounded-md border border-primary px-4 text-sm font-medium text-primary disabled:opacity-50"
                      disabled={!item.kyc_record_id}
                      onClick={() => setSelected(item)}
                    >
                      {t("review")}
                    </button>
                  </li>
                ))}
              </ul>
            }
            data-testid="kyc-queue-table"
          >
            <DataTableView
              rows={visibleItems}
              columns={columns}
              rowKey={(row) => row.vendor_id}
              labels={tableLabels}
              pageSize={12}
              tableClassName="admin-data-table min-w-full"
              data-testid="kyc-queue"
              empty={{ title: t("empty"), body: t("emptyHint") }}
            />
          </AdminListTableShell>
        </>
      ) : null}

      {selected ? (
        <KycReviewDialog
          item={selected}
          onClose={() => setSelected(null)}
          onComplete={() => {
            setSelected(null);
            setMessage(t("dialog.success"));
            void load();
          }}
        />
      ) : null}
    </div>
  );
}
