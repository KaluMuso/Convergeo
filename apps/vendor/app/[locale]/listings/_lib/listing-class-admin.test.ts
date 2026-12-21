import { describe, expect, it } from "vitest";

import { canPickListingProductClass } from "./listing-class-admin";

type User = Parameters<typeof canPickListingProductClass>[0];

const userWith = (roles: unknown): User =>
  ({
    id: "u1",
    app_metadata: roles === undefined ? {} : { roles },
  }) as unknown as User;

describe("canPickListingProductClass", () => {
  it("is false for a normal vendor", () => {
    expect(
      canPickListingProductClass(userWith(["vendor"]), {
        app_metadata: { roles: ["vendor"] },
      }),
    ).toBe(false);
  });

  it("accepts staff roles from app_metadata", () => {
    expect(canPickListingProductClass(userWith(["moderator"]))).toBe(true);
  });

  it("accepts staff roles granted only through verified token claims", () => {
    expect(
      canPickListingProductClass(userWith(undefined), {
        app_metadata: { roles: ["admin"] },
      }),
    ).toBe(true);
  });

  it("fails closed on missing user, missing or malformed claims", () => {
    expect(canPickListingProductClass(null)).toBe(false);
    expect(canPickListingProductClass(null, undefined)).toBe(false);
    expect(canPickListingProductClass(null, "admin")).toBe(false);
    expect(canPickListingProductClass(null, { app_metadata: "admin" })).toBe(false);
    expect(canPickListingProductClass(null, { app_metadata: { roles: "admin" } })).toBe(false);
  });

  it("never reads user_metadata from claims", () => {
    expect(canPickListingProductClass(null, { user_metadata: { roles: ["admin"] } })).toBe(false);
  });
});
