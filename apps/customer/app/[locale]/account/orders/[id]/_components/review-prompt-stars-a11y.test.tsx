// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ReviewPromptBlock, type ReviewPromptLabels } from "./review-prompt";

const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const labels: ReviewPromptLabels = {
  title: "Leave a review",
  body: "Tell us how it went",
  itemLabel: "Item",
  ratingLabel: "Rating",
  starsAria: "{rating} stars",
  bodyLabel: "Your review",
  bodyPlaceholder: "Optional details",
  submit: "Submit review",
  submitting: "Sending…",
  success: "Thanks for your review",
  error: "Could not save your review",
  editNotice: "You can edit for 7 days",
  loading: "Loading…",
  starFilled: "★",
  starEmpty: "☆",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  refresh.mockReset();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ReviewPromptBlock star picker accessibility", () => {
  it("names each star radio and shows a focus-within ring on native tab stops", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse([
          {
            order_item_id: "f0000000-0000-0000-0000-000000000001",
            title: "Power bank",
            review_id: null,
            rating: null,
            body: null,
            can_review: true,
            can_edit: false,
          },
        ]),
      ),
    );

    render(
      <ReviewPromptBlock orderId="o1" accessToken="token" status="delivered" labels={labels} />,
    );

    await waitFor(() => expect(screen.getByRole("radiogroup")).toBeInTheDocument());

    const group = screen.getByRole("radiogroup", { name: labels.ratingLabel });
    expect(group).not.toHaveAttribute("tabindex");
    expect(group).toHaveClass("focus-within:shadow-focusRing");

    for (let rating = 1; rating <= 5; rating += 1) {
      expect(screen.getByRole("radio", { name: `${rating} stars` })).toBeInTheDocument();
    }

    const inputs = group.querySelectorAll("input[type='radio']");
    expect(inputs).toHaveLength(5);
    for (const input of inputs) {
      expect(input).not.toHaveAttribute("tabindex", "-1");
    }

    expect(screen.getByRole("radio", { name: "5 stars", checked: true })).toBeInTheDocument();
  });

  it("moves selection with arrow keys when a star radio is focused", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse([
          {
            order_item_id: "f0000000-0000-0000-0000-000000000001",
            title: "Power bank",
            review_id: null,
            rating: null,
            body: null,
            can_review: true,
            can_edit: false,
          },
        ]),
      ),
    );

    const user = userEvent.setup();
    render(
      <ReviewPromptBlock orderId="o1" accessToken="token" status="delivered" labels={labels} />,
    );

    await waitFor(() => expect(screen.getByRole("radiogroup")).toBeInTheDocument());

    screen.getByRole("radio", { name: "5 stars" }).focus();
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("radio", { name: "4 stars", checked: true })).toBeInTheDocument();
  });
});
