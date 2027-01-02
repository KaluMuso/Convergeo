// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FlagList } from "./FlagList";

import type { BranchFlag } from "./api";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

let unrestricted = true;

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("../../../../lib/roles-api", () => ({
  useAdminPermissions: () => ({ unrestricted }),
}));
vi.mock("./api", () => ({ branchesApi: { request: vi.fn() }, decisionErrorKey: () => "error" }));

let root: Root | undefined;
let host: HTMLDivElement | undefined;

async function buttons(flag: Pick<BranchFlag, "status" | "kind">) {
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  const row = { id: "f-1", vendor_id: "v-1", score: 1, details: {}, ...flag } as BranchFlag;
  await act(async () => root!.render(<FlagList flags={[row]} onResolved={vi.fn()} />));
  return Array.from(host.querySelectorAll("button")).map((button) => button.textContent);
}

afterEach(async () => {
  unrestricted = true;
  await act(async () => root?.unmount());
  host?.remove();
});

describe("FlagList", () => {
  it("offers both answers while a flag is open", async () => {
    expect(await buttons({ status: "open", kind: "name_similar" })).toEqual([
      "branches.flags.clear",
      "branches.flags.confirm",
    ]);
  });

  it("lets a full admin take back a confirmed duplicate", async () => {
    expect(await buttons({ status: "confirmed", kind: "name_similar" })).toEqual([
      "branches.flags.clear",
    ]);
  });

  it("offers nothing more on a confirmed payout flag or to other reviewers", async () => {
    expect(await buttons({ status: "confirmed", kind: "payout_shared_same_owner" })).toEqual([]);
    await act(async () => root?.unmount());
    unrestricted = false;
    expect(await buttons({ status: "confirmed", kind: "name_similar" })).toEqual([]);
  });
});
