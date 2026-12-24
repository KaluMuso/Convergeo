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

export function saveSnapshot<T>(snapshot: ListSnapshot<T>): void {
  const store = storage();
  const id = ensureEntryId();
  if (!store || !id) return;
  try {
    store.setItem(
      `${STORAGE_PREFIX}${id}`,
      JSON.stringify({
        ...snapshot,
        items: snapshot.items.slice(0, MAX_STORED_ITEMS),
        savedAt: Date.now(),
      } satisfies StoredSnapshot<T>),
    );
  } catch {
    // Storage full or blocked: losing the place is fine, breaking the list is not.
  }
}

export function saveScroll(y: number): void {
  const store = storage();
  const id = currentEntryId();
  if (!store || !id) return;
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
