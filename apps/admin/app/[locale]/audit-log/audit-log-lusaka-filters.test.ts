import { describe, expect, it } from "vitest";

import { buildAuditQuery, type AuditFilters } from "./audit-log-board";

const EMPTY: AuditFilters = {
  actor: "",
  action: "",
  entityType: "",
  entityId: "",
  outcome: "",
  from: "",
  to: "",
};

describe("audit log Lusaka date filters", () => {
  it("sends from/to as whole Africa/Lusaka days with offset", () => {
    const built = buildAuditQuery({ ...EMPTY, from: "2026-12-12", to: "2026-12-12" }, null);
    expect("query" in built).toBe(true);
    if (!("query" in built)) return;
    const params = new URLSearchParams(built.query);
    expect(params.get("from")).toBe("2026-12-12T00:00:00+02:00");
    expect(params.get("to")).toBe("2026-12-12T23:59:59.999+02:00");
  });
});
