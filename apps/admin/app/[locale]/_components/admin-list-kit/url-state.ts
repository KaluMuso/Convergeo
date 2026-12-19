export type SortDirection = "asc" | "desc";

/** Shared list URL params: search, status, optional date range, client/server sort hints. */
export type AdminListUrlState = {
  q: string;
  status: string;
  dateFrom: string;
  dateTo: string;
  sort: string;
  sortDir: SortDirection;
};

export const EMPTY_LIST_URL: AdminListUrlState = {
  q: "",
  status: "",
  dateFrom: "",
  dateTo: "",
  sort: "",
  sortDir: "asc",
};

const SORT_DIRS = new Set<SortDirection>(["asc", "desc"]);

function trimText(value: string | null, max = 120): string {
  return (value ?? "").trim().slice(0, max);
}

function readIsoDate(value: string | null): string {
  const raw = trimText(value, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    return "";
  }
  return raw;
}

/** Read shared list params from `window.location.search` or any query string. */
export function readAdminListUrl(
  search: string,
  defaults: Partial<AdminListUrlState> = {},
): AdminListUrlState {
  const params = new URLSearchParams(search);
  const sortDir = trimText(params.get("sort_dir"), 4);
  return {
    q: trimText(params.get("q")),
    status: trimText(params.get("status"), 40),
    dateFrom: readIsoDate(params.get("date_from")),
    dateTo: readIsoDate(params.get("date_to")),
    sort: trimText(params.get("sort"), 40),
    sortDir: SORT_DIRS.has(sortDir as SortDirection) ? (sortDir as SortDirection) : "asc",
    ...defaults,
  };
}

/** Serialize shared list params; omit empty values. */
export function adminListUrlParams(
  state: AdminListUrlState,
  extra?: URLSearchParams,
): URLSearchParams {
  const params = new URLSearchParams(extra);
  if (state.q.trim()) params.set("q", state.q.trim());
  if (state.status.trim()) params.set("status", state.status.trim());
  if (state.dateFrom) params.set("date_from", state.dateFrom);
  if (state.dateTo) params.set("date_to", state.dateTo);
  if (state.sort.trim()) params.set("sort", state.sort.trim());
  if (state.sortDir !== "asc") params.set("sort_dir", state.sortDir);
  return params;
}

/** Replace the current URL query without adding a history entry. */
export function replaceAdminListUrl(state: AdminListUrlState, extra?: URLSearchParams): void {
  try {
    const query = adminListUrlParams(state, extra).toString();
    const next = `${window.location.pathname}${query ? `?${query}` : ""}`;
    const current = `${window.location.pathname}${window.location.search}`;
    if (next !== current) {
      window.history.replaceState(window.history.state, "", next);
    }
  } catch {
    // History API unavailable in sandboxed frames.
  }
}
