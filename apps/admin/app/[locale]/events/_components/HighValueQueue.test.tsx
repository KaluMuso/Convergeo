// @vitest-environment jsdom
import { NextIntlClientProvider } from "next-intl";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import admin from "../../../../../../packages/i18n/messages/en/admin.json";

const listHighValueQueue = vi.fn();
vi.mock("./api", () => ({
  listHighValueQueue: (...args: unknown[]) => listHighValueQueue(...args),
  verifyHighValueEvent: vi.fn(),
}));

import { HighValueQueue } from "./HighValueQueue";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function renderQueue(): Promise<HTMLElement> {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => {
    createRoot(host).render(
      <NextIntlClientProvider locale="en" messages={{ admin }} timeZone="UTC">
        <HighValueQueue />
      </NextIntlClientProvider>,
    );
  });
  await act(async () => {});
  return host;
}

afterEach(() => {
  document.body.innerHTML = "";
  listHighValueQueue.mockReset();
});

describe("HighValueQueue with missing figures", () => {
  it("shows the empty message and no threshold line when the threshold is missing", async () => {
    listHighValueQueue.mockResolvedValue({ items: [] });
    const host = await renderQueue();
    expect(host.textContent).toContain(admin.events.queue.empty);
    expect(host.textContent).not.toContain("K");
  });

  it("shows the load error, not an all-clear, when the items list is missing", async () => {
    listHighValueQueue.mockResolvedValue({ threshold_ngwee: 500000 });
    const host = await renderQueue();
    expect(host.textContent).toContain(admin.events.queue.error);
    expect(host.textContent).not.toContain(admin.events.queue.empty);
  });

  it("still shows real figures, including a projected figure of zero", async () => {
    listHighValueQueue.mockResolvedValue({
      threshold_ngwee: 500000,
      items: [{ event_id: "e1", title: "Launch night", status: "pending", projected_gmv_ngwee: 0 }],
    });
    const host = await renderQueue();
    expect(host.textContent).toContain("K5,000.00");
    expect(host.textContent).toContain("K0.00");
  });

  it("leaves the projected line blank when an event has no projected figure", async () => {
    listHighValueQueue.mockResolvedValue({
      threshold_ngwee: 500000,
      items: [{ event_id: "e1", title: "Launch night", status: "pending" }],
    });
    const host = await renderQueue();
    expect(host.textContent).toContain("Launch night");
    expect(host.textContent).not.toContain("NaN");
    expect(host.textContent).not.toContain("K0.00");
  });
});
