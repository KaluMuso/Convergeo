export type ParsedTpin = { ok: true; tpin: string | null } | { ok: false };

/** Mirrors the API rule: blank clears, otherwise exactly 10 ASCII digits (spaces ignored). */
export function parseTpinInput(raw: string): ParsedTpin {
  const cleaned = raw.replace(/\s+/g, "");
  if (cleaned === "") return { ok: true, tpin: null };
  return /^[0-9]{10}$/.test(cleaned) ? { ok: true, tpin: cleaned } : { ok: false };
}
