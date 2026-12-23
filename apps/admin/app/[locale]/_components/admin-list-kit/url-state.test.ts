// @vitest-environment node
import { describe, expect, it } from "vitest";

import { adminListUrlParams, readAdminListUrl } from "./url-state";

describe("admin list URL state", () => {
  it("reads and round-trips shared list params", () => {
    const search =
      "?q=mulenga&status=placed&date_from=2026-01-01&date_to=2026-01-31&sort=date&sort_dir=desc";
    const state = readAdminListUrl(search);
    expect(state.q).toBe("mulenga");
    expect(state.status).toBe("placed");
    expect(state.dateFrom).toBe("2026-01-01");
    expect(state.dateTo).toBe("2026-01-31");
    expect(state.sort).toBe("date");
    expect(state.sortDir).toBe("desc");
    const serialized = adminListUrlParams(state).toString();
    expect(serialized).toContain("q=mulenga");
    expect(serialized).toContain("sort_dir=desc");
  });

  it("drops invalid dates and sort direction", () => {
    const state = readAdminListUrl("?date_from=bad&sort_dir=upside");
    expect(state.dateFrom).toBe("");
    expect(state.sortDir).toBe("asc");
  });
});
