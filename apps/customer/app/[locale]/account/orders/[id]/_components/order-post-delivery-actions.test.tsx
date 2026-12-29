// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import ordersMessages from "../../../../../../../../packages/i18n/messages/en/orders.json";

import {
  OrderPostDeliveryActions,
  shouldShowPostDeliveryActions,
} from "./order-post-delivery-actions";
import { REPORT_PROBLEM_HEADING_ID } from "./report-problem-shared";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const labels = {
  actionsTitle: ordersMessages.detail.actionsTitle,
  requestReturn: ordersMessages.detail.requestReturn,
  openDispute: ordersMessages.detail.openDispute,
  disputePage: ordersMessages.detail.disputePage,
};

describe("OrderPostDeliveryActions", () => {
  it("links to return and to the on-page report form for delivered orders", () => {
    const heading = document.createElement("h3");
    heading.id = REPORT_PROBLEM_HEADING_ID;
    const scrollIntoView = vi.fn();
    const focus = vi.fn();
    heading.scrollIntoView = scrollIntoView;
    heading.focus = focus;
    document.body.appendChild(heading);

    render(
      <OrderPostDeliveryActions
        locale="en"
        orderId="order-123"
        status="delivered"
        labels={labels}
      />,
    );

    expect(screen.getByTestId("order-post-delivery-actions")).toBeInTheDocument();
    expect(screen.getByTestId("order-request-return")).toHaveAttribute(
      "href",
      "/en/account/orders/order-123/return",
    );
    const reportLink = screen.getByTestId("order-open-dispute");
    expect(reportLink).toHaveAttribute("href", `#${REPORT_PROBLEM_HEADING_ID}`);
    expect(reportLink).toHaveClass("min-h-11");

    fireEvent.click(reportLink);
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "start" });
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });

    expect(screen.getByTestId("order-view-dispute")).toHaveAttribute(
      "href",
      "/en/account/orders/order-123/dispute",
    );
  });

  it("keeps a dispute page link for delivered orders when a dispute may already be open", () => {
    render(
      <OrderPostDeliveryActions
        locale="en"
        orderId="order-disputed"
        status="delivered"
        labels={labels}
      />,
    );

    expect(screen.getByTestId("order-view-dispute")).toHaveAttribute(
      "href",
      "/en/account/orders/order-disputed/dispute",
    );
  });

  it("hides actions before shipment", () => {
    const { container } = render(
      <OrderPostDeliveryActions
        locale="en"
        orderId="order-123"
        status="processing"
        labels={labels}
      />,
    );
    expect(container).toBeEmptyDOMElement();
    expect(shouldShowPostDeliveryActions("processing")).toBe(false);
    expect(shouldShowPostDeliveryActions("shipped")).toBe(true);
  });
});
