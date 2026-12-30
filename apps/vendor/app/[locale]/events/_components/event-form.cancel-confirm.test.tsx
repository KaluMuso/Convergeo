// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

import { EventForm } from "./event-form";

import type { EventDetail } from "../_lib/events-client";

const { listCategories, cancelEvent } = vi.hoisted(() => ({
  listCategories: vi.fn(),
  cancelEvent: vi.fn(),
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "t", user: { id: "v" } }, loading: false }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }));
vi.mock("../_lib/events-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../_lib/events-client")>()),
  createEventsClient: () => ({ listCategories, cancelEvent }),
}));
vi.mock("./image-picker", () => ({ EventImagePicker: () => null }));
vi.mock("./event-tool-links", () => ({ EventToolLinks: () => null }));
vi.mock("./instance-editor", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./instance-editor")>();
  return { ...actual, InstanceEditor: () => null };
});
vi.mock("next-intl", async (importOriginal) => {
  const actual = await importOriginal<typeof import("next-intl")>();
  return {
    ...actual,
    useTranslations: (ns: string) => {
      const source = ns === "vendor" ? vendor : {};
      const walk = (key: string): string => {
        const parts = key.split(".");
        let node: unknown = source;
        for (const part of parts) {
          if (node && typeof node === "object" && part in (node as Record<string, unknown>)) {
            node = (node as Record<string, unknown>)[part];
          } else {
            return key;
          }
        }
        return typeof node === "string" ? node : key;
      };
      const t = (key: string) => walk(key);
      t.rich = (key: string) => walk(key);
      t.markup = (key: string) => walk(key);
      t.has = () => true;
      return t;
    },
  };
});

const BASE_EVENT: EventDetail = {
  id: "evt-1",
  title: "Jazz night",
  slug: "jazz-night",
  status: "published",
  category: "music",
  event_type: "single",
  visibility: "public",
  has_access_code: false,
  recurrence_rule: null,
  recurrence_timezone: null,
  recurrence_until: null,
  recurrence_horizon_days: 90,
  platform_fee_payer: "organiser",
  city: "Lusaka",
  id_check_enabled: false,
  description: null,
  venue: "East Park",
  lat: null,
  lng: null,
  landmark: null,
  images: [],
  instances: [
    {
      id: "i1",
      starts_at: "2026-08-01T17:00:00.000Z",
      ends_at: "2026-08-01T19:00:00.000Z",
      capacity: 50,
      tickets_sold: 0,
    },
  ],
  tickets_sold: 0,
};

beforeEach(() => {
  listCategories.mockResolvedValue([
    { slug: "music", parent_slug: null, label_key: "events.categories.music" },
  ]);
  cancelEvent.mockResolvedValue({
    event: { ...BASE_EVENT, status: "cancelled" },
  });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  document.body.style.overflow = "";
});

function renderEditForm(event: EventDetail = BASE_EVENT) {
  return render(<EventForm locale="en" mode="edit" eventId={event.id} initialEvent={event} />);
}

describe("EventForm cancel confirmation", () => {
  it("asks before cancelling a published event", async () => {
    const user = userEvent.setup();
    renderEditForm();
    await waitFor(() => expect(screen.getByTestId("event-cancel-published")).toBeInTheDocument());
    const cancel = screen.getByTestId("event-cancel-published");
    await user.click(cancel);
    expect(cancelEvent).not.toHaveBeenCalled();
    expect(screen.getByTestId("event-cancel-dialog")).toBeInTheDocument();
    expect(screen.getByTestId("event-cancel-dialog-event-title")).toHaveTextContent("Jazz night");
    await user.click(screen.getByTestId("event-cancel-dialog-keep"));
    await waitFor(() =>
      expect(screen.queryByTestId("event-cancel-dialog")).not.toBeInTheDocument(),
    );
    expect(cancelEvent).not.toHaveBeenCalled();
  });

  it("asks before cancelling a draft from the second cancel button", async () => {
    const user = userEvent.setup();
    renderEditForm({ ...BASE_EVENT, status: "draft" });
    await waitFor(() => expect(screen.getByTestId("event-cancel-draft")).toBeInTheDocument());
    await user.click(screen.getByTestId("event-cancel-draft"));
    expect(screen.getByTestId("event-cancel-dialog")).toBeInTheDocument();
  });

  it("cancels after confirmation", async () => {
    const user = userEvent.setup();
    renderEditForm({ ...BASE_EVENT, status: "draft" });
    await user.click(await screen.findByTestId("event-cancel-draft"));
    await user.click(screen.getByTestId("event-cancel-dialog-confirm"));
    await waitFor(() => expect(cancelEvent).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(screen.queryByTestId("event-cancel-dialog")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("Event cancelled.")).toBeInTheDocument();
  });

  it("returns focus to the cancel button when Escape closes the dialog", async () => {
    const user = userEvent.setup();
    renderEditForm();
    const trigger = await screen.findByTestId("event-cancel-published");
    await user.click(trigger);
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByTestId("event-cancel-dialog")).not.toBeInTheDocument(),
    );
    expect(trigger).toHaveFocus();
  });

  it("keeps the dialog open with an error when cancel fails", async () => {
    const user = userEvent.setup();
    cancelEvent.mockRejectedValue(new Error("nope"));
    renderEditForm();
    await user.click(await screen.findByTestId("event-cancel-published"));
    await user.click(screen.getByTestId("event-cancel-dialog-confirm"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Action failed. Try again.");
    expect(screen.getByTestId("event-cancel-dialog")).toBeInTheDocument();
    expect(cancelEvent).toHaveBeenCalledTimes(1);
  });
});
