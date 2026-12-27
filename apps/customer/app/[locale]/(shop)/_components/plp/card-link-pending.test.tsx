// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const status = vi.hoisted(() => ({ pending: false }));

vi.mock("next/link", () => ({ useLinkStatus: () => status }));

import { CardLinkPending } from "./card-link-pending";

afterEach(() => {
  cleanup();
  status.pending = false;
});

describe("CardLinkPending", () => {
  it("shows nothing while the link is idle", () => {
    render(<CardLinkPending />);
    expect(screen.queryByTestId("card-link-pending")).toBeNull();
  });

  it("shows an aria-hidden bar while the product page is loading", () => {
    status.pending = true;
    const { container } = render(<CardLinkPending />);
    const bar = screen.getByTestId("card-link-pending");
    expect(bar).toHaveAttribute("aria-hidden", "true");
    // Drawn on the page body, outside the card, so it is not hidden behind the sticky header.
    expect(bar.parentElement).toBe(document.body);
    // The card dims through a marker that stays inside the card's link.
    expect(container.querySelector("[data-link-pending]")).not.toBeNull();
  });
});
