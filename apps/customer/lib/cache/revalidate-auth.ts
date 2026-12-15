import { createHmac, timingSafeEqual } from "node:crypto";

export const MAX_REVALIDATE_TAGS = 50;

export type RevalidatePayload = {
  tags: string[];
  ts: number;
  nonce: string;
};

const CLOCK_SKEW_PAST_SEC = 60;
const CLOCK_SKEW_FUTURE_SEC = 5;

export function stableRevalidateSignPayload(payload: RevalidatePayload): string {
  return JSON.stringify({
    nonce: payload.nonce,
    tags: [...payload.tags].sort(),
    ts: payload.ts,
  });
}

export function signRevalidatePayload(payload: RevalidatePayload, secret: string): string {
  return createHmac("sha256", secret).update(stableRevalidateSignPayload(payload)).digest("hex");
}

export function verifyRevalidateSignature(
  payload: RevalidatePayload,
  signatureHex: string,
  secret: string,
): boolean {
  const expected = signRevalidatePayload(payload, secret);
  try {
    const a = Buffer.from(expected, "hex");
    const b = Buffer.from(signatureHex, "hex");
    if (a.length !== b.length) {
      return false;
    }
    return timingSafeEqual(a, b);
  } catch {
    return false;
  }
}

export function revalidateTimestampOk(
  ts: number,
  nowSec: number = Math.floor(Date.now() / 1000),
): boolean {
  if (!Number.isFinite(ts)) {
    return false;
  }
  const tsSec = Math.floor(ts);
  if (tsSec < nowSec - CLOCK_SKEW_PAST_SEC) {
    return false;
  }
  if (tsSec > nowSec + CLOCK_SKEW_FUTURE_SEC) {
    return false;
  }
  return true;
}

export function parseRevalidateBody(body: unknown): RevalidatePayload | null {
  if (typeof body !== "object" || body === null) {
    return null;
  }
  const raw = body as Record<string, unknown>;
  const tags = raw.tags;
  const ts = raw.ts;
  const nonce = raw.nonce;
  if (
    !Array.isArray(tags) ||
    tags.length === 0 ||
    tags.length > MAX_REVALIDATE_TAGS ||
    !tags.every((t) => typeof t === "string" && t.length > 0)
  ) {
    return null;
  }
  if (typeof nonce !== "string" || nonce.length < 8 || nonce.length > 128) {
    return null;
  }
  if (typeof ts !== "number" && typeof ts !== "string") {
    return null;
  }
  const tsNum = typeof ts === "number" ? ts : Number(ts);
  if (!Number.isFinite(tsNum)) {
    return null;
  }
  return { tags, ts: tsNum, nonce };
}
