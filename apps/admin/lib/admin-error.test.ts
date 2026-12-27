import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import { adminErrorMessage, classifyAdminError } from "./admin-error";

const err = (status: number, code = "x") => new ApiError(code, "raw", { status });
const t = (key: string) => `msg:${key}`;

describe("classifyAdminError", () => {
  it.each([
    [err(0, "network_error"), "network"],
    [err(401), "signedOut"],
    [err(403), "forbidden"],
    [err(404), "notFound"],
    [err(409), "conflict"],
    [err(412), "conflict"],
    [err(400), "invalid"],
    [err(422), "invalid"],
    [err(429), "rateLimited"],
    [err(500), "server"],
    [err(503), "server"],
    [err(418), "unknown"],
    [new Error("boom"), "unknown"],
    ["nope", "unknown"],
  ])("maps %#", (error, kind) => {
    expect(classifyAdminError(error)).toBe(kind);
  });
});

describe("adminErrorMessage", () => {
  it("never shows the raw API text", () => {
    expect(adminErrorMessage(err(403), t)).toBe("msg:forbidden");
  });
  it("keeps the action sentence in front of the cause", () => {
    expect(adminErrorMessage(err(409), t, "Could not record decision.")).toBe(
      "Could not record decision. msg:conflict",
    );
  });
  it("keeps the screen's own wording when the cause is unknown", () => {
    expect(adminErrorMessage(new Error("x"), t, "Could not save")).toBe("Could not save");
  });
  it("uses the generic sentence when there is no fallback", () => {
    expect(adminErrorMessage(new Error("x"), t)).toBe("msg:unknown");
  });
});
