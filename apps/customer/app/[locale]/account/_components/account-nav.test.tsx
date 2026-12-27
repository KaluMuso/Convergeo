// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ pathname: "/en/account", search: "" }));

vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(nav.search),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("./sign-out-button", () => ({ SignOutButton: () => null }));

const { AccountNav } = await import("./account-nav");

const labels = {
  ariaLabel: "Account",
  overview: "Overview",
  orders: "Orders",
  returns: "Returns",
  rewards: "Rewards",
  tickets: "Tickets",
  jobs: "Jobs",
  quotes: "Quotes",
  enquiries: "Messages",
  saved: "Saved",
  following: "Following",
  addresses: "Addresses",
  preferences: "Preferences",
  profile: "Profile",
  privacy: "Privacy",
  business: "Business",
  signOut: "Sign out",
  signingOut: "Signing out",
};

function activeNames(): string[] {
  return screen
    .getAllByRole("link")
    .filter((el) => el.getAttribute("aria-current") === "page")
    .map((el) => el.textContent ?? "");
}

afterEach(() => {
  cleanup();
  nav.pathname = "/en/account";
  nav.search = "";
});

describe("AccountNav orders / returns active state", () => {
  it("marks only Orders active on /account/orders", () => {
    nav.pathname = "/en/account/orders";
    render(<AccountNav locale="en" labels={labels} />);
    expect(activeNames()).toEqual(["Orders"]);
  });

  it("marks only Orders active on an order detail page", () => {
    nav.pathname = "/en/account/orders/ord-1";
    render(<AccountNav locale="en" labels={labels} />);
    expect(activeNames()).toEqual(["Orders"]);
  });

  it("marks only Returns active when from=returns", () => {
    nav.pathname = "/en/account/orders";
    nav.search = "from=returns";
    render(<AccountNav locale="en" labels={labels} />);
    expect(activeNames()).toEqual(["Returns"]);
  });

  it("marks neither active elsewhere", () => {
    nav.pathname = "/en/account/tickets";
    render(<AccountNav locale="en" labels={labels} showTickets />);
    expect(activeNames()).toEqual(["Tickets"]);
  });
});

// jsdom has no PointerEvent: give it pointerType/clientX/button via MouseEvent.
class FakePointerEvent extends MouseEvent {
  pointerType: string;
  constructor(type: string, init: MouseEventInit & { pointerType?: string } = {}) {
    super(type, init);
    this.pointerType = init.pointerType ?? "mouse";
  }
}
vi.stubGlobal("PointerEvent", FakePointerEvent);

function stubOverflow(rail: HTMLElement) {
  Object.defineProperty(rail, "scrollWidth", { configurable: true, value: 1200 });
  Object.defineProperty(rail, "clientWidth", { configurable: true, value: 328 });
}

describe("AccountNav horizontal scrolling", () => {
  it("drags the rail with a mouse and does not follow the link that ends the drag", () => {
    render(<AccountNav locale="en" labels={labels} />);
    const rail = screen.getByTestId("account-nav-rail");
    stubOverflow(rail);
    rail.scrollLeft = 100;
    fireEvent.pointerDown(rail, { pointerType: "mouse", button: 0, clientX: 300 });
    fireEvent.pointerMove(rail, { pointerType: "mouse", clientX: 240 });
    expect(rail.scrollLeft).toBe(160);
    fireEvent.pointerUp(rail, { pointerType: "mouse" });
    const link = screen.getByRole("link", { name: "Orders" });
    const notPrevented = fireEvent.click(link);
    expect(notPrevented).toBe(false);
    // The next plain click is a real tap again.
    expect(fireEvent.click(link)).toBe(true);
  });

  it("leaves touch pointers to native scrolling", () => {
    render(<AccountNav locale="en" labels={labels} />);
    const rail = screen.getByTestId("account-nav-rail");
    rail.scrollLeft = 100;
    fireEvent.pointerDown(rail, { pointerType: "touch", button: 0, clientX: 300 });
    fireEvent.pointerMove(rail, { pointerType: "touch", clientX: 200 });
    expect(rail.scrollLeft).toBe(100);
  });

  it("shows a right arrow when more tabs exist and scrolls the rail when tapped", async () => {
    const scrollBy = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollBy", {
      configurable: true,
      value: scrollBy,
    });
    render(<AccountNav locale="en" labels={labels} />);
    const rail = screen.getByTestId("account-nav-rail");
    stubOverflow(rail);
    fireEvent.scroll(rail);
    const arrow = await screen.findByTestId("account-nav-arrow-right");
    fireEvent.click(arrow);
    expect(scrollBy).toHaveBeenCalledWith(expect.objectContaining({ left: expect.any(Number) }));
    expect(screen.queryByTestId("account-nav-arrow-left")).not.toBeInTheDocument();
  });
});
