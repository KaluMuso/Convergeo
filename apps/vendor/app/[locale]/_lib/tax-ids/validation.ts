/** Client-side validation mirrors services/api/app/routers/vendor_tax_ids.py */

const TPIN_RE = /^[0-9]{10}$/;
const SMART_NO_RE = /^[A-Za-z0-9][A-Za-z0-9 ./_-]{0,63}$/;

export function normalizeTpinInput(value: string): string {
  return value.replace(/\s+/g, "");
}

export function validateTpinInput(value: string): "empty" | "invalid" | "ok" {
  const cleaned = normalizeTpinInput(value);
  if (cleaned === "") {
    return "empty";
  }
  return TPIN_RE.test(cleaned) ? "ok" : "invalid";
}

export function tpinPayload(value: string): string | null {
  const cleaned = normalizeTpinInput(value);
  if (cleaned === "") {
    return null;
  }
  return cleaned;
}

export function normalizeSmartInvoiceInput(value: string): string {
  return value.trim();
}

export function validateSmartInvoiceInput(value: string): "empty" | "invalid" | "ok" {
  const cleaned = normalizeSmartInvoiceInput(value);
  if (cleaned === "") {
    return "empty";
  }
  return SMART_NO_RE.test(cleaned) ? "ok" : "invalid";
}

export function smartInvoicePayload(value: string): string | null {
  const cleaned = normalizeSmartInvoiceInput(value);
  if (cleaned === "") {
    return null;
  }
  return cleaned;
}

export function orderAllowsSmartInvoice(order: {
  cod: boolean;
  paid: boolean;
  status: string;
}): boolean {
  if (order.status === "cancelled") {
    return false;
  }
  return order.cod || order.paid;
}
