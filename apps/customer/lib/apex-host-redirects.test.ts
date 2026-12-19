import { describe, expect, it } from "vitest";

import {
  apexHostRedirects,
  CUSTOMER_APEX_HOST,
  CUSTOMER_CANONICAL_HOST,
} from "./apex-host-redirects";

describe("apexHostRedirects", () => {
  const rules = apexHostRedirects();

  it("declares four ordered rules scoped to the apex host only", () => {
    expect(rules).toHaveLength(4);
    for (const rule of rules) {
      expect(rule.has).toEqual([{ type: "host", value: CUSTOMER_APEX_HOST }]);
      expect(rule.permanent).toBe(true);
    }
  });

  it("maps apex / to canonical /en in one hop", () => {
    const [root] = rules;
    expect(root).toBeDefined();
    expect(root!.source).toBe("/");
    expect(root!.destination).toBe(`https://${CUSTOMER_CANONICAL_HOST}/en`);
  });

  it("preserves locale-prefixed paths on the canonical host", () => {
    const localePath = rules.find((r) => r.source.includes(":path*"));
    expect(localePath?.destination).toBe(`https://${CUSTOMER_CANONICAL_HOST}/:locale/:path*`);
  });

  it("prefixes locale-less apex paths with /en on the canonical host", () => {
    const barePath = rules.at(-1);
    expect(barePath).toBeDefined();
    expect(barePath!.source).toBe("/:path+");
    expect(barePath!.destination).toBe(`https://${CUSTOMER_CANONICAL_HOST}/en/:path*`);
  });
});
