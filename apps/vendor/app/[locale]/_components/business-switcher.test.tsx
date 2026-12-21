// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BusinessSwitcher } from "./business-switcher";

import type { Root } from "react-dom/client";

const list = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" } }),
}));
vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));
vi.mock("next/link", () => ({
  default: ({ children, className }: { children: React.ReactNode; className?: string }) => (
    <a className={className}>{children}</a>
  ),
}));
vi.mock("../businesses/_lib/businesses-client", () => ({
  PRIMARY_BRANCH: "primary",
  installActingBranchHeader: vi.fn(),
  readActingBranch: () => "primary",
  writeActingBranch: vi.fn(),
  createBusinessesClient: () => ({ list }),
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

let root: Root | undefined;
let host: HTMLDivElement | undefined;

beforeEach(() => {
  list.mockResolvedValue({
    enabled: true,
    businesses: [
      {
        id: "b1",
        legal_name: "Acme",
        branches: [
          {
            id: "shop-a",
            display_name: "Shop A",
            branch_status: "approved",
            is_primary: true,
          },
          {
            id: "shop-b",
            display_name: "Shop B",
            branch_status: "approved",
            is_primary: false,
          },
        ],
      },
    ],
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  host?.remove();
});

describe("BusinessSwitcher tap targets", () => {
  it("uses 44px minimum height on select and manage link", async () => {
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => root!.render(<BusinessSwitcher locale="en" />));
    await act(async () => {
      await Promise.resolve();
    });
    const select = host.querySelector("select");
    const link = host.querySelector("a");
    expect(select?.classList.contains("min-h-11")).toBe(true);
    expect(link?.classList.contains("min-h-11")).toBe(true);
  });
});
