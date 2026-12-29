// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";

import { AdminPermissionsContext } from "../../../../lib/roles-api";

import { ordersApi } from "./api";
import { CodPhoneConfirmPanel } from "./CodPhoneConfirmPanel";

import type { OrderDetail } from "./api";

vi.mock("next-intl", () => ({
  useLocale: () => "en",
  useTranslations: () => (key: string, values?: { at?: string }) =>
    values?.at ? `${key}:${values.at}` : key,
}));
vi.mock("./api", () => ({
  ordersApi: { request: vi.fn().mockResolvedValue({}) },
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const baseOrder = {
  id: "30303030-3030-3030-3030-303030303030",
  cod: true,
  cod_phone_confirmed_at: null,
  cod_phone_confirmed_by: null,
} as OrderDetail;

async function mount(
  order: OrderDetail = baseOrder,
  permissions = ["logistics.manage"] as string[],
) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(
      <AdminPermissionsContext.Provider
        value={{
          permissions,
          unrestricted: false,
          can_manage_roles: false,
        }}
      >
        <CodPhoneConfirmPanel order={order} onConfirmed={vi.fn()} />
      </AdminPermissionsContext.Provider>,
    );
  });
  return host;
}

describe("CodPhoneConfirmPanel", () => {
  it("shows confirm button for logistics role when pending", async () => {
    const host = await mount();
    expect(host.querySelector('[data-testid="cod-phone-confirm-button"]')).not.toBeNull();
  });

  it("hides confirm button without permission", async () => {
    const host = await mount(baseOrder, ["finance.read"]);
    expect(host.querySelector('[data-testid="cod-phone-confirm-button"]')).toBeNull();
  });

  it("shows timestamp when already confirmed", async () => {
    const host = await mount({
      ...baseOrder,
      cod_phone_confirmed_at: "2026-06-15T14:30:00.000Z",
    });
    expect(host.querySelector('[data-testid="cod-phone-confirmed-at"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="cod-phone-confirm-button"]')).toBeNull();
  });

  it("renders the confirmation time on the Lusaka calendar, not the browser zone", async () => {
    const host = await mount({
      ...baseOrder,
      cod_phone_confirmed_at: "2026-12-11T23:30:00.000Z",
    });
    expect(host.querySelector('[data-testid="cod-phone-confirmed-at"]')?.textContent).toBe(
      "confirmed:Sat, 12 Dec, 01:30",
    );
  });

  it("shows the checkout phone, labelled as unverified, to an admin who can confirm", async () => {
    const host = await mount({
      ...baseOrder,
      checkout_contact_phone: "+260977123456",
    });
    const phone = host.querySelector('[data-testid="cod-checkout-phone"]');
    expect(phone?.textContent).toContain("checkoutPhoneLabel");
    expect(phone?.textContent).toContain("+260977123456");
    expect(phone?.querySelector("a")?.getAttribute("href")).toBe("tel:+260977123456");
  });

  it("says plainly when no phone was typed at checkout", async () => {
    const host = await mount(baseOrder);
    expect(host.querySelector('[data-testid="cod-checkout-phone"]')?.textContent).toContain(
      "checkoutPhoneMissing",
    );
  });

  it("does not show the checkout phone to an admin who cannot confirm", async () => {
    const host = await mount({ ...baseOrder, checkout_contact_phone: "+260977123456" }, [
      "finance.read",
    ]);
    expect(host.querySelector('[data-testid="cod-checkout-phone"]')).toBeNull();
    expect(host.textContent).not.toContain("+260977123456");
  });

  it("hides the checkout phone once the call is confirmed", async () => {
    const host = await mount({
      ...baseOrder,
      cod_phone_confirmed_at: "2026-06-15T14:30:00.000Z",
      checkout_contact_phone: "+260977123456",
    });
    expect(host.querySelector('[data-testid="cod-checkout-phone"]')).toBeNull();
  });

  it.each([
    ["cod_phone_confirm_own_shop", "ownShop"],
    ["cod_phone_confirm_phone_needed", "phoneNeeded"],
  ])("explains a %s refusal", async (code, key) => {
    const { ApiError } = await import("@vergeo/config");
    vi.mocked(ordersApi.request).mockRejectedValueOnce(
      Object.assign(Object.create(ApiError.prototype), { code, status: 403 }),
    );
    const host = await mount();
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="cod-phone-confirm-button"]')?.click();
    });
    expect(host.textContent).toContain(key);
  });
});
