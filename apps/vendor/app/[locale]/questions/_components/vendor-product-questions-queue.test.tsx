// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@vergeo/config";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { VendorProductQuestionsQueue } from "./vendor-product-questions-queue";

const request = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "tok" } }),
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
  });

  it("shows empty state when the pending list is empty", async () => {
    request.mockResolvedValueOnce([]);
    render(<VendorProductQuestionsQueue locale="en" />);
    await waitFor(() => {
      expect(screen.getByTestId("vendor-questions-empty")).toBeInTheDocument();
    });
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
});
