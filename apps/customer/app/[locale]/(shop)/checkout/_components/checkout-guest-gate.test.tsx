// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CheckoutGuestGate } from "./checkout-guest-gate";
import { GuestSignInPrompt } from "./guest-sign-in-prompt";

const { sessionState, refreshCart } = vi.hoisted(() => ({
  sessionState: {
    session: null as null | { access_token: string },
    loading: false,
  },
  refreshCart: vi.fn(),
}));

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => sessionState,
}));
vi.mock("../../_components/cart/mini-cart-drawer", () => ({ refreshCart }));

function renderGate() {
  return render(
    <CheckoutGuestGate
      locale="fr"
      title="title"
      body="body"
      signIn="sign in"
      createAccount="create"
      loading="loading"
      browse="see products"
      empty={<p>empty cart</p>}
      checkout={<p>checkout shell</p>}
    />,
  );
}

beforeEach(() => {
  sessionState.session = null;
  sessionState.loading = false;
  refreshCart.mockReset();
});
afterEach(cleanup);

describe("CheckoutGuestGate", () => {
  it.each([
    ["product lines", { items: [{}], ticket_lines: [] }],
    ["ticket lines", { items: [], ticket_lines: [{}] }],
  ])("asks a guest with %s to sign in and come back", async (_name, cart) => {
    refreshCart.mockResolvedValue(cart);
    renderGate();
    expect(await screen.findByRole("link", { name: "sign in" })).toHaveAttribute(
      "href",
      "/fr/login?next=%2Ffr%2Fcheckout",
    );
    expect(screen.getByRole("link", { name: "create" })).toHaveAttribute(
      "href",
      "/fr/signup?next=%2Ffr%2Fcheckout",
    );
    expect(screen.queryByText("empty cart")).not.toBeInTheDocument();
  });

  it("shows the empty state only once the browser confirms it", async () => {
    refreshCart.mockResolvedValue({ items: [], ticket_lines: [] });
    renderGate();
    expect(screen.queryByText("empty cart")).not.toBeInTheDocument();
    expect(await screen.findByText("empty cart")).toBeInTheDocument();
  });

  it.each([
    ["returns nothing", () => Promise.resolve(null)],
    ["throws", () => Promise.reject(new Error("offline"))],
  ])("does not claim the cart is empty when the read %s", async (_name, read) => {
    refreshCart.mockImplementation(read);
    renderGate();
    expect(await screen.findByText("checkout shell")).toBeInTheDocument();
    expect(screen.queryByText("empty cart")).not.toBeInTheDocument();
  });

  it("goes to checkout when the browser has a session the server missed", () => {
    sessionState.session = { access_token: "t" };
    renderGate();
    expect(screen.getByText("checkout shell")).toBeInTheDocument();
    expect(refreshCart).not.toHaveBeenCalled();
  });

  it("waits for the session before reading the cart", () => {
    sessionState.loading = true;
    renderGate();
    expect(screen.getByRole("status")).toHaveTextContent("loading");
    expect(screen.getByRole("link", { name: "see products" })).toHaveAttribute("href", "/fr");
    expect(refreshCart).not.toHaveBeenCalled();
  });

  it.each([
    ["returns nothing", () => Promise.resolve(null)],
    ["throws", () => Promise.reject(new Error("offline"))],
  ])(
    "with codes off and the cart read that %s, the sign-in and sign-up links show",
    async (_n, read) => {
      refreshCart.mockImplementation(read);
      render(
        <CheckoutGuestGate
          locale="fr"
          title="title"
          body="body"
          signIn="sign in"
          createAccount="create"
          loading="loading"
          browse="see products"
          empty={<p>empty cart</p>}
          checkout={
            <GuestSignInPrompt
              locale="fr"
              labels={{ title: "t", body: "b", signIn: "sign in 2", createAccount: "create 2" }}
            />
          }
        />,
      );
      expect(await screen.findByRole("link", { name: "sign in 2" })).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "create 2" })).toBeInTheDocument();
    },
  );
});
