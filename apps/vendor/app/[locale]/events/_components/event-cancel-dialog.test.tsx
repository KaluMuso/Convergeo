// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EventCancelDialog } from "./event-cancel-dialog";

afterEach(() => {
  cleanup();
  document.body.style.overflow = "";
});

describe("EventCancelDialog", () => {
  it("focuses Keep event first and dismisses on Escape without confirming", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const onConfirm = vi.fn();
    render(
      <EventCancelDialog
        open
        eventTitle="Sunset concert"
        title="Are you sure?"
        keepLabel="Keep event"
        confirmLabel="Cancel event"
        cancellingLabel="Cancelling…"
        error={null}
        pending={false}
        onClose={onClose}
        onConfirm={onConfirm}
        data-testid="event-cancel-dialog"
      />,
    );
    expect(screen.getByTestId("event-cancel-dialog-keep")).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalled();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("sends only one cancel request when confirm is double-pressed", async () => {
    let resolve!: () => void;
    const onConfirm = vi.fn(
      () =>
        new Promise<void>((res) => {
          resolve = res;
        }),
    );
    render(
      <EventCancelDialog
        open
        eventTitle="Market day"
        title="Are you sure?"
        keepLabel="Keep event"
        confirmLabel="Cancel event"
        cancellingLabel="Cancelling…"
        error={null}
        pending={false}
        onClose={vi.fn()}
        onConfirm={onConfirm}
        data-testid="event-cancel-dialog"
      />,
    );
    const confirm = screen.getByTestId("event-cancel-dialog-confirm");
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    await waitFor(() => expect(onConfirm).toHaveBeenCalledTimes(1));
    resolve();
  });

  it("shows a dialog error without closing", () => {
    render(
      <EventCancelDialog
        open
        eventTitle="Workshop"
        title="Are you sure?"
        keepLabel="Keep event"
        confirmLabel="Cancel event"
        cancellingLabel="Cancelling…"
        error="Action failed. Try again."
        pending={false}
        onClose={vi.fn()}
        onConfirm={vi.fn()}
        data-testid="event-cancel-dialog"
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Action failed. Try again.");
    expect(screen.getByTestId("event-cancel-dialog-event-title")).toHaveTextContent("Workshop");
  });
});
