// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CodPhoneCallActions } from "./CodPhoneCallActions";

const request = vi.hoisted(() => vi.fn());
vi.mock("next-intl", () => ({
  useFormatter: () => ({ dateTime: () => "15 Jun 2026, 16:30" }),
  useTranslations: () => (key: string, values?: { count?: number }) =>
    values?.count ? `${key}:${values.count}` : key,
}));
vi.mock("./api", () => ({ ordersApi: { request } }));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

let host: HTMLDivElement;
let root: Root;
const onChanged = vi.fn();

async function mount(status: string, confirmed: boolean) {
  await act(async () =>
    root.render(
      <CodPhoneCallActions
        orderId="o-1"
        status={status}
        confirmed={confirmed}
        onChanged={onChanged}
      />,
    ),
  );
}

const find = (id: string) => host.querySelector<HTMLElement>(`[data-testid="${id}"]`);
const press = (id: string) => act(async () => find(id)!.click());

beforeEach(() => {
  request.mockReset();
  onChanged.mockReset();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

describe("CodPhoneCallActions", () => {
  it("records a call nobody answered and shows how many there were", async () => {
    request.mockResolvedValueOnce({ no_answer_count: 0, last_no_answer_at: null });
    await mount("confirmed", false);
    expect(find("cod-phone-no-answer-count")).toBeNull();
    request.mockResolvedValueOnce({
      no_answer_count: 1,
      last_no_answer_at: "2026-06-15T14:30:00Z",
    });
    await press("cod-phone-no-answer");
    expect(request).toHaveBeenLastCalledWith("/admin/orders/o-1/cod/phone-no-answer", {
      method: "POST",
      body: "{}",
    });
    expect(find("cod-phone-no-answer-count")?.textContent).toBe("noAnswerCount:1");
  });

  it("undoes a confirmation only after a second press", async () => {
    await mount("processing", true);
    expect(request).not.toHaveBeenCalled();
    await press("cod-phone-undo");
    expect(request).not.toHaveBeenCalled();
    request.mockResolvedValueOnce({ undone: true });
    await press("cod-phone-undo-yes");
    expect(request).toHaveBeenCalledWith("/admin/orders/o-1/cod/undo-confirm-phone", {
      method: "POST",
      body: "{}",
    });
    expect(onChanged).toHaveBeenCalledOnce();
  });

  it("asks to cancel a booked courier before the undo", async () => {
    await mount("ready", true);
    await press("cod-phone-undo");
    request.mockRejectedValueOnce(
      new ApiError("cod_phone_undo_courier_booked", "A courier is booked", { status: 409 }),
    );
    await press("cod-phone-undo-yes");
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("courierBooked");
  });

  it("says the order was confirmed again, reloads it and asks before another undo", async () => {
    await mount("ready", true);
    await press("cod-phone-undo");
    request.mockRejectedValueOnce(
      new ApiError("cod_phone_confirmed_again", "Confirmed again", { status: 409 }),
    );
    await press("cod-phone-undo-yes");
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("confirmedAgain");
    expect(onChanged).toHaveBeenCalledOnce();
    expect(find("cod-phone-undo-yes")).toBeNull();
    expect(find("cod-phone-undo")).not.toBeNull();
  });

  it.each([
    ["cod_phone_confirm_own_shop", "ownShop"],
    ["cod_phone_confirm_phone_needed", "phoneNeeded"],
  ])("says why the own-shop check refused the call (%s)", async (code, message) => {
    await mount("ready", true);
    await press("cod-phone-undo");
    request.mockRejectedValueOnce(new ApiError(code, "Refused", { status: 403 }));
    await press("cod-phone-undo-yes");
    expect(host.querySelector('[role="alert"]')?.textContent).toBe(message);
  });

  it("says when the undo failed, and offers nothing once the order was sent", async () => {
    await mount("ready", true);
    await press("cod-phone-undo");
    request.mockRejectedValueOnce(new Error("too late"));
    await press("cod-phone-undo-yes");
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("failure");
    expect(onChanged).not.toHaveBeenCalled();
    await mount("shipped", true);
    expect(host.textContent).toBe("");
  });
});
