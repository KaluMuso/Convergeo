import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import { decisionFailureReference } from "./decision-retry";

describe("decisionFailureReference", () => {
  it("reads the request id only when the API supplied one", () => {
    expect(decisionFailureReference(new ApiError("x", "x", { requestId: "req_1" }))).toBe("req_1");
    expect(decisionFailureReference(new ApiError("x", "x"))).toBeNull();
    expect(decisionFailureReference(new Error("x"))).toBeNull();
  });
});
