// @vitest-environment jsdom
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { VendorNav } from "./vendor-nav";

import type { VendorNavCapabilities } from "../../../lib/nav-capabilities";

vi.mock("next/navigation", () => ({ usePathname: () => "/en/orders" }));
vi.mock("next-intl", () => ({ useTranslations: () => (key: string) => key }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

import { VENDOR_NAV_GROUPS, flattenVendorNavItems } from "./vendor-nav-config";

const ALL = Object.fromEntries(
  flattenVendorNavItems(VENDOR_NAV_GROUPS).map((i) => [i.key, true]),
) as unknown as VendorNavCapabilities;

describe("VendorNav solid chrome", () => {
  it("renders the desktop sidebar and the mobile bottom bar as solid chrome, never glass", () => {
    const { container } = render(<VendorNav locale="en" capabilities={ALL} />);
    const sidebar = container.querySelector("nav.v-chrome--side");
    expect(sidebar).not.toBeNull();
    const bottom = container.querySelector(".v-chrome--bottom");
    expect(bottom).not.toBeNull();
    expect(container.querySelector(".v-glass")).toBeNull();
  });
});
