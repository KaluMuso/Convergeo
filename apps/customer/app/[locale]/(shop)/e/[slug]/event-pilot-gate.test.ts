// @vitest-environment node
import { describe, expect, it } from "vitest";

import * as eventPage from "./page";

describe("event detail route (#1662)", () => {
  it("is force-dynamic so cookie access cannot throw DYNAMIC_SERVER_USAGE", () => {
    expect(eventPage.dynamic).toBe("force-dynamic");
  });
});
