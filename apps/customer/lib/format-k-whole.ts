import { formatK } from "@vergeo/i18n";

/**
 * Like formatK, but drops the decimals when the amount is a whole kwacha
 * (K500, not K500.00). Used for round limits such as the cash cap.
 */
export function formatKWhole(ngwee: number, opts?: { locale?: string }): string {
  const full = formatK(ngwee, opts);
  return Number.isInteger(ngwee) && ngwee % 100 === 0 ? full.replace(/[.,]00$/, "") : full;
}
