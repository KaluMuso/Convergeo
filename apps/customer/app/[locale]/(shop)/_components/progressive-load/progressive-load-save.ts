/** Write side of the saved place; loaded on demand (see progressive-load-restore.ts). */
import {
  MAX_AGE_MS,
  MAX_STORED_ITEMS,
  STORAGE_PREFIX,
  storage,
  type ListSnapshot,
  type StoredSnapshot,
} from "./progressive-load-restore";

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

/** Writes go under the id the caller captured, so a late write never lands on another entry. */
export function saveSnapshot<T>(id: string, snapshot: ListSnapshot<T>): void {
  const store = storage();
  // Too long to store whole: keep the last complete place rather than a cut list.
  if (!store || snapshot.items.length > MAX_STORED_ITEMS) return;
  pruneSnapshots(store, id);
  try {
    store.setItem(
      `${STORAGE_PREFIX}${id}`,
      JSON.stringify({ ...snapshot, savedAt: Date.now() } satisfies StoredSnapshot<T>),
    );
  } catch {
    // Storage full or blocked: losing the place is fine, breaking the list is not.
  }
}

export function saveScroll(id: string, y: number): void {
  try {
    storage()?.setItem(`${STORAGE_PREFIX}${id}:y`, String(Math.round(y)));
  } catch {
    // ignore
  }
}

/** Small filter choices (search text, chip) kept with the saved place of this history entry. */
export function saveFilters(id: string, filters: Record<string, string | null>): void {
  try {
    storage()?.setItem(
      `${STORAGE_PREFIX}${id}:f`,
      JSON.stringify({ ...filters, savedAt: Date.now() }),
    );
  } catch {
    // ignore
  }
}
