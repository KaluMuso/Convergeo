// @vitest-environment jsdom

import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { VendorListingPackBoard } from "./VendorListingPackBoard";

const mocks = vi.hoisted(() => ({
  t: (key: string) => key,
  loadPending: vi.fn(),
  searchVendors: vi.fn(),
  preview: vi.fn(),
  apply: vi.fn(),
  parsePackCsvText: vi.fn(),
}));

vi.mock("next-intl", () => ({
  useTranslations: () => Object.assign(mocks.t, { has: () => true }),
}));

vi.mock("./parse-pack-csv", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./parse-pack-csv")>();
  return {
    ...actual,
    parsePackCsvText: mocks.parsePackCsvText,
  };
});

vi.mock("./pack-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./pack-api")>();
  return {
    ...actual,
    loadPendingKycPackVendors: mocks.loadPending,
    searchPackVendors: mocks.searchVendors,
    previewVendorListingPack: mocks.preview,
    applyVendorListingPack: mocks.apply,
  };
});

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const roots: ReturnType<typeof createRoot>[] = [];

const vendor = {
  vendor_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  display_name: "Pilot Shop",
  slug: "pilot-shop",
  vendor_status: "active",
};

const header = "sku,title,price_ngwee,stock_mode,condition,photo_public_ids";

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => {
    root.render(<VendorListingPackBoard locale="en" />);
  });
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 300));
  });
  return host;
}

function makeCsvFile(contents: string): File {
  return new File([contents], "pack.csv", { type: "text/csv" });
}

beforeEach(() => {
  mocks.loadPending.mockReset();
  mocks.searchVendors.mockReset();
  mocks.preview.mockReset();
  mocks.apply.mockReset();
  mocks.loadPending.mockResolvedValue([vendor]);
  mocks.searchVendors.mockResolvedValue([vendor]);
  mocks.parsePackCsvText.mockReturnValue({
    ok: true,
    rows: [
      { sku: "A", title: "One", price_ngwee: "1000", stock_mode: "tracked", condition: "new" },
    ],
  });
  Object.defineProperty(File.prototype, "text", {
    configurable: true,
    value: async () => "csv",
  });
});

afterEach(() => {
  act(() => roots.forEach((root) => root.unmount()));
  roots.length = 0;
  document.body.innerHTML = "";
});

describe("VendorListingPackBoard", () => {
  it("previews pack rows and opens confirm before apply", async () => {
    mocks.preview.mockResolvedValue({
      vendor_id: vendor.vendor_id,
      applied: false,
      total: 2,
      ok: 1,
      rejected: 1,
      rows: [
        { row: 1, sku: "A", ok: true, errors: [] },
        {
          row: 2,
          sku: "B",
          ok: false,
          errors: ["sku 'B' already exists as a active listing"],
        },
      ],
    });
    mocks.apply.mockResolvedValue({
      vendor_id: vendor.vendor_id,
      applied: true,
      total: 1,
      ok: 1,
      rejected: 0,
      rows: [{ row: 1, sku: "A", ok: true, errors: [], photos_attached: 1 }],
    });

    const host = await mount();
    const select = host.querySelector('[data-testid="vendor-pack-select"]') as HTMLSelectElement;
    await act(async () => {
      select.value = vendor.vendor_id;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });

    const fileInput = host.querySelector('[data-testid="vendor-pack-file"]') as HTMLInputElement;
    await act(async () => {
      Object.defineProperty(fileInput, "files", {
        value: [
          makeCsvFile(`${header}\nA,One,1000,tracked,new,staging/a\nB,Two,1000,tracked,new,`),
        ],
        configurable: true,
      });
      fileInput.dispatchEvent(new Event("change", { bubbles: true }));
    });

    const previewButton = host.querySelector(
      '[data-testid="vendor-pack-preview"]',
    ) as HTMLButtonElement;
    await act(async () => {
      previewButton.click();
      await Promise.resolve();
    });

    expect(host.textContent).toContain("table.blockedLive");
    expect(mocks.preview).toHaveBeenCalledOnce();

    const openConfirm = host.querySelector(
      '[data-testid="vendor-pack-open-confirm"]',
    ) as HTMLButtonElement;
    await act(async () => {
      openConfirm.click();
    });
    const confirm = document.body.querySelector(
      '[data-testid="vendor-pack-confirm-apply"]',
    ) as HTMLButtonElement;
    await act(async () => {
      confirm.click();
    });
    expect(mocks.apply).toHaveBeenCalledOnce();
    expect(host.querySelector('[data-testid="vendor-pack-result-panel"]')).toBeTruthy();
  });

  it("shows permission denied on preview 403", async () => {
    mocks.preview.mockRejectedValue(new ApiError("forbidden", "nope", { status: 403 }));
    const host = await mount();
    const select = host.querySelector('[data-testid="vendor-pack-select"]') as HTMLSelectElement;
    await act(async () => {
      select.value = vendor.vendor_id;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const fileInput = host.querySelector('[data-testid="vendor-pack-file"]') as HTMLInputElement;
    await act(async () => {
      Object.defineProperty(fileInput, "files", {
        value: [makeCsvFile(`${header}\nA,One,1000,tracked,new,`)],
        configurable: true,
      });
      fileInput.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const previewButton = host.querySelector(
      '[data-testid="vendor-pack-preview"]',
    ) as HTMLButtonElement;
    await act(async () => {
      previewButton.click();
      await Promise.resolve();
    });
    expect(host.textContent).toContain("errors.permission");
  });

  it("surfaces the over-500-rows client guard", async () => {
    mocks.parsePackCsvText.mockReturnValue({ ok: false, errorKey: "rowLimit" });
    const host = await mount();
    const select = host.querySelector('[data-testid="vendor-pack-select"]') as HTMLSelectElement;
    await act(async () => {
      select.value = vendor.vendor_id;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const fileInput = host.querySelector('[data-testid="vendor-pack-file"]') as HTMLInputElement;
    await act(async () => {
      Object.defineProperty(fileInput, "files", {
        value: [makeCsvFile("too-many")],
        configurable: true,
      });
      fileInput.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const previewButton = host.querySelector(
      '[data-testid="vendor-pack-preview"]',
    ) as HTMLButtonElement;
    await act(async () => {
      previewButton.click();
      await Promise.resolve();
    });
    expect(host.textContent).toContain("errors.parse.rowLimit");
    expect(mocks.preview).not.toHaveBeenCalled();
  });

  it("guards double submit on apply", async () => {
    let resolveApply: (value: unknown) => void = () => undefined;
    mocks.preview.mockResolvedValue({
      vendor_id: vendor.vendor_id,
      applied: false,
      total: 1,
      ok: 1,
      rejected: 0,
      rows: [{ row: 1, sku: "A", ok: true, errors: [] }],
    });
    mocks.apply.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveApply = resolve;
        }),
    );

    const host = await mount();
    const select = host.querySelector('[data-testid="vendor-pack-select"]') as HTMLSelectElement;
    await act(async () => {
      select.value = vendor.vendor_id;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const fileInput = host.querySelector('[data-testid="vendor-pack-file"]') as HTMLInputElement;
    await act(async () => {
      Object.defineProperty(fileInput, "files", {
        value: [makeCsvFile(`${header}\nA,One,1000,tracked,new,`)],
        configurable: true,
      });
      fileInput.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await act(async () => {
      (host.querySelector('[data-testid="vendor-pack-preview"]') as HTMLButtonElement).click();
      await Promise.resolve();
    });
    await act(async () => {
      (host.querySelector('[data-testid="vendor-pack-open-confirm"]') as HTMLButtonElement).click();
    });
    const confirm = document.body.querySelector(
      '[data-testid="vendor-pack-confirm-apply"]',
    ) as HTMLButtonElement;
    await act(async () => {
      confirm.click();
      confirm.click();
    });
    expect(mocks.apply).toHaveBeenCalledOnce();
    await act(async () => {
      resolveApply({
        vendor_id: vendor.vendor_id,
        applied: true,
        total: 1,
        ok: 1,
        rejected: 0,
        rows: [{ row: 1, sku: "A", ok: true, errors: [] }],
      });
    });
  });

  it("downloads the template without calling the API (vendor-only endpoint 403s for admins)", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const createUrl = vi.fn(() => "blob:template");
    const revokeUrl = vi.fn();
    Object.assign(URL, { createObjectURL: createUrl, revokeObjectURL: revokeUrl });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const host = await mount();
    const button = host.querySelector<HTMLButtonElement>('[data-testid="vendor-pack-template"]');
    expect(button).not.toBeNull();
    await act(async () => {
      button?.click();
    });

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(revokeUrl).toHaveBeenCalledWith("blob:template");
    expect(host.textContent).not.toContain("errors.template");
    expect(host.querySelector('[data-testid="vendor-pack-flow-error"]')).toBeNull();

    fetchSpy.mockRestore();
    clickSpy.mockRestore();
  });
});
