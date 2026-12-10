import { describe, expect, it } from "vitest";

import {
  orderAllowsSmartInvoice,
  smartInvoicePayload,
  tpinPayload,
  validateSmartInvoiceInput,
  validateTpinInput,
} from "./validation";

describe("validateTpinInput", () => {
  it("accepts 10 digits with optional spaces", () => {
    expect(validateTpinInput("1002 003 004")).toBe("ok");
    expect(tpinPayload("1002 003 004")).toBe("1002003004");
  });

  it("treats blank as empty/clearable", () => {
    expect(validateTpinInput("")).toBe("empty");
    expect(validateTpinInput("   ")).toBe("empty");
    expect(tpinPayload("")).toBeNull();
  });

  it("rejects wrong length or non-digits", () => {
    expect(validateTpinInput("123")).toBe("invalid");
    expect(validateTpinInput("abcdefghij")).toBe("invalid");
    expect(validateTpinInput("10020030041")).toBe("invalid");
  });

  it("maps whitespace-only input to a null save payload", () => {
    expect(tpinPayload("   ")).toBeNull();
  });
});

describe("validateSmartInvoiceInput", () => {
  it("accepts allowed charset up to 64 chars", () => {
    expect(validateSmartInvoiceInput("SI-2026/7")).toBe("ok");
    expect(smartInvoicePayload("SI-2026/7")).toBe("SI-2026/7");
  });

  it("rejects illegal characters", () => {
    expect(validateSmartInvoiceInput("SI#1")).toBe("invalid");
  });

  it("accepts up to 64 characters and rejects longer values", () => {
    const max = `A${"b".repeat(63)}`;
    expect(max).toHaveLength(64);
    expect(validateSmartInvoiceInput(max)).toBe("ok");
    expect(validateSmartInvoiceInput(`${max}x`)).toBe("invalid");
  });

  it("treats blank smart invoice input as clearable", () => {
    expect(validateSmartInvoiceInput("")).toBe("empty");
    expect(validateSmartInvoiceInput("   ")).toBe("empty");
    expect(smartInvoicePayload("")).toBeNull();
    expect(smartInvoicePayload("   ")).toBeNull();
  });
});

describe("orderAllowsSmartInvoice", () => {
  it("allows paid or cod orders that are not cancelled", () => {
    expect(orderAllowsSmartInvoice({ cod: false, paid: true, status: "completed" })).toBe(true);
    expect(orderAllowsSmartInvoice({ cod: true, paid: false, status: "placed" })).toBe(true);
    expect(orderAllowsSmartInvoice({ cod: false, paid: false, status: "placed" })).toBe(false);
    expect(orderAllowsSmartInvoice({ cod: true, paid: false, status: "cancelled" })).toBe(false);
  });
});
