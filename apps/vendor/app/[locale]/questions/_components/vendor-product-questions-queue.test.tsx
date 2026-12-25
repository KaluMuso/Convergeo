// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@vergeo/config";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { VendorProductQuestionsQueue } from "./vendor-product-questions-queue";

const request = vi.fn();

const sessionState = vi.hoisted(() => ({
  current: { session: { access_token: "tok" } as { access_token: string } | null, loading: false },
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => sessionState.current,
}));

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return {
    ...actual,
    createApiClient: () => ({ request }),
  };
});

vi.mock("next-intl", () => ({
  useTranslations:
    (namespace: string) => (key: string, values?: { count?: number; date?: string }) => {
      if (namespace === "vendor.productQuestions") {
        const map: Record<string, string> = {
          title: "Product questions",
          intro: "intro",
          loading: "Loading questions…",
          empty: "No questions waiting",
          results: `${values?.count ?? 0} waiting`,
          "card.productLink": "View product",
          "card.productUnknown": "Product",
          "card.answerLabel": "Your answer",
          "actions.approve": "Approve",
          "actions.approving": "Approving…",
          "actions.publishAnswer": "Publish answer",
          "actions.submitting": "Saving…",
          "status.approved": "Question approved.",
          "status.answered": "Answer published.",
          "errors.loadTitle": "Could not load questions",
          "errors.loadFailed": "Check your connection and try again.",
          "errors.actionFailed": "That did not work. Try again.",
          "errors.alreadyHandled": "This question was already handled. Refreshing the list.",
        };
        return map[key] ?? key;
      }
      if (namespace === "vendor.requests.productQuestions") {
        return key === "posted" ? `Asked ${values?.date ?? ""}` : key;
      }
      if (namespace === "common") {
        return key === "common.retry" ? "Retry" : key;
      }
      return key;
    },
}));

describe("VendorProductQuestionsQueue", () => {
  beforeEach(() => {
    request.mockReset();
    sessionState.current = { session: { access_token: "tok" }, loading: false };
  });

  afterEach(() => {
    cleanup();
  });

  it("shows empty state when the pending list is empty", async () => {
    request.mockResolvedValueOnce([]);
    render(<VendorProductQuestionsQueue locale="en" />);
    await waitFor(() => {
      expect(screen.getByTestId("vendor-questions-empty")).toBeInTheDocument();
    });
  });

  it("keeps the skeleton, not the empty state, while the session is still loading", () => {
    sessionState.current = { session: null, loading: true };
    render(<VendorProductQuestionsQueue locale="en" />);
    expect(screen.queryByTestId("vendor-questions-empty")).not.toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
  });

  it("approves a pending question", async () => {
    request
      .mockResolvedValueOnce([
        {
          id: "q1",
          body: "Is this in stock?",
          product_id: "p1",
          product_slug: "widget",
          created_at: "2026-12-01T10:00:00Z",
        },
      ])
      .mockResolvedValueOnce({ id: "q1", status: "published" });

    render(<VendorProductQuestionsQueue locale="en" />);
    await screen.findByText("Is this in stock?");

    await userEvent.click(screen.getByRole("button", { name: "Approve" }));

    await waitFor(() => {
      expect(request).toHaveBeenCalledWith("/questions/q1/review", {
        method: "POST",
        body: JSON.stringify({ status: "published" }),
      });
    });
    expect(screen.queryByText("Is this in stock?")).not.toBeInTheDocument();
  });

  it("refreshes after a 409 conflict on answer", async () => {
    request
      .mockResolvedValueOnce([
        {
          id: "q2",
          body: "Colour?",
          product_id: "p2",
          product_slug: null,
          created_at: null,
        },
      ])
      .mockRejectedValueOnce(new ApiError("conflict", "already", { status: 409 }))
      .mockResolvedValueOnce([]);

    render(<VendorProductQuestionsQueue locale="en" />);
    await screen.findByText("Colour?");

    const textarea = screen.getByLabelText("Your answer");
    await userEvent.type(textarea, "Blue");
    await userEvent.click(screen.getByRole("button", { name: "Publish answer" }));

    await waitFor(() => {
      expect(
        screen.getByText("This question was already handled. Refreshing the list."),
      ).toBeInTheDocument();
    });
    expect(request).toHaveBeenCalledTimes(3);
  });

  it("does not render a hide action", async () => {
    request.mockResolvedValueOnce([
      {
        id: "q1",
        body: "Is this in stock?",
        product_id: "p1",
        product_slug: "widget",
        created_at: null,
      },
    ]);
    render(<VendorProductQuestionsQueue locale="en" />);
    await screen.findByText("Is this in stock?");
    expect(screen.queryByRole("button", { name: /hide/i })).not.toBeInTheDocument();
  });

  it("does not submit a whitespace-only answer", async () => {
    request.mockResolvedValueOnce([
      {
        id: "q3",
        body: "Size?",
        product_id: "p3",
        product_slug: null,
        created_at: null,
      },
    ]);
    render(<VendorProductQuestionsQueue locale="en" />);
    await screen.findByText("Size?");
    const publish = screen.getByRole("button", { name: "Publish answer" });
    expect(publish).toBeDisabled();

    const textarea = screen.getByLabelText("Your answer");
    await userEvent.type(textarea, "   ");
    expect(publish).toBeDisabled();

    await userEvent.click(publish);
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("publishes a valid answer", async () => {
    request
      .mockResolvedValueOnce([
        {
          id: "q4",
          body: "Warranty?",
          product_id: "p4",
          product_slug: null,
          created_at: null,
        },
      ])
      .mockResolvedValueOnce({ id: "a1" });

    render(<VendorProductQuestionsQueue locale="en" />);
    await screen.findByText("Warranty?");

    await userEvent.type(screen.getByLabelText("Your answer"), "Two years");
    await userEvent.click(screen.getByRole("button", { name: "Publish answer" }));

    await waitFor(() => {
      expect(request).toHaveBeenCalledWith("/questions/q4/answers", {
        method: "POST",
        body: JSON.stringify({ body: "Two years" }),
      });
    });
    expect(screen.queryByText("Warranty?")).not.toBeInTheDocument();
    expect(screen.getByText("Answer published.")).toBeInTheDocument();
  });

  it("refreshes after a 404 on approve", async () => {
    request
      .mockResolvedValueOnce([
        {
          id: "q5",
          body: "Stock?",
          product_id: "p5",
          product_slug: null,
          created_at: null,
        },
      ])
      .mockRejectedValueOnce(new ApiError("missing", "gone", { status: 404 }))
      .mockResolvedValueOnce([]);

    render(<VendorProductQuestionsQueue locale="en" />);
    await screen.findByText("Stock?");

    await userEvent.click(screen.getByRole("button", { name: "Approve" }));

    await waitFor(() => {
      expect(
        screen.getByText("This question was already handled. Refreshing the list."),
      ).toBeInTheDocument();
    });
    expect(request).toHaveBeenCalledTimes(3);
  });

  it("retries after a load failure", async () => {
    request.mockRejectedValueOnce(new Error("network")).mockResolvedValueOnce([]);

    render(<VendorProductQuestionsQueue locale="en" />);
    await screen.findByText("Could not load questions");

    await userEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(screen.getByTestId("vendor-questions-empty")).toBeInTheDocument();
    });
    expect(request).toHaveBeenCalledTimes(2);
  });
});
