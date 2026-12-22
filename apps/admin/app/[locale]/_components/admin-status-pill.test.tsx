// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { adminStatusToneFromKey } from "./admin-status-pill";

describe("adminStatusToneFromKey", () => {
  it("maps common lifecycle states to tones", () => {
    expect(adminStatusToneFromKey("active")).toBe("success");
    expect(adminStatusToneFromKey("pending_review")).toBe("warning");
    expect(adminStatusToneFromKey("rejected")).toBe("danger");
    expect(adminStatusToneFromKey("custom_xyz")).toBe("neutral");
  });
});
