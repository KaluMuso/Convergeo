/**
 * Zambian mobile-money network from the number prefix.
 *
 * 096 / 076 → MTN, 097 / 077 → Airtel, 095 → Zamtel. Pure and dependency-free so
 * checkout and the payout form share one rule (the API enforces the same table).
 */
export type ZambiaNetwork = "mtn" | "airtel" | "zamtel";

const PREFIX_TO_NETWORK: Readonly<Record<string, ZambiaNetwork>> = {
  "96": "mtn",
  "76": "mtn",
  "97": "airtel",
  "77": "airtel",
  "95": "zamtel",
};

/** Reduce any entry style (0971…, +260971…, 260971…, 971…) to 9 national digits. */
function nationalDigits(value: string): string {
  let digits = value.replace(/\D/g, "");
  if (digits.startsWith("260")) {
    digits = digits.slice(3);
  } else if (digits.startsWith("0")) {
    digits = digits.slice(1);
  }
  return digits.slice(0, 9);
}

/**
 * The network for a (possibly partial) number, or null while fewer than two
 * national digits are typed or the prefix is not a known mobile-money prefix.
 */
export function detectZambiaNetwork(value: string): ZambiaNetwork | null {
  const digits = nationalDigits(value);
  if (digits.length < 2) {
    return null;
  }
  return PREFIX_TO_NETWORK[digits.slice(0, 2)] ?? null;
}

/** True when a number's known network differs from the chosen one. */
export function isNetworkMismatch(value: string, chosen: ZambiaNetwork): boolean {
  const detected = detectZambiaNetwork(value);
  return detected !== null && detected !== chosen;
}
