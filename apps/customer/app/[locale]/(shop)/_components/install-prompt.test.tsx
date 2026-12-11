// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import commonMessages from "../../../../../../packages/i18n/messages/en/common.json";

import {
  CART_ENGAGED_KEY,
  INSTALL_DISMISS_KEY,
  INSTALL_REPROMPT_MS,
  MIN_VISITS_FOR_INSTALL,
  VISIT_COUNT_KEY,
  isInstallBlockedRoute,
  promptSkipWaiting,
  PwaShopPrompts,
  shouldShowForEngagement,
  shouldShowInstallPrompt,
} from "./install-prompt";

const install = commonMessages.install;

const cartStoreMocks = vi.hoisted(() => ({
  cart: null as null | { items: unknown[] },
}));

vi.mock("./cart/cart-store", () => ({
  getCartItemCount: (cart: { items: unknown[] } | null) => cart?.items.length ?? 0,
  useCartStore: () => ({ cart: cartStoreMocks.cart }),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/en/search",
}));

afterEach(cleanup);
beforeEach(() => {
  window.localStorage.clear();
  cartStoreMocks.cart = null;
  window.matchMedia ??= (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  });
});

function renderPrompt(installEnabled = true) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ common: commonMessages }} onError={() => {}}>
      <PwaShopPrompts installEnabled={installEnabled} />
    </NextIntlClientProvider>,
  );
}

function fireBeforeInstall() {
  const event = new Event("beforeinstallprompt");
  Object.assign(event, {
    prompt: vi.fn().mockResolvedValue(undefined),
    userChoice: Promise.resolve({ outcome: "accepted" as const }),
  });
  act(() => {
    window.dispatchEvent(event);
  });
  return event;
}

function seedEngagedVisit() {
  window.localStorage.setItem(VISIT_COUNT_KEY, String(MIN_VISITS_FOR_INSTALL));
}

describe("install prompt frequency cap", () => {
  it("shows when never dismissed", () => {
    expect(shouldShowInstallPrompt(null, Date.now())).toBe(true);
  });

  it("suppresses within the re-prompt window, re-shows after it", () => {
    const now = 1_000_000_000_000;
    expect(shouldShowInstallPrompt(now - 1000, now)).toBe(false);
    expect(shouldShowInstallPrompt(now - INSTALL_REPROMPT_MS - 1, now)).toBe(true);
  });
});

describe("install engagement gating", () => {
  it("requires a second visit or cart engagement", () => {
    expect(shouldShowForEngagement(1, false)).toBe(false);
    expect(shouldShowForEngagement(2, false)).toBe(true);
    expect(shouldShowForEngagement(1, true)).toBe(true);
  });

  it("blocks checkout, cart, and payment routes", () => {
    expect(isInstallBlockedRoute("/en/cart")).toBe(true);
    expect(isInstallBlockedRoute("/en/checkout/contact")).toBe(true);
    expect(isInstallBlockedRoute("/en/pay/status")).toBe(true);
    expect(isInstallBlockedRoute("/en/search")).toBe(false);
  });
});

describe("install prompt component", () => {
  it("appears on beforeinstallprompt after engagement and dismiss caps re-prompts", async () => {
    const user = userEvent.setup();
    seedEngagedVisit();
    renderPrompt();
    expect(screen.queryByText(install.title)).not.toBeInTheDocument();

    fireBeforeInstall();
    expect(await screen.findByText(install.title)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: install.dismiss }));
    expect(screen.queryByText(install.title)).not.toBeInTheDocument();
    expect(window.localStorage.getItem(INSTALL_DISMISS_KEY)).not.toBeNull();
  });

  it("stays hidden on first visit without cart engagement", () => {
    renderPrompt();
    fireBeforeInstall();
    expect(screen.queryByText(install.title)).not.toBeInTheDocument();
  });

  it("shows after cart engagement even on first visit", async () => {
    window.localStorage.setItem(VISIT_COUNT_KEY, "1");
    window.localStorage.setItem(CART_ENGAGED_KEY, "1");
    renderPrompt();
    fireBeforeInstall();
    expect(await screen.findByText(install.title)).toBeInTheDocument();
  });

  it("stays hidden when dismissed recently (frequency-capped, no nag)", () => {
    seedEngagedVisit();
    window.localStorage.setItem(INSTALL_DISMISS_KEY, String(Date.now()));
    renderPrompt();
    fireBeforeInstall();
    expect(screen.queryByText(install.title)).not.toBeInTheDocument();
  });

  it("does not mount install UI when the feature flag is off", () => {
    seedEngagedVisit();
    renderPrompt(false);
    fireBeforeInstall();
    expect(screen.queryByText(install.title)).not.toBeInTheDocument();
  });
});

describe("safe SW update handshake", () => {
  it("posts SKIP_WAITING to the waiting worker (user-triggered, not silent)", () => {
    const postMessage = vi.fn();
    const registration = {
      waiting: { postMessage },
    } as unknown as ServiceWorkerRegistration;
    promptSkipWaiting(registration);
    expect(postMessage).toHaveBeenCalledWith({ type: "SKIP_WAITING" });
  });

  it("no-ops when there is no waiting worker", () => {
    const registration = {
      waiting: null,
    } as unknown as ServiceWorkerRegistration;
    expect(() => promptSkipWaiting(registration)).not.toThrow();
  });
});
