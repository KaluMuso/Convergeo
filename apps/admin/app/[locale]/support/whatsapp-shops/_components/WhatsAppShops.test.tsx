// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import adminMessages from "../../../../../../../packages/i18n/messages/en/admin.json";

import { WhatsAppShops } from "./WhatsAppShops";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.hoisted(() => vi.fn());
vi.mock("../../../../../lib/roles-api", () => ({ rolesApi: { request } }));

const shop = {
  vendor_id: "v1",
  name: "Banda Hardware",
  open: true,
  owner_phone_last4: "0001",
  bound: false,
  phone_last4: null as string | null,
  bound_at: null as string | null,
  matches_owner: false,
};
const connected = {
  ...shop,
  bound: true,
  phone_last4: "0001",
  bound_at: "2026-12-22T10:00:00Z",
  matches_owner: true,
};

let root: Root | null = null;

const text = () => document.body.textContent ?? "";
const alertText = () => document.querySelector("[role=alert]")?.textContent;

async function show() {
  document.body.replaceChildren(document.createElement("div"));
  root = createRoot(document.body.firstElementChild as HTMLElement);
  await act(async () => {
    root?.render(
      <NextIntlClientProvider locale="en" messages={{ admin: adminMessages }}>
        <WhatsAppShops locale="en" />
      </NextIntlClientProvider>,
    );
  });
}

async function press(name: string) {
  const found = [...document.querySelectorAll("button")].find((one) => one.textContent === name);
  if (!found) throw new Error(`no button "${name}"`);
  await act(async () => found.click());
}

async function type(value: string) {
  const input = document.querySelector<HTMLInputElement>("input[inputmode=tel]");
  if (!input) throw new Error("no phone field");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

beforeEach(() => request.mockReset());
afterEach(async () => {
  await act(async () => root?.unmount());
});

describe("WhatsAppShops", () => {
  it("connects the number the admin types and shows the new state", async () => {
    request
      .mockResolvedValueOnce({ shops: [shop], more: false })
      .mockResolvedValueOnce({})
      .mockResolvedValueOnce({ shops: [connected], more: false });
    await show();
    expect(text()).toContain("The owner's confirmed phone ends in 0001.");
    await press("Connect number");
    await type("+260970000001");
    await press("Connect");
    expect(request.mock.calls[1]).toEqual([
      "/admin/vendors/v1/whatsapp-number",
      { method: "PUT", body: JSON.stringify({ phone: "+260970000001" }) },
    ]);
    expect(text()).toContain("Banda Hardware is connected.");
    expect(text()).toContain("Connected: number ending in 0001");
    expect(document.querySelector("input[inputmode=tel]")).toBeNull();
  });

  it("refuses a short number without asking the server", async () => {
    request.mockResolvedValueOnce({ shops: [shop], more: false });
    await show();
    await press("Connect number");
    await type("0970000001");
    await press("Connect");
    expect(alertText()).toBe("Enter the full number, starting with +260.");
    expect(request).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["whatsapp_number_mismatch", 422, "This is not the owner's confirmed phone."],
    ["whatsapp_number_taken", 409, "already connected to another shop"],
    ["something_else", 500, "That did not work."],
  ])("says what went wrong (%s) and keeps the form", async (code, status, message) => {
    request
      .mockResolvedValueOnce({ shops: [shop], more: false })
      .mockRejectedValueOnce(new ApiError(code, "x", { status }));
    await show();
    await press("Connect number");
    await type("+260970000005");
    await press("Connect");
    expect(alertText()).toContain(message);
    expect(document.querySelector("input[inputmode=tel]")).not.toBeNull();
  });

  it("asks before it disconnects", async () => {
    request
      .mockResolvedValueOnce({ shops: [connected], more: false })
      .mockResolvedValueOnce({})
      .mockResolvedValueOnce({ shops: [shop], more: false });
    await show();
    expect(text()).not.toContain("Connect number");
    await press("Disconnect");
    expect(request).toHaveBeenCalledTimes(1);
    await press("Yes, disconnect");
    expect(request.mock.calls[1]).toEqual([
      "/admin/vendors/v1/whatsapp-number",
      { method: "DELETE" },
    ]);
    expect(text()).toContain("Not connected");
  });

  it("warns when the owner's phone has changed", async () => {
    const moved = { ...connected, owner_phone_last4: "0009", matches_owner: false };
    request.mockResolvedValueOnce({ shops: [moved], more: false });
    await show();
    expect(text()).toContain("the number ending in 0001 no longer works");
    expect(text()).toContain("Connect number");
  });

  it("lets the number of a closed shop go, but connects none", async () => {
    request.mockResolvedValueOnce({ shops: [{ ...connected, open: false }], more: false });
    await show();
    expect(text()).toContain("This shop is not open yet or is suspended");
    expect(text()).toContain("The number ending in 0001 is still kept for this shop.");
    expect(text()).toContain("Disconnect");
    expect(text()).not.toContain("Connect number");
  });

  it("reloads the page on screen when the admin moved on while it was saving", async () => {
    let saved: (value: unknown) => void = () => undefined;
    request
      .mockResolvedValueOnce({ shops: [connected], more: true })
      .mockReturnValueOnce(new Promise((resolve) => (saved = resolve)))
      .mockResolvedValue({ shops: [{ ...shop, vendor_id: "v2", name: "Page two" }], more: false });
    await show();
    await press("Disconnect");
    await press("Yes, disconnect");
    await press("Next");
    await act(async () => saved({}));
    const lists = request.mock.calls.map(([path]) => path).filter((path) => path.includes("page="));
    expect(lists.at(-1)).toBe("/admin/whatsapp-shops?q=&page=2");
    expect(text()).toContain("Page two");
  });

  it("offers no form when the owner has no confirmed phone", async () => {
    request.mockResolvedValueOnce({ shops: [{ ...shop, owner_phone_last4: null }], more: false });
    await show();
    expect(text()).toContain("The owner has no confirmed phone yet.");
    expect(text()).not.toContain("Connect number");
  });

  it("tells a person without access who can do this", async () => {
    request.mockRejectedValueOnce(new ApiError("forbidden", "x", { status: 403 }));
    await show();
    expect(text()).toContain("Only a full admin can see and connect shop numbers.");
  });
});
