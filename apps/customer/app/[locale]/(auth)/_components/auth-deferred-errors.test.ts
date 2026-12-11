import { describe, expect, it } from "vitest";

import { visibleAuthFieldError } from "./auth-deferred-errors";

const MESSAGE = "Please fill this in";

describe("visibleAuthFieldError", () => {
  it("hides required copy on a fresh invalid field (fails naive always-on validation)", () => {
    expect(
      visibleAuthFieldError({
        invalid: true,
        submitAttempted: false,
        touched: false,
        message: MESSAGE,
      }),
    ).toBeUndefined();
  });

  it("shows after submit was attempted", () => {
    expect(
      visibleAuthFieldError({
        invalid: true,
        submitAttempted: true,
        touched: false,
        message: MESSAGE,
      }),
    ).toBe(MESSAGE);
  });

  it("shows after the field was touched (blur)", () => {
    expect(
      visibleAuthFieldError({
        invalid: true,
        submitAttempted: false,
        touched: true,
        message: MESSAGE,
      }),
    ).toBe(MESSAGE);
  });

  it("hides when the field is valid", () => {
    expect(
      visibleAuthFieldError({
        invalid: false,
        submitAttempted: true,
        touched: true,
        message: MESSAGE,
      }),
    ).toBeUndefined();
  });
});
