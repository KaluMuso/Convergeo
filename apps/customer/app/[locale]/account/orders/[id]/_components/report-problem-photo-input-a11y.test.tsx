// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return { ...actual, createApiClient: () => ({ request: vi.fn() }) };
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn() }),
}));

import { ReportProblemBlock, type ReportProblemLabels } from "./report-problem";

const labels: ReportProblemLabels = {
  title: "Report a problem",
  body: "Tell us",
  categoryLabel: "Issue",
  categoryFaulty: "Faulty",
  categoryWrong: "Wrong item",
  categoryNotDelivered: "Not delivered",
  categoryOther: "Something else",
  itemLabel: "Which item?",
  itemChoose: "Choose the item",
  itemUnnamed: "Item",
  itemGift: "free gift",
  itemRequired: "Please choose which item.",
  descriptionLabel: "Describe",
  descriptionPlaceholder: "What happened?",
  evidenceLabel: "Photos",
  evidenceHelp: "Up to 8",
  addEvidence: "Add photo or PDF",
  uploading: "Uploading",
  submit: "Send",
  submitting: "Sending",
  successLane1: "Return started",
  successDispute: "Dispute",
  successSupport: "Support",
  successGuidance: "Guidance",
  error: "Failed",
  requiredDescription: "Describe it",
};

afterEach(() => {
  cleanup();
});

describe("ReportProblemBlock photo input a11y", () => {
  it("names the hidden file input from the visible add-photo control", () => {
    render(
      <ReportProblemBlock
        orderId="order-1"
        items={[{ id: "item-a", title: "Kettle" }]}
        accessToken="t"
        status="delivered"
        labels={labels}
      />,
    );

    const fileInput = screen.getByLabelText("Add photo or PDF");
    expect(fileInput).toHaveAttribute("type", "file");
    expect(fileInput).toHaveClass("sr-only");
  });
});
