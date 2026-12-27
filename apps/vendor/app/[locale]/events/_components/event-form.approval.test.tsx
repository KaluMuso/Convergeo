import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import common from "../../../../../../packages/i18n/messages/en/common.json";
import events from "../../../../../../packages/i18n/messages/en/events.json";
import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

import { EventForm } from "./event-form";

import type { EventDetail } from "../_lib/events-client";

const api = vi.hoisted(() => ({
  cancelEvent: vi.fn(),
  endEvent: vi.fn(),
  listCategories: vi.fn(),
  publishEvent: vi.fn(),
  updateEvent: vi.fn(),
}));

vi.mock("@vergeo/auth/use-session", () => {
  const session = {
    session: { access_token: "t", user: { id: "v" } },
    loading: false,
  };
  return { useSession: () => session };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("../_lib/events-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../_lib/events-client")>()),
  createEventsClient: () => api,
}));
vi.mock("./image-picker", () => ({ EventImagePicker: () => null }));
vi.mock("./event-tool-links", () => ({ EventToolLinks: () => null }));

const EVENT = {
  id: "event",
  title: "Jazz night",
  slug: "jazz-night",
  status: "draft",
  category: "workshops",
  event_type: "single",
  visibility: "public",
  has_access_code: false,
  recurrence_rule: null,
  recurrence_timezone: null,
  recurrence_until: null,
  recurrence_horizon_days: 90,
  platform_fee_payer: "organiser",
  city: null,
  id_check_enabled: false,
  description: null,
  venue: "Showgrounds",
  lat: null,
  lng: null,
  landmark: null,
  images: [],
  instances: [
    {
      id: "date",
      starts_at: "2099-06-01T16:00:00Z",
      ends_at: "2099-06-01T18:00:00Z",
      capacity: 50,
      tickets_sold: 0,
    },
  ],
  tickets_sold: 0,
} satisfies EventDetail;

function show(event: Partial<EventDetail> = {}, approvalRequired = true) {
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor, events, common }}>
      <EventForm
        locale="en"
        mode="edit"
        eventId="event"
        initialEvent={{ ...EVENT, ...event }}
        approvalRequired={approvalRequired}
      />
    </NextIntlClientProvider>,
  );
}

const copy = vendor.events.approval;

beforeEach(() => {
  api.listCategories.mockResolvedValue([
    {
      slug: "workshops",
      parent_slug: null,
      label_key: "events.categories.workshops",
    },
  ]);
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

describe("event approval in the organiser's form", () => {
  it("sends a draft for approval instead of saying it is live", async () => {
    api.publishEvent.mockResolvedValue({
      event: { ...EVENT, approval: "pending" },
    });
    show();
    fireEvent.click(screen.getByRole("button", { name: copy.sendCta }));

    expect(await screen.findByText(copy.sent)).toBeTruthy();
    expect(screen.getByText(copy.waiting)).toBeTruthy();
    expect(screen.queryByText(vendor.events.actions.publishSuccess)).toBeNull();
    expect(screen.queryByRole("button", { name: copy.sendCta })).toBeNull();
  });

  it("shows why an event came back and lets the organiser send it again", () => {
    show({
      approval: "changes_requested",
      approval_reason: "Add the full address",
    });
    expect(screen.getByText("Add the full address")).toBeTruthy();
    expect(screen.getByRole("button", { name: copy.sendCta }).hasAttribute("disabled")).toBe(false);
  });

  it("warns on a live event, and says so when a save took it off sale", async () => {
    api.updateEvent.mockResolvedValue({
      event: { ...EVENT, approval: "pending" },
    });
    show({ status: "published" });
    expect(screen.getByText(copy.liveHint)).toBeTruthy();

    const save = screen.getByRole("button", { name: vendor.events.form.save });
    await waitFor(() => expect(api.listCategories).toHaveBeenCalled());
    await waitFor(() => {
      fireEvent.click(save);
      expect(api.updateEvent).toHaveBeenCalled();
    });
    expect(await screen.findByText(copy.savedAndWaiting)).toBeTruthy();
    // Saving did not move the event: 18:00 in Lusaka is still 16:00 UTC.
    expect(api.updateEvent.mock.calls[0]?.[1].instances[0].starts_at).toBe(
      "2099-06-01T16:00:00.000Z",
    );
  });

  it("explains a refusal in words", async () => {
    api.publishEvent.mockRejectedValue(
      new ApiError("past_instance", "x", {
        status: 422,
        details: { message_key: "vendor.events.errors.past_instance" },
      }),
    );
    show();
    fireEvent.click(screen.getByRole("button", { name: copy.sendCta }));
    expect(await screen.findByText(vendor.events.errors.past_instance)).toBeTruthy();
  });

  it("keeps the plain publish button when approval is switched off", () => {
    show({}, false);
    expect(screen.getByRole("button", { name: vendor.events.actions.publish })).toBeTruthy();
    expect(screen.queryByText(copy.hint)).toBeNull();
  });
});

describe("cancelling or ending an event", () => {
  const actions = vendor.events.actions;

  it("asks first, says how many guests it hits, and can be called off", () => {
    show({ status: "published", tickets_sold: 12 });
    fireEvent.click(screen.getByRole("button", { name: actions.cancel }));
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("12 tickets are already booked");
    fireEvent.click(within(dialog).getByRole("button", { name: actions.keep }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.cancelEvent).not.toHaveBeenCalled();
  });

  it("cancels only after the second press", async () => {
    api.cancelEvent.mockResolvedValue({ event: { ...EVENT, status: "cancelled" } });
    show({ status: "published" });
    fireEvent.click(screen.getByRole("button", { name: actions.cancel }));
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).not.toContain("already booked");
    fireEvent.click(within(dialog).getByRole("button", { name: actions.cancel }));
    expect(await screen.findByText(actions.cancelSuccess)).toBeTruthy();
  });

  it("offers to end a held event only if it was on sale before", async () => {
    api.endEvent.mockResolvedValue({ event: { ...EVENT, status: "completed" } });
    show();
    expect(screen.queryByRole("button", { name: actions.end })).toBeNull();
    cleanup();
    show({ approval: "changes_requested", was_live: true });
    fireEvent.click(screen.getByRole("button", { name: actions.end }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: actions.end }));
    expect(await screen.findByText(actions.endSuccess)).toBeTruthy();
    expect(screen.queryByRole("button", { name: actions.cancel })).toBeNull();
  });

  it("explains why an event with guests still to come cannot be ended", async () => {
    api.endEvent.mockRejectedValue(
      new ApiError("event_not_over", "x", {
        status: 422,
        details: { message_key: "vendor.events.errors.event_not_over" },
      }),
    );
    show({ status: "published" });
    fireEvent.click(screen.getByRole("button", { name: actions.end }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: actions.end }));
    expect(await screen.findByText(vendor.events.errors.event_not_over)).toBeTruthy();
  });
});
