// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import type { CheckoutShellLabels } from "./step-fulfilment";

/**
 * Checkout loading layout-stability contract (Run #68 CLS).
 *
 * The checkout route's vitals sample sat at ~0.21 CLS against a 0.20 ceiling,
 * failing or passing on timing alone. The cause was structural: the
 * session-loading state rendered only a heading and a one-line "Loading…"
 * paragraph, then swapped in the full Stepper + first-step surface once
 * useSession resolved — a late shift of most of the viewport.
 *
 * These tests assert the geometry that arrives next is RESERVED while loading,
 * rather than asserting a CLS number (jsdom does no layout, and the E2E budget
 * is the place that measures). The invariant that was actually violated is
 * "the Stepper appears late", so that is what is pinned here.
 */

const sessionState = {
  session: null as { access_token: string } | null,
  loading: true,
};
const effects = vi.hoisted(() => ({
  api: vi.fn(),
  browser: vi.fn(),
  session: vi.fn(),
}));

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: effects.session,
  getReadyCustomerSession: vi.fn(),
  customerAuth: {
    snapshot: () => ({ ...sessionState, error: null, generation: 0 }),
    subscribe: () => () => undefined,
  },
}));
effects.session.mockImplementation(() => sessionState);

vi.mock("@vergeo/config", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@vergeo/config")>()),
  createApiClient: effects.api,
}));
vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: effects.browser,
}));

const push = vi.fn();
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace, refresh: vi.fn() }),
}));
vi.mock("./step-contact-lazy", async () => {
  const contact = await vi.importActual<typeof import("./step-contact")>("./step-contact");
  return { StepContactLazy: contact.StepContact };
});
vi.mock("../../_components/cart/cart-store", () => ({
  useCartStore: () => ({
    cart: {
      cart_id: "fixture-cart",
      items: [{ id: "line-1" }],
      vendor_groups: [],
      subtotal_ngwee: 100,
      conflicts: [],
    },
    loading: false,
    loadError: false,
  }),
}));

const { CheckoutShell } = await import("./step-fulfilment");

const messages = checkoutMessages.checkout;

// Nested groups are spread straight from the message catalogue so every leaf
// resolveLabels() reads is a real string. Renamed *Template keys are unused by
// the loading branch under test.
const labels = {
  pageTitle: messages.pageTitle,
  stepAnnouncementTemplate: messages.stepAnnouncement,
  doneIndicator: messages.doneIndicator,
  steps: messages.steps,
  contact: messages.contact,
  fulfilment: messages.fulfilment,
  payment: messages.payment,
  review: messages.review,
  countdown: messages.countdown,
  reservationExpired: messages.reservationExpired,
  loading: messages.loading,
  error: messages.error,
  emptyCart: messages.emptyCart,
  continueShopping: checkoutMessages.cart.browseCta,
  returnsCta: checkoutMessages.cart.emptyReturnsCta,
} as unknown as CheckoutShellLabels;

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  sessionState.session = null;
  sessionState.loading = true;
  effects.session.mockReset().mockImplementation(() => sessionState);
});

describe("checkout loading layout stability", () => {
  it("reserves the Stepper while the session is still resolving", () => {
    sessionState.loading = true;

    render(<CheckoutShell locale="en" labels={labels} />);

    // The exact geometry that used to arrive late and shift the page.
    expect(screen.getByText(messages.steps.contact)).toBeInTheDocument();
    expect(screen.getByText(messages.steps.fulfilment)).toBeInTheDocument();
    expect(screen.getByText(messages.steps.payment)).toBeInTheDocument();
    expect(screen.getByText(messages.steps.review)).toBeInTheDocument();
  });

  it("reserves the first-step surface while loading", () => {
    sessionState.loading = true;

    render(<CheckoutShell locale="en" labels={labels} />);

    expect(screen.getByTestId("checkout-loading-skeleton")).toBeInTheDocument();
  });

  it("server-renders localized public contact copy before session resolution", () => {
    const localizedLabels = {
      ...labels,
      contact: {
        ...labels.contact,
        title: "Coordonnées",
        subtitle: "Recevez des nouvelles.",
      },
    };
    const markup = renderToString(<CheckoutShell locale="fr" labels={localizedLabels} />);
    const serverDocument = new DOMParser().parseFromString(markup, "text/html");

    expect(serverDocument.querySelector("h2")?.textContent).toBe("Coordonnées");
    expect(serverDocument.body.textContent).toContain("Recevez des nouvelles.");
    expect(serverDocument.querySelector('input[type="tel"]')).not.toBeNull();
    expect(serverDocument.querySelector("form, button")).toBeNull();
    expect(serverDocument.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(effects.session).toHaveBeenCalledTimes(1);
    expect(effects.api).not.toHaveBeenCalled();
    expect(effects.browser).not.toHaveBeenCalled();
  });

  it("retains the public intro and reserved controls through both independent session loads", () => {
    const { container, rerender } = render(<CheckoutShell locale="en" labels={labels} />);
    const title = screen.getByRole("heading", { name: messages.contact.title });
    const subtitle = screen.getByText(messages.contact.subtitle);
    expect(effects.session).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("textbox", { name: messages.contact.nationalNumber })).toHaveAttribute(
      "readonly",
    );

    // The shell is ready, but the newly mounted StepContact's own session hook
    // is still resolving. No form or authenticated completion may run yet.
    effects.session
      .mockReturnValueOnce({ session: null, loading: false })
      .mockReturnValue({ session: null, loading: true });
    rerender(<CheckoutShell locale="en" labels={labels} />);
    expect(screen.getByRole("heading", { name: messages.contact.title })).toBe(title);
    expect(screen.getByText(messages.contact.subtitle)).toBe(subtitle);
    expect(screen.getByTestId("checkout-loading-skeleton")).toHaveAttribute("aria-busy", "true");
    expect(container.querySelectorAll('[data-testid="skeleton"]')).toHaveLength(0);
    expect(screen.getByRole("textbox", { name: messages.contact.nationalNumber })).toHaveAttribute(
      "readonly",
    );
    expect(effects.api).not.toHaveBeenCalled();
    expect(effects.browser).not.toHaveBeenCalled();

    effects.session.mockReturnValue({ session: null, loading: false });
    rerender(<CheckoutShell locale="en" labels={labels} />);
    expect(screen.getByRole("heading", { name: messages.contact.title })).toBe(title);
    expect(screen.getByText(messages.contact.subtitle)).toBe(subtitle);
    expect(screen.getAllByRole("heading", { name: messages.contact.title })).toHaveLength(1);
    expect(screen.getAllByText(messages.contact.subtitle)).toHaveLength(1);
    expect(screen.queryByTestId("checkout-loading-skeleton")).not.toBeInTheDocument();
    expect(screen.queryByText(messages.loading)).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: messages.contact.nationalNumber })).toBeEnabled();
    expect(effects.api).not.toHaveBeenCalled();
    expect(effects.browser).not.toHaveBeenCalled();
  });

  it("keeps the page heading and outer rhythm identical to the resolved state", () => {
    sessionState.loading = true;
    const { container: loadingContainer } = render(<CheckoutShell locale="en" labels={labels} />);
    const loadingRoot = loadingContainer.firstElementChild;
    const loadingHeading = screen.getByRole("heading", {
      name: messages.pageTitle,
    });
    expect(loadingHeading).toBeInTheDocument();

    cleanup();

    // Anonymous, resolved session: the real first-step surface.
    sessionState.loading = false;
    sessionState.session = null;
    const { container: resolvedContainer } = render(<CheckoutShell locale="en" labels={labels} />);
    const resolvedRoot = resolvedContainer.firstElementChild;

    // Same outer spacing class in both states — a different rhythm here is
    // itself a layout shift at the moment of the swap.
    expect(loadingRoot?.className).toBe(resolvedRoot?.className);
    expect(screen.getByRole("heading", { name: messages.pageTitle })).toBeInTheDocument();
  });

  it("announces loading accessibly without fabricating content", () => {
    sessionState.loading = true;

    render(<CheckoutShell locale="en" labels={labels} />);

    // Status still announced for assistive tech...
    const status = screen.getByText(messages.loading);
    expect(status).toHaveClass("sr-only");

    // ...while pulse placeholders stay decorative.
    const skeleton = screen.getByTestId("checkout-loading-skeleton");
    expect(skeleton.querySelector('input[type="tel"]')).not.toBeNull();
    for (const placeholder of skeleton.querySelectorAll('[aria-hidden="true"]')) {
      expect(placeholder).not.toBeNull();
    }
  });
});
