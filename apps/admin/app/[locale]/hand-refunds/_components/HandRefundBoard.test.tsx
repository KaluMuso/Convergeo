// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HandRefundBoard } from "./HandRefundBoard";

const request = vi.fn();
const notifySuccess = vi.fn();

// Stable translator identity: the board reloads when `t` changes.
const translate = (key: string, values?: Record<string, unknown>) =>
  values ? `${key}:${JSON.stringify(values)}` : key;
vi.mock("next-intl", () => ({
  useTranslations: () => translate,
  useLocale: () => "en",
}));
vi.mock("./api", () => ({
  handRefundsApi: { request: (...args: unknown[]) => request(...args) },
}));
vi.mock("@vergeo/ui/src/toast", () => ({
  notify: { success: (...args: unknown[]) => notifySuccess(...args) },
}));
vi.mock("../../_components/ConfirmModal", () => ({
  ConfirmModal: (props: {
    open: boolean;
    error?: string | null;
    onConfirm: () => Promise<boolean | void>;
    onClose: () => void;
  }) =>
    props.open ? (
      <div data-testid="confirm">
        {props.error ? <p role="alert">{props.error}</p> : null}
        <button
          type="button"
          data-testid="confirm-yes"
          onClick={() => void props.onConfirm().then((ok) => ok !== false && props.onClose())}
        />
      </div>
    ) : null,
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const ROW = {
  id: "r1",
  order_id: "abcdef12-0000-0000-0000-000000000000",
  customer_id: "c1",
  item_title: "Blue kettle",
  item_qty: 2,
  refund_ngwee: 12550,
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
};

const setValue = (el: HTMLInputElement, value: string) => {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  setter.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
};

async function mountAndFill(host: HTMLElement) {
  const root = createRoot(host);
  await act(async () => {
    root.render(<HandRefundBoard />);
  });
  const inputs = host.querySelectorAll("input");
  // The buyer's name and number are on the order page.
  expect(host.querySelector("a")?.getAttribute("href")).toBe(`/en/orders/${ROW.order_id}`);
  // amount, date, momo, reference
  expect((inputs[0] as HTMLInputElement).value).toBe("125.50");
  await act(async () => {
    setValue(inputs[2] as HTMLInputElement, "+260971234567");
    setValue(inputs[3] as HTMLInputElement, "MM-123");
  });
  await act(async () => {
    host
      .querySelector("form")!
      .dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });
}

describe("HandRefundBoard", () => {
  beforeEach(() => {
    request.mockReset();
    notifySuccess.mockReset();
    document.body.innerHTML = "";
  });

  it("records a hand refund, removes the card and toasts", async () => {
    request.mockImplementation((path: string) =>
      path === "/admin/returns/hand-refunds"
        ? Promise.resolve([ROW])
        : Promise.resolve({
            id: "r1",
            status: "completed",
            hand_refund_ngwee: 12550,
          }),
    );
    const host = document.createElement("div");
    document.body.appendChild(host);
    await mountAndFill(host);
    expect(host.querySelector('[data-testid="hand-refund-amount"]')?.textContent).toBe("K125.50");

    await act(async () =>
      (host.querySelector('[data-testid="confirm-yes"]') as HTMLElement).click(),
    );

    const [path, init] = request.mock.calls[1] as [string, { body: string }];
    expect(path).toBe("/admin/returns/r1/hand-refund");
    const body = JSON.parse(init.body) as Record<string, unknown>;
    expect(body).toMatchObject({
      amount_ngwee: 12550,
      reference: "MM-123",
      momo_number: "+260971234567",
    });
    expect(body.refunded_on).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(host.querySelector('[data-testid="hand-refund-r1"]')).toBeNull();
    expect(notifySuccess).toHaveBeenCalledWith("recorded");
  });

  it("shows the server's real error message and keeps the card", async () => {
    request.mockImplementation((path: string) =>
      path === "/admin/returns/hand-refunds"
        ? Promise.resolve([ROW])
        : Promise.reject(
            new ApiError(
              "returns.hand_refund_already_recorded",
              "Already recorded for this return",
              {
                status: 409,
              },
            ),
          ),
    );
    const host = document.createElement("div");
    document.body.appendChild(host);
    await mountAndFill(host);
    await act(async () =>
      (host.querySelector('[data-testid="confirm-yes"]') as HTMLElement).click(),
    );

    expect(host.querySelector('[role="alert"]')?.textContent).toBe(
      "Already recorded for this return",
    );
    expect(host.querySelector('[data-testid="hand-refund-r1"]')).not.toBeNull();
    expect(notifySuccess).not.toHaveBeenCalled();
  });

  it("blocks an amount above the shown refund without calling the API", async () => {
    request.mockResolvedValue([ROW]);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    await act(async () => {
      root.render(<HandRefundBoard />);
    });
    const inputs = host.querySelectorAll("input");
    await act(async () => {
      setValue(inputs[0] as HTMLInputElement, "200");
      setValue(inputs[2] as HTMLInputElement, "+260971234567");
      setValue(inputs[3] as HTMLInputElement, "MM-1");
    });
    await act(async () => {
      host
        .querySelector("form")!
        .dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("form.amountTooHigh");
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("cancels a refund through the cancel endpoint and removes the card", async () => {
    request.mockImplementation((path: string) =>
      path === "/admin/returns/hand-refunds"
        ? Promise.resolve([ROW])
        : Promise.resolve({ id: "r1", status: "rejected" }),
    );
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    await act(async () => {
      root.render(<HandRefundBoard />);
    });
    request.mockClear();
    request.mockImplementation((path: string) =>
      path === "/admin/returns/hand-refunds" ? Promise.resolve([]) : Promise.resolve({}),
    );
    await act(async () =>
      (host.querySelector('[data-testid="hand-refund-cancel-r1"]') as HTMLElement).click(),
    );
    await act(async () =>
      (host.querySelector('[data-testid="confirm-yes"]') as HTMLElement).click(),
    );

    const [path, init] = request.mock.calls[0] as [string, { method: string }];
    expect(path).toBe("/admin/returns/r1/cancel-hand-refund");
    expect(init.method).toBe("POST");
    expect(host.querySelector('[data-testid="hand-refund-r1"]')).toBeNull();
  });

  it("reloads the queue after a cancel so a sibling shows its reassigned amount", async () => {
    const SIBLING = { ...ROW, id: "r2", refund_ngwee: 10000 };
    let listCalls = 0;
    request.mockImplementation((path: string) => {
      if (path === "/admin/returns/hand-refunds") {
        listCalls += 1;
        return Promise.resolve(
          listCalls === 1 ? [ROW, SIBLING] : [{ ...SIBLING, refund_ngwee: 15000 }],
        );
      }
      return Promise.resolve({});
    });
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    await act(async () => {
      root.render(<HandRefundBoard />);
    });
    await act(async () =>
      (host.querySelector('[data-testid="hand-refund-cancel-r1"]') as HTMLElement).click(),
    );
    await act(async () =>
      (host.querySelector('[data-testid="confirm-yes"]') as HTMLElement).click(),
    );

    expect(listCalls).toBe(2);
    expect(host.querySelector('[data-testid="hand-refund-r1"]')).toBeNull();
    const amount = host.querySelector(
      '[data-testid="hand-refund-r2"] input[inputmode="decimal"]',
    ) as HTMLInputElement | null;
    expect(amount?.value).toBe("150.00");
  });
});
