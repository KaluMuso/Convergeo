// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { ListingVisibilityHint } from "./listing-guide";

function renderHint(status: string, productStatus?: string | null) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages }}>
      <ListingVisibilityHint status={status} productStatus={productStatus} />
    </NextIntlClientProvider>,
  );
}

afterEach(cleanup);

describe("ListingVisibilityHint", () => {
  it("does not tell buyers they can order a listing whose product is still in review", () => {
    renderHint("active", "pending_moderation");
    expect(screen.getByText(/waiting for convergeo to approve the product/i)).toBeInTheDocument();
    expect(screen.queryByText(/buyers can see and order this/i)).not.toBeInTheDocument();
  });

  it("still says buyers can order an approved, active listing", () => {
    renderHint("active", "active");
    expect(screen.getByText("Buyers can see and order this")).toBeInTheDocument();
  });

  it("is unchanged for a listing with no canonical product, a draft and a paused listing", () => {
    renderHint("active", null);
    expect(screen.getByText("Buyers can see and order this")).toBeInTheDocument();
    cleanup();
    renderHint("draft", "pending_moderation");
    expect(screen.getByText("Only you can see this")).toBeInTheDocument();
    cleanup();
    renderHint("paused");
    expect(screen.getByText("Hidden from buyers")).toBeInTheDocument();
  });

  it("the in-review chip no longer calls the listing live", () => {
    expect(vendorMessages.listings.manage.productStatus.inReview).not.toMatch(/\blive\b/i);
  });
});
