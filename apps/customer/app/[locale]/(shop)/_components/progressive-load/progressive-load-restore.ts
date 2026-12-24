/**
 * Keeps a place in a progressively loaded list when the shopper opens an item
 * and comes back. Each history entry gets a short id (kept in `history.state`);
 * the loaded items and cursor live in sessionStorage under that id, and the
 * scroll offset sits in its own small key so scrolling never rewrites the items.
 *
 * A fresh visit to the same URL has no id, so it always starts at the top.
 */

const STATE_KEY = "__vgPl";
const STORAGE_PREFIX = "vg:pl:";
/** Never store more than this many items for one list. */
const MAX_STORED_ITEMS = 240;
/** A saved place older than this is ignored, so a stale list never comes back. */
const MAX_AGE_MS = 30 * 60 * 1000;

export type ListSnapshot<T> = {
  resetKey: string;
  items: T[];
  cursor: string | null;
};

type StoredSnapshot<T> = ListSnapshot<T> & { savedAt: number };

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

function currentEntryId(): string | null {
  if (typeof window === "undefined") return null;
  const state = window.history.state as Record<string, unknown> | null;
  const id = state?.[STATE_KEY];
  return typeof id === "string" ? id : null;
}

function ensureEntryId(): string | null {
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

/** Keep only a few recent places so sessionStorage never fills up. */
const MAX_SAVED_PLACES = 8;

function pruneSnapshots(store: Storage, keepId: string): void {
  try {
    const found: Array<{ key: string; savedAt: number }> = [];
    for (let i = 0; i < store.length; i += 1) {
      const key = store.key(i);
      if (!key || !key.startsWith(STORAGE_PREFIX) || key.endsWith(":y") || key.endsWith(":f"))
        continue;
      let savedAt = 0;
      try {
        savedAt = (JSON.parse(store.getItem(key) ?? "{}") as { savedAt?: number }).savedAt ?? 0;
      } catch {
        // unreadable: treated as expired
      }
      found.push({ key, savedAt });
    }
    const now = Date.now();
    const fresh = found
      .filter((entry) => now - entry.savedAt < MAX_AGE_MS || entry.key.endsWith(keepId))
      .sort((a, b) => b.savedAt - a.savedAt);
    const keep = new Set(fresh.slice(0, MAX_SAVED_PLACES - 1).map((entry) => entry.key));
    for (const entry of found) {
      if (keep.has(entry.key) || entry.key.endsWith(keepId)) continue;
      store.removeItem(entry.key);
      store.removeItem(`${entry.key}:y`);
      store.removeItem(`${entry.key}:f`);
    }
  } catch {
    // ignore
  }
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
export function entryIdNow(): string | null {
  return currentEntryId();
}

/** Returns the history entry id the place was saved under, or null if nothing was saved. */
export function saveSnapshot<T>(
  snapshot: ListSnapshot<T>,
  expectedId?: string | null,
): string | null {
  const store = storage();
  // Too long to store whole: keep the last complete place rather than a cut list.
  if (snapshot.items.length > MAX_STORED_ITEMS) return null;
  if (expectedId !== undefined && currentEntryId() !== expectedId) return null;
  const id = ensureEntryId();
  if (!store || !id) return null;
  pruneSnapshots(store, id);
  try {
    store.setItem(
      `${STORAGE_PREFIX}${id}`,
      JSON.stringify({
        ...snapshot,
        items: snapshot.items,
        savedAt: Date.now(),
      } satisfies StoredSnapshot<T>),
    );
    return id;
  } catch {
    // Storage full or blocked: losing the place is fine, breaking the list is not.
    return null;
  }
}

export function saveScroll(y: number, expectedId?: string | null): void {
  const store = storage();
  const id = currentEntryId();
  if (!store || !id) return;
  if (expectedId !== undefined && expectedId !== id) return;
  try {
    store.setItem(`${STORAGE_PREFIX}${id}:y`, String(Math.round(y)));
  } catch {
    // ignore
  }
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

/** Small filter choices (search text, chip) kept with the saved place of this history entry. */
export function saveFilters(filters: Record<string, string | null>): void {
  const store = storage();
  const id = ensureEntryId();
  if (!store || !id) return;
  try {
    store.setItem(`${STORAGE_PREFIX}${id}:f`, JSON.stringify({ ...filters, savedAt: Date.now() }));
  } catch {
    // ignore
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
