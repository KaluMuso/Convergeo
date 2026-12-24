/** Write side of the saved place; loaded on demand (see progressive-load-restore.ts). */
import {
  currentEntryId,
  MAX_AGE_MS,
  MAX_STORED_ITEMS,
  STATE_KEY,
  STORAGE_PREFIX,
  storage,
  type ListSnapshot,
  type StoredSnapshot,
} from "./progressive-load-restore";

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
