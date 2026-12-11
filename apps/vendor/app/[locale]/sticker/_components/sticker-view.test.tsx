// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StickerView } from "./sticker-view";

import type { VendorProfile } from "../../profile/_lib/profile-client";

const mocks = vi.hoisted(() => ({
  session: { access_token: "t" } as { access_token: string } | null,
  profile: null as unknown,
}));

vi.mock("next/navigation", () => ({ useParams: () => ({ locale: "en" }) }));
vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, string>) =>
    values ? `${key}:${Object.values(values).join("|")}` : key,
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));
vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: mocks.session, loading: false }),
}));
vi.mock("../../profile/_lib/profile-client", () => ({
  createProfileClient: () => ({ getProfile: vi.fn(async () => mocks.profile) }),
}));

const PROFILE = {
  vendor_id: "v1",
  slug: "my-shop",
  display_name: "My Shop",
  status: "active",
} as VendorProfile;

afterEach(() => {
  cleanup();
  mocks.session = { access_token: "t" };
  mocks.profile = null;
});

describe("StickerView", () => {
  it("renders the sheet with the QR, shop name and the readable address", async () => {
    mocks.profile = PROFILE;
    render(<StickerView />);
    const sheet = await screen.findByTestId("sticker-sheet");
    expect(sheet).toHaveAttribute("data-size", "a5");
    expect(sheet).toHaveTextContent("My Shop");
    expect(sheet.querySelector("svg[role='img']")).not.toBeNull();
    expect(screen.getByTestId("sticker-address")).toHaveTextContent("/en/v/my-shop");
    expect(screen.getByTestId("sticker-address").textContent).not.toContain("utm_source");
  });

  it("switches to the A6 size", async () => {
    mocks.profile = PROFILE;
    render(<StickerView />);
    await screen.findByTestId("sticker-sheet");
    fireEvent.click(screen.getByTestId("sticker-size-a6"));
    expect(screen.getByTestId("sticker-sheet")).toHaveAttribute("data-size", "a6");
  });

  it("refuses to print for a shop that is not active", async () => {
    mocks.profile = { ...PROFILE, status: "suspended" };
    render(<StickerView />);
    await waitFor(() => expect(screen.getByTestId("sticker-not-ready")).toBeInTheDocument());
    expect(screen.queryByTestId("sticker-sheet")).toBeNull();
  });
});
