// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

const orderItemId = "f0000000-0000-0000-0000-000000000001";
const existingText = "Battery lasts all day on one charge.";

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

describe("ReviewPromptBlock", () => {
  it("prefills existing review text when editing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes(`/reviews/order/o1`)) {
          return jsonResponse([
            {
              order_item_id: orderItemId,
              title: "Power bank",
              review_id: "a0000000-0000-0000-0000-000000000001",
              rating: 4,
              body: existingText,
              can_review: false,
              can_edit: true,
            },
          ]);
        }
        return jsonResponse({}, 404);
      }),
    );

    render(
      <ReviewPromptBlock orderId="o1" accessToken="token" status="delivered" labels={labels} />,
    );

    await waitFor(() =>
      expect(screen.getByRole("textbox", { name: "Your review" })).toHaveValue(existingText),
    );
    expect(screen.getByText(labels.editNotice)).toBeInTheDocument();
  });

  it("submits unchanged review text without clearing it", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/reviews/order/o1") && method === "GET") {
        return jsonResponse([
          {
            order_item_id: orderItemId,
            title: "Power bank",
            review_id: "a0000000-0000-0000-0000-000000000001",
            rating: 4,
            body: existingText,
            can_review: false,
            can_edit: true,
          },
        ]);
      }
      if (url.endsWith("/reviews") && method === "POST") {
        return jsonResponse({
          id: "a0000000-0000-0000-0000-000000000001",
          order_item_id: orderItemId,
          rating: 4,
        });
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <ReviewPromptBlock orderId="o1" accessToken="token" status="delivered" labels={labels} />,
    );

    await waitFor(() =>
      expect(screen.getByRole("textbox", { name: "Your review" })).toHaveValue(existingText),
    );

    fireEvent.click(screen.getByRole("button", { name: "Submit review" }));

    await waitFor(() => expect(screen.getByText(labels.success)).toBeInTheDocument());

    const postCall = fetchMock.mock.calls.find(
      ([, init]) => (init as RequestInit | undefined)?.method === "POST",
    ) as [string, RequestInit];
    expect(JSON.parse(String(postCall[1].body))).toEqual({
      order_item_id: orderItemId,
      rating: 4,
      body: existingText,
      photos: [],
    });
  });
});
