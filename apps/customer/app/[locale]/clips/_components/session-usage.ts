/**
 * The session data counter (proposal P9, approved 12 Dec 2026).
 *
 * Kuaishou-style feeds autoplay; a shopper on a bundle needs to see what that
 * costs. This keeps a rough running total of clip bytes for the browser tab's
 * session, in sessionStorage, so it resets when the tab closes and never leaves
 * the phone.
 *
 * It is an estimate on purpose: each clip counts once, at the size of the
 * rendition that was played, the first time it starts. A clip skipped half way
 * fetched less; a replay costs nothing more because the browser caches it. The
 * copy says "About …", which is what this can honestly claim.
 *
 * Inert until the feed calls `addSessionUsage` when a clip starts and renders
 * `SessionUsageNote` beside the data-saver switch (feed wiring after #1513).
 */

export const SESSION_USAGE_KEY = "vergeo:clips-session-bytes";

type StoredUsage = { total: number; seen: string[] };

type SessionLike = Pick<Storage, "getItem" | "setItem">;

function read(storage: SessionLike | null | undefined): StoredUsage {
  try {
    const raw = storage?.getItem(SESSION_USAGE_KEY);
    if (!raw) {
      return { total: 0, seen: [] };
    }
    const parsed = JSON.parse(raw) as Partial<StoredUsage>;
    const total = typeof parsed.total === "number" && parsed.total > 0 ? parsed.total : 0;
    const seen = Array.isArray(parsed.seen)
      ? parsed.seen.filter((id): id is string => typeof id === "string")
      : [];
    return { total, seen };
  } catch {
    return { total: 0, seen: [] };
  }
}

/** Bytes counted so far in this session (0 when nothing played or storage is off). */
export function readSessionUsage(storage: SessionLike | null | undefined): number {
  return read(storage).total;
}

/**
 * Count a clip that just started. Returns the new total. A clip already counted
 * this session, or one with an unknown size, adds nothing.
 */
export function addSessionUsage(
  storage: SessionLike | null | undefined,
  clipId: string,
  bytes: number | null | undefined,
): number {
  const usage = read(storage);
  if (
    usage.seen.includes(clipId) ||
    typeof bytes !== "number" ||
    !Number.isFinite(bytes) ||
    bytes <= 0
  ) {
    return usage.total;
  }
  const next: StoredUsage = {
    total: usage.total + bytes,
    // Keep the list short: a session rarely plays more than a few hundred clips.
    seen: [...usage.seen, clipId].slice(-500),
  };
  try {
    storage?.setItem(SESSION_USAGE_KEY, JSON.stringify(next));
  } catch {
    // Private mode or full storage: the counter just stops growing.
  }
  return next.total;
}
