// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("../../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return { ...actual, createApiClient: () => ({ request }) };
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
  addEvidence: "Add",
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

const two = [
  { id: "item-a", title: "Kettle" },
  { id: "item-b", title: null },
];

function renderBlock(
  items: { id: string; title: string | null; variant?: string | null; gift?: boolean }[],
) {
  render(
    <ReportProblemBlock
      orderId="order-1"
      items={items}
      accessToken="t"
      status="delivered"
      labels={labels}
    />,
  );
}

function describeAndSend() {
  fireEvent.change(screen.getByPlaceholderText("What happened?"), {
    target: { value: "Broken" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

afterEach(() => {
  cleanup();
  request.mockReset();
});

describe("report a problem item picker", () => {
  it("tells two sizes of the same item apart", () => {
    renderBlock([
      { id: "item-a", title: "T-shirt", variant: "Size: M" },
      { id: "item-b", title: "T-shirt", variant: "Size: L" },
    ]);
    expect(screen.getByRole("option", { name: "T-shirt (Size: M)" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "T-shirt (Size: L)" })).toBeInTheDocument();
  });

  it("marks a free gift so it is not mistaken for the paid item", () => {
    renderBlock([
      { id: "item-a", title: "T-shirt" },
      { id: "item-b", title: "T-shirt", gift: true },
    ]);
    expect(screen.getByRole("option", { name: "T-shirt" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "T-shirt - free gift" })).toBeInTheDocument();
  });

  it("asks which item when the order has several, and will not send without a choice", async () => {
    renderBlock(two);
    expect(screen.getByLabelText("Which item?")).toBeInTheDocument();
    describeAndSend();
    expect(await screen.findByText("Please choose which item.")).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
  });

  it("sends the chosen item", async () => {
    request.mockResolvedValue({
      order_id: "order-1",
      route: "lane1",
      within_window: true,
    });
    renderBlock(two);
    fireEvent.change(screen.getByLabelText("Which item?"), {
      target: { value: "item-b" },
    });
    describeAndSend();
    await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
    const body = JSON.parse(request.mock.calls[0]![1].body as string) as Record<string, unknown>;
    expect(body.order_item_id).toBe("item-b");
  });

  it("shows no picker and sends no item for a single-item order", async () => {
    request.mockResolvedValue({
      order_id: "order-1",
      route: "lane1",
      within_window: true,
    });
    renderBlock([{ id: "item-a", title: "Kettle" }]);
    expect(screen.queryByLabelText("Which item?")).not.toBeInTheDocument();
    describeAndSend();
    await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
    const body = JSON.parse(request.mock.calls[0]![1].body as string) as Record<string, unknown>;
    expect(body).not.toHaveProperty("order_item_id");
  });

  it("does not ask for an item when the order was not delivered", () => {
    renderBlock(two);
    fireEvent.change(screen.getByLabelText("Issue"), {
      target: { value: "not_delivered" },
    });
    expect(screen.queryByLabelText("Which item?")).not.toBeInTheDocument();
  });
});
