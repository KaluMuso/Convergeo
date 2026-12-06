// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => cleanup());

import {
  CouponManager,
  kwachaToNgwee,
  percentToBps,
  type CouponManagerLabels,
} from "./coupon-manager";

const labels = new Proxy({ errors: { generic: "generic", amount: "bad amount" } } as never, {
  get: (target: Record<string, unknown>, key: string) => target[key] ?? key,
}) as CouponManagerLabels;

describe("coupon money parsing", () => {
  it("converts Kwacha to integer ngwee without floats", () => {
    expect(kwachaToNgwee("20")).toBe(2_000);
    expect(kwachaToNgwee("12.5")).toBe(1_250);
    expect(kwachaToNgwee("K1,234.56")).toBe(123_456);
    expect(kwachaToNgwee("0.1")).toBe(10);
    expect(kwachaToNgwee("1.234")).toBeNull();
    expect(kwachaToNgwee("-5")).toBeNull();
  });

  it("converts percent to basis points", () => {
    expect(percentToBps("10")).toBe(1_000);
    expect(percentToBps("12.5%")).toBe(1_250);
    expect(percentToBps("0")).toBeNull();
    expect(percentToBps("101")).toBeNull();
  });
});

const OWN_LISTINGS = [
  { id: "lst-own-1", title: "Solar lamp", status: "active" },
  { id: "lst-own-2", title: "USB cable", status: "active" },
];

const OTHER_VENDOR_LISTINGS = [{ id: "lst-rival", title: "Solar lamp rival", status: "active" }];

describe("CouponManager", () => {
  it("loads vendor listings for the picker and posts the chosen listing id", async () => {
    const request = vi.fn(async (path: string, init?: RequestInit) => {
      if (path === "/vendor/listings") return OWN_LISTINGS;
      if (init?.method === "POST") return { id: "c2" };
      return { coupons: [] };
    });
    render(
      <CouponManager
        mode="vendor"
        locale="en"
        labels={labels}
        basePath="/vendor/coupons"
        request={request as never}
      />,
    );
    fireEvent.change(screen.getByLabelText("scope"), { target: { value: "listing" } });
    await waitFor(() =>
      expect(request).toHaveBeenCalledWith("/vendor/listings", expect.any(Object)),
    );
    await waitFor(() => expect(screen.getByTestId("coupon-listing-picker")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Solar lamp" }));
    expect(screen.getByTestId("coupon-listing-id")).toHaveValue("lst-own-1");
    fireEvent.change(screen.getByLabelText("code", { exact: false }), {
      target: { value: "lamp10" },
    });
    fireEvent.change(screen.getByLabelText("percent", { exact: false }), {
      target: { value: "10" },
    });
    fireEvent.click(screen.getByRole("button", { name: "create" }));
    await waitFor(() =>
      expect(request).toHaveBeenCalledWith(
        "/vendor/coupons",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const post = request.mock.calls.find(([, init]) => init?.method === "POST");
    const body = JSON.parse(String(post?.[1]?.body));
    expect(body).toMatchObject({
      scope: "listing",
      scope_id: "lst-own-1",
      percent_bps: 1_000,
    });
    expect(screen.queryByRole("button", { name: "Solar lamp rival" })).toBeNull();
  });

  it("keeps create form and listing picker on solid surfaces (no glass)", () => {
    render(
      <CouponManager
        mode="vendor"
        locale="en"
        labels={labels}
        basePath="/vendor/coupons"
        request={vi.fn(async () => ({ coupons: [] })) as never}
      />,
    );
    const form = document.querySelector("form");
    expect(form?.className).toContain("bg-surface");
    expect(form?.className).not.toContain("v-glass");
  });

  it("only offers listings returned from the vendor listings endpoint", async () => {
    const request = vi.fn(async (path: string) => {
      if (path === "/vendor/listings") return OWN_LISTINGS;
      return { coupons: [] };
    });
    render(
      <CouponManager
        mode="vendor"
        locale="en"
        labels={labels}
        basePath="/vendor/coupons"
        request={request as never}
      />,
    );
    fireEvent.change(screen.getByLabelText("scope"), { target: { value: "listing" } });
    await waitFor(() =>
      expect(request).toHaveBeenCalledWith("/vendor/listings", expect.anything()),
    );
    await waitFor(() => expect(screen.getByText("Solar lamp")).toBeInTheDocument());
    expect(screen.getByText("USB cable")).toBeInTheDocument();
    for (const row of OTHER_VENDOR_LISTINGS) {
      expect(screen.queryByText(row.title)).toBeNull();
    }
    expect(request.mock.calls.every(([calledPath]) => calledPath !== "/catalog/listings")).toBe(
      true,
    );
  });

  it("sends integer ngwee and a vendor scope", async () => {
    const request = vi.fn(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") return { id: "c1" };
      void path;
      return { coupons: [] };
    });
    render(
      <CouponManager
        mode="vendor"
        locale="en"
        labels={labels}
        basePath="/vendor/coupons"
        request={request as never}
      />,
    );
    fireEvent.change(screen.getByLabelText("code", { exact: false }), {
      target: { value: "shop20" },
    });
    fireEvent.change(screen.getByLabelText("kind"), { target: { value: "fixed" } });
    fireEvent.change(screen.getByLabelText("amount", { exact: false }), {
      target: { value: "20.50" },
    });
    fireEvent.click(screen.getByRole("button", { name: "create" }));
    await waitFor(() =>
      expect(request).toHaveBeenCalledWith(
        "/vendor/coupons",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const post = request.mock.calls.find(([, init]) => init?.method === "POST");
    const body = JSON.parse(String(post?.[1]?.body));
    expect(body).toMatchObject({
      code: "SHOP20",
      kind: "fixed",
      amount_ngwee: 2_050,
      percent_bps: null,
      scope: "vendor",
      scope_id: null,
      per_user_limit: 1,
    });
  });
});
