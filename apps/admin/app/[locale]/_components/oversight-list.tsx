"use client";

import { formatK } from "@vergeo/i18n";
import { DataTableView } from "@vergeo/ui/src/data-table";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState } from "react";

import { rolesApi, useAdminPermissions } from "../../../lib/roles-api";

import { AdminListLoading } from "./admin-list-kit/AdminListLoading";
import { AdminListTableShell } from "./admin-list-kit/AdminListTableShell";
import { AdminListToolbar } from "./admin-list-kit/AdminListToolbar";
import { rowInDateRange } from "./admin-list-kit/filter-rows";
import { readAdminListUrl, replaceAdminListUrl } from "./admin-list-kit/url-state";
import { useAdminDataTableLabels } from "./admin-list-kit/use-data-table-labels";

type Kind = "services" | "inventory";
type Snapshot = {
  kind: Kind;
  items: Record<string, unknown>[] | null;
  total: number | null;
  nextOffset: number | null;
  error: boolean;
};
type OversightPage = {
  items: Record<string, unknown>[];
  total?: number | null;
  next_offset?: number | null;
};

export const OVERSIGHT_PAGE_SIZE = 50;
const SEARCH_DEBOUNCE_MS = 300;

const INVENTORY_STATUSES = ["active", "draft", "hidden"] as const;

export function oversightPath(kind: Kind, search: string, status: string, offset: number): string {
  const params = new URLSearchParams({ limit: String(OVERSIGHT_PAGE_SIZE) });
  const term = search.trim();
  if (term) params.set("q", term);
  if (kind === "inventory" && status.trim()) params.set("status", status.trim());
  if (offset > 0) params.set("offset", String(offset));
  return `/admin/${kind}?${params.toString()}`;
}

function itemTitle(item: Record<string, unknown>): string | null {
  for (const value of [item.display_title, item.title, item.title_override]) {
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return null;
}

export function OversightList({ kind }: { kind: Kind }) {
  const t = useTranslations("admin.oversightUi");
  const tKit = useTranslations("admin.listKit.toolbar");
  const tableLabels = useAdminDataTableLabels();
  const grants = useAdminPermissions();
  const allowed =
    !!grants &&
    (grants.unrestricted ||
      grants.permissions.includes(`${kind}.read`) ||
      (kind === "services" && grants.permissions.includes("services.manage")));
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [draft, setDraft] = useState(() =>
    typeof window === "undefined" ? readAdminListUrl("") : readAdminListUrl(window.location.search),
  );
  const [applied, setApplied] = useState(draft);
  const [debouncedQ, setDebouncedQ] = useState(draft.q);
  const [loadingMore, setLoadingMore] = useState(false);
  const generation = useRef(0);
  const urlReady = useRef(false);

  useEffect(() => {
    if (urlReady.current) return;
    urlReady.current = true;
    const fromUrl = readAdminListUrl(window.location.search);
    setDraft(fromUrl);
    setApplied(fromUrl);
    setDebouncedQ(fromUrl.q);
  }, []);

  useEffect(() => {
    if (kind !== "services") return undefined;
    const timer = window.setTimeout(() => setDebouncedQ(draft.q), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [draft.q, kind]);

  const queryQ = kind === "services" ? debouncedQ : applied.q;
  const queryStatus = kind === "inventory" ? applied.status : "";

  useEffect(() => {
    setSnapshot(null);
    if (!allowed) return;
    let active = true;
    const current = ++generation.current;
    void rolesApi
      .request<OversightPage>(oversightPath(kind, queryQ, queryStatus, 0), {
        cache: "no-store",
      })
      .then(
        (result) => {
          if (active && current === generation.current)
            setSnapshot({
              kind,
              items: Array.isArray(result?.items) ? result.items : null,
              total: typeof result?.total === "number" ? result.total : null,
              nextOffset: typeof result?.next_offset === "number" ? result.next_offset : null,
              error: !Array.isArray(result?.items),
            });
        },
        () => {
          if (active && current === generation.current)
            setSnapshot({
              kind,
              items: null,
              total: null,
              nextOffset: null,
              error: true,
            });
        },
      );
    return () => {
      active = false;
    };
  }, [kind, allowed, attempt, queryQ, queryStatus]);

  async function loadMore(from: Snapshot) {
    if (from.nextOffset === null || !from.items) return;
    const current = generation.current;
    setLoadingMore(true);
    try {
      const result = await rolesApi.request<OversightPage>(
        oversightPath(kind, queryQ, queryStatus, from.nextOffset),
        { cache: "no-store" },
      );
      if (current !== generation.current || !Array.isArray(result?.items)) return;
      setSnapshot({
        ...from,
        items: [...(from.items ?? []), ...result.items],
        total: typeof result.total === "number" ? result.total : from.total,
        nextOffset: typeof result.next_offset === "number" ? result.next_offset : null,
      });
    } catch {
      // Keep the rows already shown; the button stays for another try.
    } finally {
      setLoadingMore(false);
    }
  }

  const current = snapshot?.kind === kind ? snapshot : null;

  const visibleItems = useMemo(() => {
    if (!current?.items) return [];
    if (kind !== "inventory") return current.items;
    return current.items.filter((item) => {
      const updated =
        typeof item.updated_at === "string"
          ? item.updated_at
          : typeof item.created_at === "string"
            ? item.created_at
            : undefined;
      return rowInDateRange(updated, applied.dateFrom, applied.dateTo);
    });
  }, [applied.dateFrom, applied.dateTo, current?.items, kind]);

  const inventoryColumns = useMemo(
    () =>
      kind === "inventory"
        ? [
            {
              id: "title",
              header: t("listingTitle"),
              sortLabel: t("listingTitle"),
              sortable: true,
              getSortValue: (row: Record<string, unknown>) => itemTitle(row) ?? "",
              cell: (row: Record<string, unknown>) => itemTitle(row) ?? t("untitled"),
            },
            {
              id: "vendor",
              header: t("vendorColumn"),
              sortLabel: t("vendorColumn"),
              sortable: true,
              getSortValue: (row: Record<string, unknown>) =>
                typeof row.vendor_display_name === "string" ? row.vendor_display_name : "",
              cell: (row: Record<string, unknown>) =>
                typeof row.vendor_display_name === "string"
                  ? row.vendor_display_name
                  : t("unknownVendor"),
            },
            {
              id: "status",
              header: tKit("status"),
              sortLabel: tKit("status"),
              sortable: true,
              getSortValue: (row: Record<string, unknown>) => String(row.status ?? ""),
              cell: (row: Record<string, unknown>) => String(row.status ?? "—"),
            },
            {
              id: "price",
              header: t("priceColumn"),
              sortLabel: t("priceColumn"),
              sortable: true,
              getSortValue: (row: Record<string, unknown>) =>
                typeof row.price_ngwee === "number" ? row.price_ngwee : -1,
              cell: (row: Record<string, unknown>) =>
                typeof row.price_ngwee === "number" ? formatK(row.price_ngwee) : "—",
              cellClassName: "tabular-nums font-mono",
            },
            {
              id: "stock",
              header: t("stockColumn"),
              sortLabel: t("stockColumn"),
              sortable: true,
              getSortValue: (row: Record<string, unknown>) =>
                typeof row.stock_qty === "number" ? row.stock_qty : -1,
              cell: (row: Record<string, unknown>) => String(row.stock_qty ?? t("unknownStock")),
              cellClassName: "tabular-nums",
            },
          ]
        : [],
    [kind, t, tKit],
  );

  const applyInventoryFilters = () => {
    setApplied(draft);
    replaceAdminListUrl(draft);
  };

  return (
    <div className="space-y-3">
      <h1 className="font-serif text-xl">{t(kind)}</h1>
      <p className="text-sm text-muted">{t("subtitle")}</p>
      {allowed && kind === "inventory" ? (
        <AdminListToolbar
          searchLabel={t("search")}
          searchPlaceholder={t("searchInventory")}
          searchValue={draft.q}
          onSearchChange={(value) => setDraft((prev) => ({ ...prev, q: value }))}
          statusLabel={tKit("status")}
          statusValue={draft.status}
          onStatusChange={(value) => setDraft((prev) => ({ ...prev, status: value }))}
          statusOptions={[
            { value: "", label: tKit("statusAny") },
            ...INVENTORY_STATUSES.map((value) => ({
              value,
              label: t(`statuses.${value}`),
            })),
          ]}
          dateFromLabel={tKit("dateFrom")}
          dateFromValue={draft.dateFrom}
          onDateFromChange={(value) => setDraft((prev) => ({ ...prev, dateFrom: value }))}
          dateToLabel={tKit("dateTo")}
          dateToValue={draft.dateTo}
          onDateToChange={(value) => setDraft((prev) => ({ ...prev, dateTo: value }))}
          submitLabel={tKit("apply")}
          resetLabel={tKit("reset")}
          onSubmit={applyInventoryFilters}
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
            setApplied(cleared);
            replaceAdminListUrl(cleared);
          }}
        />
      ) : null}
      {allowed && kind === "services" ? (
        <div className="flex flex-wrap items-end justify-between gap-3">
          <label className="block w-full max-w-md text-sm">
            <span className="text-muted">{t("search")}</span>
            <input
              type="search"
              value={draft.q}
              placeholder={t("searchServices")}
              onChange={(event) => setDraft((prev) => ({ ...prev, q: event.target.value }))}
              className="min-h-11 w-full rounded-md border border-border bg-surface p-2"
              data-testid="oversight-search"
            />
          </label>
          {current?.items && current.total !== null ? (
            <p className="text-sm text-muted" data-testid="oversight-count">
              {t("showing", {
                shown: current.items.length,
                total: current.total,
              })}
            </p>
          ) : null}
        </div>
      ) : null}
      {!allowed ? (
        <p role="alert">{t("permissionDenied")}</p>
      ) : current?.error ? (
        <div>
          <p role="alert">{t("loadFailed")}</p>
          <button className="min-h-11 underline" onClick={() => setAttempt((value) => value + 1)}>
            {t("retry")}
          </button>
        </div>
      ) : !current?.items ? (
        <AdminListLoading label={t("loading")} testId="oversight-loading" rows={3} />
      ) : visibleItems.length === 0 ? (
        <p>{applied.q.trim() ? t("noMatches") : t("empty")}</p>
      ) : kind === "inventory" ? (
        <>
          {current?.items && current.total !== null ? (
            <p className="text-sm text-muted" data-testid="oversight-count">
              {t("showing", {
                shown: visibleItems.length,
                total: current.total,
              })}
            </p>
          ) : null}
          <AdminListTableShell data-testid="inventory-oversight-table">
            <DataTableView
              rows={visibleItems}
              columns={inventoryColumns}
              rowKey={(row) => String(row.id)}
              labels={tableLabels}
              pageSize={20}
              tableClassName="admin-data-table min-w-full"
              empty={{ title: t("empty"), body: t("noMatches") }}
            />
          </AdminListTableShell>
        </>
      ) : (
        <ul className="space-y-2">
          {visibleItems.map((item) => (
            <li
              key={String(item.id)}
              className="rounded-lg border border-border bg-surface p-3 text-sm"
            >
              <strong>{itemTitle(item) ?? t("untitled")}</strong>
              <span className="block text-muted">
                {t("vendor", {
                  vendorName:
                    typeof item.vendor_display_name === "string"
                      ? item.vendor_display_name
                      : t("unknownVendor"),
                  status: String(item.status),
                })}
              </span>
              <PackageLines raw={item.packages} t={t} />
            </li>
          ))}
        </ul>
      )}
      {current?.items && current.nextOffset !== null ? (
        <button
          type="button"
          className="min-h-11 rounded-md border border-border px-4 text-sm font-medium"
          disabled={loadingMore}
          onClick={() => void loadMore(current)}
        >
          {loadingMore ? t("loading") : t("more")}
        </button>
      ) : null}
    </div>
  );
}

type ServicePackageRow = {
  id: string;
  name: string;
  price_ngwee: number | null;
  delivery_days: number | null;
  status: string;
};

/** Service packages (docs/plan/service-packages.md) — read-only, every status. */
function PackageLines({
  raw,
  t,
}: {
  raw: unknown;
  t: (key: string, values?: Record<string, string | number>) => string;
}) {
  const rows = Array.isArray(raw) ? (raw as ServicePackageRow[]) : [];
  return (
    <span className="mt-1 block text-xs text-muted" data-testid="oversight-service-packages">
      {t("packages", { count: rows.length })}
      {rows.map((row) => (
        <span key={row.id} className="block">
          {t("packageLine", {
            name: row.name,
            price:
              typeof row.price_ngwee === "number" && Number.isInteger(row.price_ngwee)
                ? formatK(row.price_ngwee)
                : t("packagePriceQuote"),
            days: row.delivery_days ?? 0,
            status: row.status,
          })}
        </span>
      ))}
    </span>
  );
}
