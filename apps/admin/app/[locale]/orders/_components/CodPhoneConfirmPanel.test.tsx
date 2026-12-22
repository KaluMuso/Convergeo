// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";

import { AdminPermissionsContext } from "../../../../lib/roles-api";

import { CodPhoneConfirmPanel } from "./CodPhoneConfirmPanel";

import type { OrderDetail } from "./api";

vi.mock("next-intl", () => ({
  useFormatter: () => ({
    dateTime: () => "15 Jun 2026, 16:30",
  }),
  useTranslations: () => (key: string) => key,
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
    expect(
      host.querySelector('[data-testid="cod-phone-confirm-button"]'),
    ).not.toBeNull();
  });

  it("hides confirm button without permission", async () => {
    const host = await mount(baseOrder, ["finance.read"]);
    expect(
      host.querySelector('[data-testid="cod-phone-confirm-button"]'),
    ).toBeNull();
  });

  it("shows timestamp when already confirmed", async () => {
    const host = await mount({
      ...baseOrder,
      cod_phone_confirmed_at: "2026-06-15T14:30:00.000Z",
    });
    expect(
      host.querySelector('[data-testid="cod-phone-confirmed-at"]'),
    ).not.toBeNull();
    expect(
      host.querySelector('[data-testid="cod-phone-confirm-button"]'),
    ).toBeNull();
  });
});
