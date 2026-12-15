/** In-memory nonce replay guard for the revalidate route (5-minute TTL). */

const TTL_MS = 5 * 60 * 1000;

const seen = new Map<string, number>();

function prune(now: number): void {
  for (const [nonce, expiresAt] of seen) {
    if (expiresAt <= now) {
      seen.delete(nonce);
    }
  }
}

export function nonceWasReplayed(nonce: string, nowMs: number = Date.now()): boolean {
  prune(nowMs);
  if (seen.has(nonce)) {
    return true;
  }
  seen.set(nonce, nowMs + TTL_MS);
  return false;
}

/** Test-only reset. */
export function _resetRevalidateNonceStoreForTests(): void {
  seen.clear();
}
