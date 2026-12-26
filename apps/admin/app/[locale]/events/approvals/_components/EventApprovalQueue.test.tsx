// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import en from "../../../../../../../packages/i18n/messages/en/admin.json";

import { EventApprovalQueue } from "./EventApprovalQueue";

import type { EventApproval } from "../../_components/api";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const api = vi.hoisted(() => ({
  listEventApprovals: vi.fn(),
  approveEvent: vi.fn(),
  sendEventBack: vi.fn(),
}));
vi.mock("../../_components/api", () => api);
vi.mock("@vergeo/ui/src/modal", () => ({
  Modal: ({ children, open }: { children: React.ReactNode; open?: boolean }) =>
    open ? <div role="dialog">{children}</div> : null,
}));
vi.mock("@vergeo/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: ({ publicId, alt }: { publicId: string; alt: string }) => (
    <img src={publicId} alt={alt} />
  ),
}));

const EVENT: EventApproval = {
  event_id: "e1",
  version: "v".repeat(64),
  submitted_at: "2027-01-02T08:00:00Z",
  was_live: false,
  title: "Garden Jazz",
  description: "Live music",
  images: ["a", "b"],
  organiser_name: "Kabwata Events",
  visibility: "public",
  venue: "Levy Hall",
  landmark: null,
  city: "Lusaka",
  lat: -15.4,
  lng: 28.3,
  age_restriction: 18,
  terms: "No refunds after the doors open",
  dates: [{ starts_at: "2027-02-01T16:00:00Z", ends_at: null, capacity: 80 }],
  date_count: 3,
  ticket_types: [
    {
      name: "Standard",
      price_ngwee: 12_500,
      qty_cap: 50,
      early_bird_price_ngwee: 10_000,
      early_bird_until: "2027-01-20T10:00:00Z",
      perks: "Free drink",
      lowest_group_price_ngwee: null,
    },
    {
      name: "Student",
      price_ngwee: 0,
      qty_cap: null,
      early_bird_price_ngwee: null,
      early_bird_until: null,
      perks: null,
      lowest_group_price_ngwee: null,
    },
  ],
};

let root: Root;
let container: HTMLDivElement;

async function mount() {
  await act(async () => {
    root.render(
      <NextIntlClientProvider locale="en" messages={{ admin: en }} timeZone="UTC">
        <EventApprovalQueue />
      </NextIntlClientProvider>,
    );
  });
}

const text = () => container.textContent ?? "";
const button = (label: string) =>
  [...container.querySelectorAll("button")].find((node) => node.textContent === label)!;
const confirmButton = () =>
  container.querySelector<HTMLButtonElement>('[data-testid="event-approval-confirm-confirm"]')!;
const click = (node: HTMLElement) => act(async () => node.click());

async function type(value: string) {
  const field = container.querySelector("textarea")!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(
      field,
      value,
    );
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

const refusal = (code: string, status = 422) => new ApiError(code, code, { status });

beforeEach(() => {
  vi.resetAllMocks();
  api.listEventApprovals.mockResolvedValue({ items: [EVENT], total: 1 });
  container = document.body.appendChild(document.createElement("div"));
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
});

describe("EventApprovalQueue", () => {
  it("shows what the public would see, in Lusaka time", async () => {
    await mount();
    expect(text()).toContain("Garden Jazz");
    expect(text()).toContain("Kabwata Events");
    expect(text()).toContain("Levy Hall, Lusaka");
    expect(text()).toMatch(/Feb 1, 2027, 6:00\sPM · 80 places/);
    expect(text()).toContain("and 2 more dates");
    expect(text()).toContain(
      "Standard: K125.00 · early price K100.00 until Jan 20, 2027, 12:00 PM · at most 50 per date",
    );
    expect(text()).toContain("Free drink");
    expect(text()).toContain("18 and over");
    expect(text()).toContain("No refunds after the doors open");
    expect(container.querySelector('a[href*="-15.4,28.3"]')?.textContent).toBe("Open the map pin");
    expect(text()).toContain("Student: Free");
    expect(container.querySelectorAll("img")).toHaveLength(2);
    expect(text()).toContain("New event");
  });

  it("says when the event was already live", async () => {
    api.listEventApprovals.mockResolvedValue({ items: [{ ...EVENT, was_live: true }], total: 1 });
    await mount();
    expect(text()).toContain("Changed after going live");
  });

  it("approves only after the confirmation, then reloads", async () => {
    api.approveEvent.mockResolvedValue({});
    await mount();
    await click(button("Approve"));
    expect(api.approveEvent).not.toHaveBeenCalled();
    api.listEventApprovals.mockResolvedValue({ items: [], total: 0 });
    await click(confirmButton());
    expect(api.approveEvent).toHaveBeenCalledWith(EVENT);
    expect(text()).toContain("“Garden Jazz” is live.");
    expect(text()).toContain("No events are waiting");
  });

  it("needs a reason to send an event back", async () => {
    api.sendEventBack.mockResolvedValue({});
    await mount();
    await click(button("Send back"));
    await type("  a ");
    expect(confirmButton().disabled).toBe(true);
    await type(" Add the real address ");
    await click(confirmButton());
    expect(api.sendEventBack).toHaveBeenCalledWith(EVENT, "Add the real address");
    expect(text()).toContain("was sent back to the organiser");
  });

  it("reloads and asks for a new look when the event changed meanwhile", async () => {
    api.approveEvent.mockRejectedValue(refusal("event_changed_since_review", 409));
    await mount();
    await click(button("Approve"));
    await click(confirmButton());
    expect(api.listEventApprovals).toHaveBeenCalledTimes(2);
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(text()).toContain("please look again");
  });

  it.each([
    ["past_instance", 422, "already passed"],
    ["event_high_value_verification_required", 422, "verify it first"],
    ["private_event_access_code_required", 422, "no access code"],
    ["forbidden", 403, "Only a full admin"],
    ["internal_error", 500, "The decision was not saved"],
  ])("keeps the dialog open and explains %s", async (code, status, message) => {
    api.approveEvent.mockRejectedValue(refusal(code, status));
    await mount();
    await click(button("Approve"));
    await click(confirmButton());
    expect(container.querySelector('[role="dialog"]')?.textContent).toContain(message);
    expect(api.listEventApprovals).toHaveBeenCalledTimes(1);
  });

  it("offers a retry when the queue cannot be read, and never says it is empty", async () => {
    api.listEventApprovals.mockRejectedValueOnce(refusal("internal_error", 500));
    await mount();
    expect(text()).toContain("Could not load the events");
    expect(text()).not.toContain("No events are waiting");
    await click(button("Try again"));
    expect(text()).toContain("Garden Jazz");
  });
});
