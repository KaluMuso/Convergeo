/**
 * Parse an admin-typed Kwacha amount ("150", "150.5", "1,250.00") into integer ngwee.
 * String arithmetic only (no float), so K1.10 is exactly 110 ngwee. Returns null for
 * anything that is not a plain positive amount with at most two decimals.
 */
export function kwachaToNgwee(input: string): number | null {
  const cleaned = input.trim().replace(/,/g, "");
  const match = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(cleaned);
  if (!match) return null;
  const whole = match[1] ?? "0";
  const frac = (match[2] ?? "").padEnd(2, "0");
  const ngwee = Number.parseInt(whole, 10) * 100 + Number.parseInt(frac, 10);
  return ngwee > 0 ? ngwee : null;
}
