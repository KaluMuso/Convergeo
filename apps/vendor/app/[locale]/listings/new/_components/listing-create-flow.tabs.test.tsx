// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { ListingCreateFlow } from "./listing-create-flow";

const mocks = vi.hoisted(() => ({
  canPickClass: false,
  account: "owner",
  shop: "store",
  signedIn: true,
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: mocks.signedIn ? { user: { id: mocks.account }, access_token: "secret-token" } : null,
    loading: false,
  }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }) }));
vi.mock("../../_lib/listing-class-admin", () => ({
  useCanPickListingProductClass: () => mocks.canPickClass,
}));
vi.mock("../../../onboarding/_lib/kyc-client", () => ({
  createKycClient: () => ({
    getApplication: () =>
      Promise.resolve({
        vendor_id: mocks.shop,
        nrc_path: "private-id",
        selfie_path: "private-photo",
        kyc_tier: 1,
        kyc_status: "approved",
      }),
  }),
}));

vi.mock("../_lib/listing-client", () => ({
  createListingClient: () => ({
    listCategories: async () => [],
    suggestProducts: async () => [{ entity_id: "item", title: "Clay pot" }],
    getCanonicalPreview: async () => ({
      name: "Clay pot",
      product_class: "A",
      spec: {},
      category_name: "Home",
      commission: { rate_bps: 500, rate_percent: 5 },
    }),
    createListing: async () => ({ listing_id: "created", status: "live" }),
  }),
}));
vi.mock("./photo-draft-panel", () => ({ PhotoDraftPanel: () => null }));

function flow() {
  return (
    <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages, common: {} }}>
      <ListingCreateFlow locale="en" />
    </NextIntlClientProvider>
  );
}

async function renderFlow() {
  render(flow());
  await screen.findByRole("tablist");
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  mocks.account = "owner";
  mocks.shop = "store";
  mocks.signedIn = true;
  mocks.canPickClass = false;
});

describe("ListingCreateFlow tabs", () => {
  it("does not show the One-off item tab to a normal shop", async () => {
    await renderFlow();
    expect(
      screen.queryByRole("tab", { name: vendorMessages.listings.tabs.quickList }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: vendorMessages.listings.tabs.attach })).toBeVisible();
  });

  it("still shows it to staff who can pick a product class", async () => {
    mocks.canPickClass = true;
    await renderFlow();
    expect(
      screen.getByRole("tab", { name: vendorMessages.listings.tabs.quickList }),
    ).toBeInTheDocument();
  });
});

const copy = vendorMessages.listings;
async function enterProduct() {
  await renderFlow();
  fireEvent.click(screen.getByRole("tab", { name: copy.tabs.newCanonical }));
  const name = await screen.findByPlaceholderText(copy.newCanonical.namePlaceholder);
  fireEvent.change(name, { target: { value: "Blue pottery" } });
  expect(name).toHaveValue("Blue pottery");
}

describe("Add product on this device", () => {
  it("restores typed text only after Continue and leaves credentials and identity evidence out", async () => {
    await enterProduct();
    cleanup();
    const stored = JSON.stringify(localStorage);
    expect(stored).toContain("Blue pottery");
    expect(stored).not.toMatch(/secret-token|private-id|private-photo/);
    render(flow());
    const resume = await screen.findByRole("button", { name: copy.localDraft.continue });
    expect(screen.queryByDisplayValue("Blue pottery")).toBeNull();
    fireEvent.click(resume);
    expect(await screen.findByDisplayValue("Blue pottery")).toBeVisible();
  });

  it.each(["account", "shop"] as const)("isolates another %s", async (key) => {
    await enterProduct();
    cleanup();
    mocks[key] = "other";
    await renderFlow();
    expect(screen.queryByText(copy.localDraft.prompt)).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: copy.tabs.newCanonical }));
    expect(await screen.findByPlaceholderText(copy.newCanonical.namePlaceholder)).toHaveValue("");
  });

  it("restores catalog inputs and clears them after a successful save", async () => {
    await renderFlow();
    fireEvent.change(screen.getByPlaceholderText(copy.attach.searchPlaceholder), {
      target: { value: "Clay" },
    });
    fireEvent.click(await screen.findByRole("option", { name: "Clay pot" }));
    fireEvent.change(await screen.findByLabelText(copy.fields.priceLabel), {
      target: { value: "24.50" },
    });
    cleanup();
    render(flow());
    fireEvent.click(await screen.findByRole("button", { name: copy.localDraft.continue }));
    expect(await screen.findByLabelText(copy.fields.priceLabel)).toHaveValue("24.50");
    fireEvent.click(screen.getByRole("button", { name: copy.attach.publish }));
    expect(await screen.findByText(copy.success.live)).toBeVisible();
    expect(localStorage.length).toBe(0);
  });

  it("does not persist when the shop is unknown", async () => {
    mocks.shop = "";
    await enterProduct();
    expect(localStorage.length).toBe(0);
  });

  it("ignores a malformed draft and allows a fresh start", async () => {
    await enterProduct();
    cleanup();
    const key = localStorage.key(0)!;
    localStorage.setItem(
      key,
      JSON.stringify({ savedAt: Date.now(), draft: { tab: "new_canonical", details: [null] } }),
    );
    await renderFlow();
    expect(localStorage.getItem(key)).toBeNull();
  });

  it("discards on Start again", async () => {
    await enterProduct();
    cleanup();
    render(flow());
    fireEvent.click(await screen.findByRole("button", { name: copy.localDraft.restart }));
    expect(await screen.findByRole("tablist")).toBeVisible();
    expect(localStorage.length).toBe(0);
  });

  it("removes a seven-day-old draft", async () => {
    await enterProduct();
    cleanup();
    vi.spyOn(Date, "now").mockReturnValue(Date.now() + 7 * 86400000);
    await renderFlow();
    expect(localStorage.length).toBe(0);
  });

  it("clears the current shop when sign-out is observed", async () => {
    const view = render(flow());
    const input = await screen.findByPlaceholderText(copy.attach.searchPlaceholder);
    fireEvent.change(input, { target: { value: "pottery" } });
    expect(localStorage.length).toBe(1);
    mocks.signedIn = false;
    view.rerender(flow());
    expect(localStorage.length).toBe(0);
  });

  it.each(["getItem", "setItem"] as const)("keeps editing when %s throws", async (method) => {
    vi.spyOn(Storage.prototype, method).mockImplementation(() => {
      throw new DOMException();
    });
    await enterProduct();
  });
});
