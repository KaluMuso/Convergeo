"use client";

import { formatK, formatLusakaDateTimeWithYear } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { orderStatusTone, StatusChip } from "@vergeo/ui/src/status-chip";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { adminErrorMessage } from "../../../../lib/admin-error";
import { AdminListLoading } from "../../_components/admin-list-kit/AdminListLoading";
import { AdminListTableShell } from "../../_components/admin-list-kit/AdminListTableShell";
import { rowInDateRange } from "../../_components/admin-list-kit/filter-rows";
import {
  adminListUrlParams,
  readAdminListUrl,
  type SortDirection,
} from "../../_components/admin-list-kit/url-state";

import { type OrderSearchItem, ordersApi } from "./api";

const STATUS_VALUES: string[] = [
  "placed",
  "confirmed",
  "processing",
  "ready",
  "shipped",
  "delivered",
  "completed",
  "cancelled",
];

export const ORDERS_PAGE_SIZE = 50;

type OrderSearchProps = {
  locale: string;
};

export function shortOrderRef(id: string): string {
  return `#${id.slice(0, 8).toUpperCase()}`;
}

type Filters = {
  orderId: string;
  phone: string;
  vendor: string;
  status: string;
};
type SortColumn = "date" | "total" | "status" | "customer" | "vendor";

export function orderSearchParams(
  filters: Filters,
  cursor: { before: string; beforeId: string } | null,
): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.orderId.trim()) params.set("order_id", filters.orderId.trim());
  if (filters.phone.trim()) params.set("phone", filters.phone.trim());
  if (filters.vendor.trim()) params.set("vendor", filters.vendor.trim());
  if (filters.status.trim()) params.set("status", filters.status.trim());
  if (cursor) {
    params.set("before", cursor.before);
    params.set("before_id", cursor.beforeId);
  }
  return params;
}

/** Only the newest-first lists (no filter, or status only) can page; the others are capped. */
function canPage(filters: Filters): boolean {
  return !filters.orderId.trim() && !filters.phone.trim() && !filters.vendor.trim();
}

/** Read filters back from a query string; unknown statuses are dropped, text is length-capped. */
export function readFiltersFromSearch(search: string): Filters {
  const params = new URLSearchParams(search);
  const text = (key: string) => (params.get(key) ?? "").trim().slice(0, 80);
  const status = params.get("status") ?? "";
  return {
    orderId: text("order_id"),
    phone: text("phone"),
    vendor: text("vendor"),
    status: STATUS_VALUES.includes(status) ? status : "",
  };
}

/** Mirror the applied filters into the address bar without adding history entries. */
function writeFiltersToUrl(filters: Filters, list: ReturnType<typeof readAdminListUrl>): void {
  try {
    const isDefaultSort = list.sort === "date" && list.sortDir === "desc";
    const listForUrl = {
      ...list,
      sort: isDefaultSort ? "" : list.sort,
      sortDir: isDefaultSort ? "asc" : list.sortDir,
    };
    const query = adminListUrlParams(listForUrl, orderSearchParams(filters, null)).toString();
    const next = `${window.location.pathname}${query ? `?${query}` : ""}`;
    if (next !== `${window.location.pathname}${window.location.search}`) {
      window.history.replaceState(window.history.state, "", next);
    }
  } catch {
    // History API unavailable (sandboxed frame): the search still works.
  }
}

export function OrderSearch({ locale }: OrderSearchProps) {
  const t = useTranslations("admin.orders.search");
  const te = useTranslations("admin.requestErrors");
  const tKit = useTranslations("admin.listKit.toolbar");
  const tEmpty = useTranslations("admin.boards.states.orders");
  const router = useRouter();
  const [orderId, setOrderId] = useState("");
  const [phone, setPhone] = useState("");
  const [vendor, setVendor] = useState("");
  const [status, setStatus] = useState("");
  const [results, setResults] = useState<OrderSearchItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const [applied, setApplied] = useState<Filters | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sortColumn, setSortColumn] = useState<SortColumn>("date");
  const [sortDir, setSortDir] = useState<SortDirection>("desc");
  const generation = useRef(0);

  const listUrlState = useMemo(
    () => ({
      q: "",
      status: "",
      dateFrom,
      dateTo,
      sort: sortColumn,
      sortDir,
    }),
    [dateFrom, dateTo, sortColumn, sortDir],
  );

  const listUrlRef = useRef(listUrlState);
  listUrlRef.current = listUrlState;

  const runSearch = useCallback(
    async (
      override?: Partial<Filters>,
      cursor: { before: string; beforeId: string } | null = null,
    ) => {
      const filters: Filters = { orderId, phone, vendor, status, ...override };
      const current = ++generation.current;
      if (cursor) setLoadingMore(true);
      else setLoading(true);
      setError(null);
      setSearched(true);
      try {
        const params = orderSearchParams(filters, cursor);
        const query = params.toString();
        const data = await ordersApi.request<OrderSearchItem[]>(
          `/admin/orders/search${query ? `?${query}` : ""}`,
        );
        if (current !== generation.current) return;
        const page = Array.isArray(data) ? data : [];
        setResults((previous) => (cursor ? [...previous, ...page] : page));
        setApplied(filters);
        if (!cursor) writeFiltersToUrl(filters, listUrlRef.current);
        setHasMore(canPage(filters) && page.length >= ORDERS_PAGE_SIZE);
      } catch (err) {
        if (current !== generation.current) return;
        setError(adminErrorMessage(err, te, t("error")));
        if (!cursor) setResults([]);
        setHasMore(false);
      } finally {
        if (current === generation.current) {
          setLoading(false);
          setLoadingMore(false);
        }
      }
    },
    [orderId, phone, vendor, status, t, te],
  );

  // Filters live in the URL (?order_id=&phone=&vendor=&status=) so a refresh, a shared link
  // and the Today board deep link (/orders?status=placed) all reopen the same search.
  // Without any filter the page opens on the newest orders.
  const initialised = useRef(false);
  useEffect(() => {
    if (initialised.current) return;
    initialised.current = true;
    const fromUrl = readFiltersFromSearch(window.location.search);
    const list = readAdminListUrl(window.location.search);
    setOrderId(fromUrl.orderId);
    setPhone(fromUrl.phone);
    setVendor(fromUrl.vendor);
    setStatus(fromUrl.status);
    setDateFrom(list.dateFrom);
    setDateTo(list.dateTo);
    if (
      list.sort === "total" ||
      list.sort === "status" ||
      list.sort === "customer" ||
      list.sort === "vendor"
    ) {
      setSortColumn(list.sort);
      setSortDir(list.sortDir);
    } else if (list.sort === "date") {
      setSortColumn("date");
      setSortDir(list.sortDir);
    }
    listUrlRef.current = {
      ...listUrlRef.current,
      dateFrom: list.dateFrom,
      dateTo: list.dateTo,
      ...(list.sort ? { sort: list.sort as SortColumn, sortDir: list.sortDir } : {}),
    };
    void runSearch(fromUrl);
  }, [runSearch]);

  const customerLabel = (item: OrderSearchItem) =>
    item.customer_display_name || item.customer_phone || t("unknownCustomer");

  const displayedResults = useMemo(() => {
    const filtered = results.filter((item) => rowInDateRange(item.created_at, dateFrom, dateTo));
    const mult = sortDir === "asc" ? 1 : -1;
    return [...filtered].sort((left, right) => {
      switch (sortColumn) {
        case "total":
          return ((left.total_ngwee ?? 0) - (right.total_ngwee ?? 0)) * mult;
        case "status":
          return left.status.localeCompare(right.status) * mult;
        case "customer":
          return customerLabel(left).localeCompare(customerLabel(right)) * mult;
        case "vendor":
          return left.vendor_display_name.localeCompare(right.vendor_display_name) * mult;
        case "date":
        default:
          return (Date.parse(left.created_at) - Date.parse(right.created_at)) * mult;
      }
    });
  }, [results, dateFrom, dateTo, sortColumn, sortDir, t]);

  const toggleSort = (column: SortColumn) => {
    const nextDir =
      sortColumn === column
        ? sortDir === "asc"
          ? "desc"
          : "asc"
        : column === "date"
          ? "desc"
          : "asc";
    setSortColumn(column);
    setSortDir(nextDir);
    if (applied) {
      writeFiltersToUrl(applied, {
        ...listUrlState,
        sort: column,
        sortDir: nextDir,
      });
    }
  };

  const isRecent =
    applied !== null &&
    !applied.orderId.trim() &&
    !applied.phone.trim() &&
    !applied.vendor.trim() &&
    !applied.status.trim();

  return (
    <div className="min-w-0 max-w-full space-y-4 overflow-x-clip" data-testid="orders-search">
      <form
        className="grid gap-3 sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          void runSearch();
        }}
      >
        <label className="space-y-1 text-sm">
          <span className="text-muted">{t("orderId")}</span>
          <input
            className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
            value={orderId}
            onChange={(event) => setOrderId(event.target.value)}
            placeholder={t("orderIdPlaceholder")}
          />
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-muted">{t("phone")}</span>
          <input
            className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            placeholder={t("phonePlaceholder")}
          />
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-muted">{t("vendor")}</span>
          <input
            className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
            value={vendor}
            onChange={(event) => setVendor(event.target.value)}
            placeholder={t("vendorPlaceholder")}
          />
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-muted">{t("status")}</span>
          <select
            className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="">{t("statusAny")}</option>
            {(
              [
                "placed",
                "confirmed",
                "processing",
                "ready",
                "shipped",
                "delivered",
                "completed",
                "cancelled",
              ] as const
            ).map((value) => (
              <option key={value} value={value}>
                {t(`statuses.${value}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-muted">{tKit("dateFrom")}</span>
          <input
            type="date"
            className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
            value={dateFrom}
            onChange={(event) => {
              const value = event.target.value;
              setDateFrom(value);
              if (applied) {
                writeFiltersToUrl(applied, {
                  ...listUrlState,
                  dateFrom: value,
                });
              }
            }}
          />
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-muted">{tKit("dateTo")}</span>
          <input
            type="date"
            className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
            value={dateTo}
            onChange={(event) => {
              const value = event.target.value;
              setDateTo(value);
              if (applied) {
                writeFiltersToUrl(applied, { ...listUrlState, dateTo: value });
              }
            }}
          />
        </label>
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2 xl:col-span-4">
          <button
            type="submit"
            className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-60"
            disabled={loading}
          >
            {loading ? t("searching") : t("submit")}
          </button>
          {!isRecent ? (
            <button
              type="button"
              className="min-h-11 text-sm font-medium text-primary underline"
              disabled={loading}
              onClick={() => {
                setOrderId("");
                setPhone("");
                setVendor("");
                setStatus("");
                void runSearch({
                  orderId: "",
                  phone: "",
                  vendor: "",
                  status: "",
                });
              }}
            >
              {t("showRecent")}
            </button>
          ) : null}
        </div>
      </form>

      {error ? (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      ) : null}

      {loading ? <AdminListLoading label={t("searching")} testId="orders-search-loading" /> : null}

      {!loading && displayedResults.length > 0 ? (
        <h2 className="text-sm font-semibold text-text" data-testid="orders-results-heading">
          {isRecent ? t("recentHeading") : t("resultsHeading", { count: displayedResults.length })}
        </h2>
      ) : null}

      {searched && !loading && !error && displayedResults.length === 0 ? (
        <EmptyState
          data-testid="orders-search-empty"
          title={tEmpty("emptyTitle")}
          body={tEmpty("emptyBody")}
        />
      ) : null}

      {!loading && displayedResults.length > 0 ? (
        <AdminListTableShell
          data-testid="orders-results-table"
          mobile={
            <ul className="space-y-3" data-testid="orders-results-cards">
              {displayedResults.map((item) => (
                <li
                  key={item.id}
                  className="space-y-2 rounded-lg border border-border bg-surface p-4"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-text">{customerLabel(item)}</p>
                      <p className="text-xs text-muted">
                        {shortOrderRef(item.id)} · {item.vendor_display_name}
                      </p>
                      <p className="text-xs text-muted">
                        {formatK(item.total_ngwee ?? 0)} ·{" "}
                        <span className="break-words [overflow-wrap:anywhere]">
                          {formatLusakaDateTimeWithYear(new Date(item.created_at), locale)}
                        </span>
                      </p>
                    </div>
                    <StatusChip
                      tone={orderStatusTone(item.status)}
                      label={t(`statuses.${item.status}`)}
                    />
                  </div>
                  <button
                    type="button"
                    className="inline-flex min-h-11 items-center rounded-md border border-primary px-4 text-sm font-medium text-primary"
                    onClick={() => router.push(`/${locale}/orders/${item.id}`)}
                  >
                    {t("open")}
                  </button>
                </li>
              ))}
            </ul>
          }
        >
          <table className="admin-data-table min-w-full text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs uppercase tracking-wide text-muted">
                <th className="px-3 py-3 font-medium">{t("columns.order")}</th>
                <th className="px-3 py-3 font-medium">
                  <button
                    type="button"
                    className="min-h-11 uppercase"
                    onClick={() => toggleSort("customer")}
                  >
                    {t("columns.customer")}
                  </button>
                </th>
                <th className="px-3 py-3 font-medium">
                  <button
                    type="button"
                    className="min-h-11 uppercase"
                    onClick={() => toggleSort("vendor")}
                  >
                    {t("columns.vendor")}
                  </button>
                </th>
                <th className="px-3 py-3 font-medium">
                  <button
                    type="button"
                    className="min-h-11 uppercase"
                    onClick={() => toggleSort("status")}
                  >
                    {t("columns.status")}
                  </button>
                </th>
                <th className="px-3 py-3 text-right font-medium">
                  <button
                    type="button"
                    className="min-h-11 uppercase"
                    onClick={() => toggleSort("total")}
                  >
                    {t("columns.total")}
                  </button>
                </th>
                <th className="px-3 py-3 font-medium">
                  <button
                    type="button"
                    className="min-h-11 uppercase"
                    onClick={() => toggleSort("date")}
                  >
                    {t("columns.date")}
                  </button>
                </th>
                <th className="px-3 py-3 font-medium">
                  <span className="sr-only">{t("open")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {displayedResults.map((item) => (
                <tr key={item.id} className="border-b border-border hover:bg-bg-2">
                  <td className="px-3 py-3 font-mono text-xs" title={item.id}>
                    {shortOrderRef(item.id)}
                  </td>
                  <td className="px-3 py-3">
                    <div className="font-medium">{customerLabel(item)}</div>
                    {item.customer_display_name && item.customer_phone ? (
                      <div className="text-xs text-muted">{item.customer_phone}</div>
                    ) : null}
                  </td>
                  <td className="px-3 py-3">
                    <div className="font-medium">{item.vendor_display_name}</div>
                    <div className="text-xs text-muted">{item.vendor_slug}</div>
                  </td>
                  <td className="px-3 py-3">
                    <StatusChip
                      tone={orderStatusTone(item.status)}
                      label={t(`statuses.${item.status}`)}
                    />
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums">
                    {formatK(item.total_ngwee ?? 0)}
                  </td>
                  <td className="max-w-[11rem] px-3 py-3 text-muted break-words [overflow-wrap:anywhere] sm:max-w-none">
                    {formatLusakaDateTimeWithYear(new Date(item.created_at), locale)}
                  </td>
                  <td className="px-3 py-3 text-right">
                    <button
                      type="button"
                      className="inline-flex min-h-11 items-center rounded-md border border-primary px-4 text-sm font-medium text-primary"
                      onClick={() => router.push(`/${locale}/orders/${item.id}`)}
                    >
                      {t("open")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </AdminListTableShell>
      ) : null}

      {/* The date range only filters loaded rows, so older matches stay reachable. */}
      {!loading && hasMore ? (
        <button
          type="button"
          data-testid="orders-load-more"
          className="inline-flex min-h-11 items-center rounded-md border border-border px-4 text-sm font-medium"
          disabled={loadingMore}
          onClick={() =>
            applied &&
            void runSearch(
              applied,
              (() => {
                const last = results[results.length - 1];
                return last ? { before: last.created_at, beforeId: last.id } : null;
              })(),
            )
          }
        >
          {loadingMore ? t("searching") : t("loadMore")}
        </button>
      ) : null}
    </div>
  );
}
