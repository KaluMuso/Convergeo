import { describe, expect, it } from "vitest";

import { accountLoginPath } from "./account-return";

const home = "/en/login?next=/en/account";

describe("accountLoginPath", () => {
  it.each([
    "/en/account/orders",
    "/en/account/preferences",
    "/en/account/recent",
    "/en/account/returns",
    "/en/account/orders/abc?tab=track",
  ])("brings the shopper back to %s", (page) => {
    expect(accountLoginPath("en", page)).toBe(`/en/login?next=${encodeURIComponent(page)}`);
  });

  it.each([
    null,
    "",
    "https://evil.example/en/account",
    "//evil.example",
    "/en/account/../checkout",
    "/en/accounting",
    "/en/checkout",
    "/fr/account/orders",
    "/en/account\\evil",
    "%2F%2Fevil.example",
  ])("falls back to the account home for %s", (value) => {
    expect(accountLoginPath("en", value)).toBe(home);
  });
});
