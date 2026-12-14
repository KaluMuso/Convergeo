/**
 * Closed-pilot per-checkout cap (platform_config `pilot_max_order_ngwee`), read
 * from `GET /public/config/storefront`. Missing, zero, or invalid means OFF.
 */

export function pilotOrderCapNgwee(value: unknown): number | null {
  if (typeof value === "number" && Number.isSafeInteger(value) && value > 0) {
    return value;
  }
  if (typeof value === "string" && /^\d+$/.test(value.trim())) {
    const parsed = Number(value);
    return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
  }
  return null;
}

/** True when a configured cap is exceeded (`total` must include delivery when known). */
export function exceedsPilotOrderCap(
  totalNgwee: number,
  capNgwee: number | null | undefined,
): boolean {
  return typeof capNgwee === "number" && capNgwee > 0 && totalNgwee > capNgwee;
}

export function fillPilotOrderLimitTemplate(template: string, formattedCap: string): string {
  return template.split("{limit}").join(formattedCap);
}
