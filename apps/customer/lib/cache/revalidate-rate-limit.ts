const WINDOW_MS = 60_000;
const MAX_PER_WINDOW = 120;

const buckets = new Map<string, { count: number; resetAt: number }>();

export function checkRevalidateRateLimit(key: string, nowMs: number = Date.now()): boolean {
  const row = buckets.get(key);
  if (!row || row.resetAt <= nowMs) {
    buckets.set(key, { count: 1, resetAt: nowMs + WINDOW_MS });
    return true;
  }
  if (row.count >= MAX_PER_WINDOW) {
    return false;
  }
  row.count += 1;
  return true;
}

export function _resetRevalidateRateLimitForTests(): void {
  buckets.clear();
}
