// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ModerationDestinations } from "./moderation-destinations";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const permissions = vi.hoisted(() => ({
  value: null as { unrestricted: boolean; permissions: string[] } | null,
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));
vi.mock("../../../lib/roles-api", () => ({
  useAdminPermissions: () => permissions.value,
}));
vi.mock("../_components/admin-hub-card", () => ({
  AdminHubCard: ({ href, title }: { href: string; title: string }) => (
    <a href={href} className="min-h-11">
      {title}
    </a>
  ),
}));

const destinations = [
  { key: "products", href: "/en/moderation/products", title: "Dupes", body: "Body" },
] as const;

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<ModerationDestinations destinations={destinations} />);
  });
}

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
  permissions.value = null;
});

describe("ModerationDestinations", () => {
  it("shows loading while permissions resolve", async () => {
    permissions.value = null;
    await mount();
    expect(document.body.querySelector("[data-testid='admin-loading']")).toBeTruthy();
  });

  it("shows empty state without products.manage", async () => {
    permissions.value = { unrestricted: false, permissions: [] };
    await mount();
    expect(document.body.querySelector("[data-testid='admin-empty']")).toBeTruthy();
    expect(document.body.textContent).toContain("emptyPermissionTitle");
  });

  it("lists destinations for moderators", async () => {
    permissions.value = { unrestricted: true, permissions: ["products.manage"] };
    await mount();
    expect(document.body.querySelector("[data-testid='moderation-destinations']")).toBeTruthy();
    expect(document.body.textContent).toContain("Dupes");
  });
});
