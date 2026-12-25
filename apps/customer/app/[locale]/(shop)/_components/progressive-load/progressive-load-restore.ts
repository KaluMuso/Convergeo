/**
 * Keeps a place in a progressively loaded list when the shopper opens an item
 * and comes back. Each history entry gets a short id (kept in `history.state`);
 * the loaded items and cursor live in sessionStorage under that id, and the
 * scroll offset sits in its own small key so scrolling never rewrites the items.
 *
 * A fresh visit to the same URL has no id, so it always starts at the top.
 *
 * This file is the small read side. Writing lives in progressive-load-save.ts and
 * is loaded on first use, so it stays out of the first-load JS of every route.
 */

export const STATE_KEY = "__vgPl";
export const STORAGE_PREFIX = "vg:pl:";
/** Never store more than this many items for one list. */
export const MAX_STORED_ITEMS = 240;
/** A saved place older than this is ignored, so a stale list never comes back. */
export const MAX_AGE_MS = 30 * 60 * 1000;

export type ListSnapshot<T> = {
  resetKey: string;
  items: T[];
  cursor: string | null;
};

export type StoredSnapshot<T> = ListSnapshot<T> & { savedAt: number };

export function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

export function currentEntryId(): string | null {
  if (typeof window === "undefined") return null;
  const state = window.history.state as Record<string, unknown> | null;
  const id = state?.[STATE_KEY];
  return typeof id === "string" ? id : null;
}

let reloadChecked = false;

/**
 * After a plain reload the entry being shown must not bring old data back,
 * now or on a later Back. Drop that entry's saved place once per document.
 */
export function discardPlaceIfReloaded(): void {
  if (reloadChecked) return;
  reloadChecked = true;
  try {
    const entry = performance.getEntriesByType("navigation")[0] as
      PerformanceNavigationTiming | undefined;
    const id = currentEntryId();
    const store = storage();
    const sameAddress = (a: string, b: string) => a.split("#")[0] === b.split("#")[0];
    // Only the document that was reloaded: an earlier entry keeps its place.
    if (entry?.type === "reload" && sameAddress(entry.name, window.location.href) && id && store) {
      store.removeItem(`${STORAGE_PREFIX}${id}`);
      store.removeItem(`${STORAGE_PREFIX}${id}:y`);
      store.removeItem(`${STORAGE_PREFIX}${id}:f`);
    }
  } catch {
    // ignore
  }
}

/** The history entry id now, so a write can tell if the shopper has already moved on. */
/** Tags this history entry with a short id (kept in history.state) and returns it. */
export function ensureEntryId(): string | null {
  if (typeof window === "undefined") return null;
  const existing = currentEntryId();
  if (existing) return existing;
  const id = Math.random().toString(36).slice(2, 10);
  try {
    const state = (window.history.state as Record<string, unknown> | null) ?? {};
    window.history.replaceState({ ...state, [STATE_KEY]: id }, "");
  } catch {
    return null;
  }
  return id;
}

type Saver = typeof import("./progressive-load-save");
let saverLoad: Promise<Saver | null> | null = null;

/**
 * The write side loads on first use so it stays out of every route's first-load JS.
 * A failed download resolves to null and is retried next time: saving a place is
 * optional and must never raise an unhandled rejection (that would reload the page).
 */
export function loadSaver(): Promise<Saver | null> {
  saverLoad ??= import("./progressive-load-save").catch(() => {
    saverLoad = null;
    return null;
  });
  return saverLoad;
}

export function entryIdNow(): string | null {
  return currentEntryId();
}

export function readSnapshot<T>(
  resetKey: string,
): { snapshot: ListSnapshot<T>; scrollY: number } | null {
  const store = storage();
  const id = currentEntryId();
  if (!store || !id) return null;
  try {
    const raw = store.getItem(`${STORAGE_PREFIX}${id}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredSnapshot<T>;
    if (parsed.resetKey !== resetKey || !Array.isArray(parsed.items)) return null;
    if (!(Date.now() - parsed.savedAt < MAX_AGE_MS)) return null;
    const y = Number(store.getItem(`${STORAGE_PREFIX}${id}:y`));
    return { snapshot: parsed, scrollY: Number.isFinite(y) && y > 0 ? y : 0 };
  } catch {
    return null;
  }
}

export function readFilters(): Record<string, string | null> | null {
  const store = storage();
  const id = currentEntryId();
  if (!store || !id) return null;
  try {
    const raw = store.getItem(`${STORAGE_PREFIX}${id}:f`);
    if (!raw) return null;
    const { savedAt, ...filters } = JSON.parse(raw) as Record<string, string | number | null>;
    if (!(Date.now() - Number(savedAt) < MAX_AGE_MS)) return null;
    return filters as Record<string, string | null>;
  } catch {
    return null;
  }
}
