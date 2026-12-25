// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CashCollectionPanel } from "./CashCollectionPanel";

import type { OrderDetail } from "./api";

const request = vi.fn();

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) =>
    values ? `${key}:${JSON.stringify(values)}` : key,
}));
vi.mock("@vergeo/i18n", () => ({ formatK: (n: number) => `K${n / 100}` }));
vi.mock("./api", () => ({
  ordersApi: { request: (...args: unknown[]) => request(...args) },
}));
vi.mock("../../_components/ConfirmModal", () => ({
  ConfirmModal: (props: {
    open: boolean;
    canConfirm?: boolean;
    error?: string | null;
    onConfirm: () => Promise<boolean | void>;
    onClose: () => void;
    children?: React.ReactNode;
  }) =>
    props.open ? (
      <div data-testid="modal">
        {props.children}
        {props.error ? <p data-testid="modal-error">{props.error}</p> : null}
        <button
          data-testid="modal-confirm"
          disabled={props.canConfirm === false}
          onClick={() => {
            void props.onConfirm().then((ok) => {
              if (ok !== false) props.onClose();
            });
          }}
        />
      </div>
    ) : null,
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

async function mount(onSuccess = vi.fn(), extra: Partial<OrderDetail> = {}, mode?: "finish") {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const order = { id: "o1", ...extra } as unknown as OrderDetail;
  await act(async () => {
    root.render(
      <CashCollectionPanel
        mode={mode}
        order={order}
        amountNgwee={52_000}
        locale="en"
        onSuccess={onSuccess}
      />,
    );
  });
  return { host, onSuccess };
}

async function openAndType(host: HTMLElement, note: string) {
  await act(async () => {
    (host.querySelector('[data-testid="cash-collection-open"]') as HTMLElement).click();
  });
  const area = host.querySelector("textarea") as HTMLTextAreaElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(area, note);
    area.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function confirm(host: HTMLElement) {
  await act(async () => {
    (host.querySelector('[data-testid="modal-confirm"]') as HTMLElement).click();
  });
}

describe("CashCollectionPanel", () => {
  beforeEach(() => {
    request.mockReset();
    request.mockResolvedValue({
      collectable_ngwee: 52_000,
      idempotent_replay: false,
    });
    document.body.innerHTML = "";
  });

  it("uses the theme's button text colour so the button reads in dark theme", async () => {
    const { host } = await mount();
    const button = host.querySelector('[data-testid="cash-collection-open"]') as HTMLElement;
    // primary flips to a light fill in dark theme: a fixed white label would vanish on it.
    expect(button.className).toContain("text-[var(--primary-btn-fg)]");
    expect(button.className).not.toContain("text-white");
    await openAndType(host, "x");
    expect(host.querySelector("textarea")?.className).toContain("text-text");
  });

  it("shows the amount and keeps confirm disabled until a note is typed", async () => {
    const { host } = await mount();
    expect(host.querySelector('[data-testid="cash-collection-amount"]')?.textContent).toBe("K520");
    await openAndType(host, "   ");
    expect(
      (host.querySelector('[data-testid="modal-confirm"]') as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(request).not.toHaveBeenCalled();
  });

  it("posts the note to the confirm-collection endpoint and refreshes", async () => {
    const { host, onSuccess } = await mount();
    await openAndType(host, " Rider handed over cash ");
    await confirm(host);
    expect(request).toHaveBeenCalledWith("/admin/orders/o1/cod/confirm-collection", {
      method: "POST",
      body: JSON.stringify({ note: "Rider handed over cash" }),
    });
    expect(onSuccess).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain('success:{"amount":"K520"}');
    expect(
      (host.querySelector('[data-testid="cash-collection-open"]') as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("shows the server's real reason when the API refuses", async () => {
    request.mockRejectedValue(
      new ApiError("cod_invalid_status", "COD collection requires a delivered order", {
        status: 409,
      }),
    );
    const { host, onSuccess } = await mount();
    await openAndType(host, "note");
    await confirm(host);
    expect(host.querySelector('[data-testid="modal-error"]')?.textContent).toBe(
      "COD collection requires a delivered order",
    );
    expect(onSuccess).not.toHaveBeenCalled();
    expect(host.textContent).not.toContain("success:");
  });

  it("shows the permission message on a 403", async () => {
    request.mockRejectedValue(new ApiError("forbidden", "nope", { status: 403 }));
    const { host } = await mount();
    await openAndType(host, "note");
    await confirm(host);
    expect(host.querySelector('[data-testid="modal-error"]')?.textContent).toBe("permissionDenied");
  });

  it("in finish mode names what is missing and calls the same idempotent endpoint", async () => {
    const booking = { state: "incomplete", missing: ["release", "audit"] };
    const { host, onSuccess } = await mount(vi.fn(), { cod_booking: booking } as never, "finish");
    expect(host.textContent).toContain("finishTitle");
    expect(host.textContent).toContain("missing.release");
    expect(host.textContent).toContain("missing.audit");
    expect(host.textContent).toContain("finishButton");
    await openAndType(host, "finish after crash");
    await confirm(host);
    expect(request).toHaveBeenCalledWith("/admin/orders/o1/cod/confirm-collection", {
      method: "POST",
      body: JSON.stringify({ note: "finish after crash" }),
    });
    expect(onSuccess).toHaveBeenCalledTimes(1);
  });

  it("says why instead of offering the button while the rider's cash is not received", async () => {
    const booking = {
      state: "none",
      missing: [],
      collected_by: "platform_courier",
      blocked_reason: "remittance_missing",
    };
    const { host } = await mount(vi.fn(), { cod_booking: booking });
    expect(host.querySelector('[data-testid="cash-collection-blocked"]')?.textContent).toBe(
      "blocked.remittance_missing",
    );
    expect(host.querySelector('[data-testid="cash-collection-open"]')).toBeNull();
  });

  it("shows a general reason when the server sends one it does not know", async () => {
    const booking = {
      state: "none",
      missing: [],
      blocked_reason: "something_new",
    };
    const { host } = await mount(vi.fn(), { cod_booking: booking });
    expect(host.querySelector('[data-testid="cash-collection-blocked"]')?.textContent).toBe(
      "blocked.other",
    );
  });

  it("offers the button when the shop took the cash or the rider's hand-in is recorded", async () => {
    const booking = {
      state: "none",
      missing: [],
      collected_by: "vendor",
      blocked_reason: null,
    };
    const { host } = await mount(vi.fn(), { cod_booking: booking });
    expect(host.querySelector('[data-testid="cash-collection-open"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="cash-collection-blocked"]')).toBeNull();
  });
});
