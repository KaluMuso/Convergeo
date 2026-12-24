// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ pathname: "/en", push: vi.fn() }));

vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({ push: nav.push }),
}));

import {
  FloatingActions,
  isAccountPath,
  isAuthPath,
  isCheckoutPath,
  isFabLiftedPath,
  isHomePath,
} from "./floating-actions";

const labels = {
  ask: "Ask Vergeo",
  askTitle: "Ask Vergeo",
  askHint: "Describe what you need",
  askPlaceholder: "e.g. solar panel",
  send: "Ask",
  voiceStart: "Speak your question",
  voiceStop: "Stop listening",
  listening: "Listening…",
  voiceUnsupported: "Voice input isn't supported",
  voiceDenied: "Microphone is blocked",
  close: "Close",
  showFooter: "Show site links",
  hideFooter: "Hide site links",
};

afterEach(() => {
  cleanup();
  nav.push.mockReset();
  delete (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition;
});

describe("FloatingActions", () => {
  it("hides the footer on home and opens it as a sheet from the toggle", () => {
    nav.pathname = "/en";
    render(<FloatingActions locale="en" labels={labels} footer={<footer>Site links</footer>} />);
    expect(screen.getByTestId("footer-sheet")).not.toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Show site links" }));
    expect(screen.getByTestId("footer-sheet")).toBeVisible();
    expect(screen.getByRole("button", { name: "Hide site links" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("rests tucked away, shows after a scroll up, tucks again, and hides on scroll down", () => {
    vi.useFakeTimers();
    try {
      nav.pathname = "/en/deals";
      render(<FloatingActions locale="en" labels={labels} footer={null} />);
      const stack = screen.getByTestId("floating-actions");
      expect(stack).toHaveClass("v-fab-stack--tucked");
      const scrollTo = (y: number) => {
        Object.defineProperty(window, "scrollY", { value: y, configurable: true });
        act(() => {
          window.dispatchEvent(new Event("scroll"));
        });
      };
      scrollTo(400);
      expect(stack).toHaveClass("v-fab-stack--tucked");
      scrollTo(300);
      expect(stack).not.toHaveClass("v-fab-stack--tucked");
      act(() => {
        vi.advanceTimersByTime(2600);
      });
      expect(stack).toHaveClass("v-fab-stack--tucked");
      scrollTo(200);
      expect(stack).not.toHaveClass("v-fab-stack--tucked");
      scrollTo(260);
      expect(stack).toHaveClass("v-fab-stack--tucked");
    } finally {
      vi.useRealTimers();
      Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
    }
  });

  it("shows the button briefly after Ask closes so focus lands on something visible", () => {
    vi.useFakeTimers();
    try {
      nav.pathname = "/en/deals";
      render(<FloatingActions locale="en" labels={labels} footer={null} />);
      const stack = screen.getByTestId("floating-actions");
      fireEvent.click(screen.getByTestId("fab-ask"));
      expect(stack).not.toHaveClass("v-fab-stack--tucked");
      fireEvent.keyDown(window, { key: "Escape" });
      expect(stack).not.toHaveClass("v-fab-stack--tucked");
      act(() => {
        vi.advanceTimersByTime(2600);
      });
      expect(stack).toHaveClass("v-fab-stack--tucked");
    } finally {
      vi.useRealTimers();
    }
  });

  it("hides Ask Vergeo when showAskVergeo is false", () => {
    nav.pathname = "/en/deals";
    render(<FloatingActions locale="en" labels={labels} footer={null} showAskVergeo={false} />);
    expect(screen.getByTestId("floating-actions")).toBeInTheDocument();
    expect(screen.queryByTestId("fab-ask")).not.toBeInTheDocument();
  });

  it("shows Ask Vergeo on cart but hides the stack on checkout", () => {
    nav.pathname = "/en/cart";
    const { unmount: unmountCart } = render(
      <FloatingActions locale="en" labels={labels} footer={null} />,
    );
    expect(screen.getByTestId("floating-actions")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask Vergeo" })).toBeInTheDocument();
    unmountCart();

    nav.pathname = "/en/checkout";
    render(<FloatingActions locale="en" labels={labels} footer={null} />);
    expect(screen.queryByTestId("floating-actions")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask Vergeo" })).not.toBeInTheDocument();
  });

  it("lifts the round buttons above the Checkout card on /cart (Ask stays available)", () => {
    nav.pathname = "/en/cart";
    render(<FloatingActions locale="en" labels={labels} footer={null} />);
    expect(screen.getByTestId("floating-actions")).toHaveClass("v-fab-stack--cart");
    expect(screen.getByTestId("fab-ask")).toBeInTheDocument();
  });

  it("keeps the 'Show site links' toggle on phones so home always has footer links", () => {
    nav.pathname = "/en";
    render(<FloatingActions locale="en" labels={labels} footer={<footer>Site links</footer>} />);
    expect(screen.getByTestId("fab-footer-toggle")).not.toHaveClass("max-md:!hidden");
    expect(screen.getByTestId("fab-ask")).not.toHaveClass("max-md:!hidden");
  });

  it("renders the footer inline and no toggle on other pages", () => {
    nav.pathname = "/en/p/solar-panel";
    render(<FloatingActions locale="en" labels={labels} footer={<footer>Site links</footer>} />);
    expect(screen.getByText("Site links")).toBeVisible();
    expect(screen.queryByTestId("fab-footer-toggle")).not.toBeInTheDocument();
    // Product pages raise the stack above the sticky add-to-cart bar.
    expect(screen.getByTestId("floating-actions")).toHaveClass("v-fab-stack--raised");
  });

  it("raises the FAB stack on service and event detail sticky CTAs", () => {
    for (const pathname of ["/en/s/cleaning", "/en/e/summer-fest"]) {
      nav.pathname = pathname;
      const { unmount } = render(<FloatingActions locale="en" labels={labels} footer={null} />);
      expect(screen.getByTestId("floating-actions")).toHaveClass("v-fab-stack--raised");
      unmount();
    }
  });

  it("sends the typed question to Ask Vergeo", () => {
    nav.pathname = "/en/c/all";
    render(<FloatingActions locale="en" labels={labels} footer={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Ask Vergeo" }));
    fireEvent.change(screen.getByTestId("fab-ask-input"), {
      target: { value: "solar panel" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(nav.push).toHaveBeenCalledWith("/en/ask?q=solar%20panel");
  });

  it("offers dictation only where the Web Speech API exists", () => {
    nav.pathname = "/en/c/all";
    const start = vi.fn();
    class FakeRecognition {
      lang = "";
      interimResults = false;
      continuous = false;
      onresult = null;
      onend = null;
      onerror = null;
      start = start;
      stop = vi.fn();
    }
    (window as unknown as { webkitSpeechRecognition: unknown }).webkitSpeechRecognition =
      FakeRecognition;
    render(<FloatingActions locale="en" labels={labels} footer={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Ask Vergeo" }));
    fireEvent.click(screen.getByRole("button", { name: "Speak your question" }));
    expect(start).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Stop listening" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("shows a message instead of silence when the microphone is blocked", () => {
    nav.pathname = "/en/c/all";
    const created: Array<{ onerror: ((e: { error: string }) => void) | null }> = [];
    class FakeRecognition {
      lang = "";
      interimResults = false;
      continuous = false;
      onresult = null;
      onend = null;
      onerror: ((e: { error: string }) => void) | null = null;
      start = vi.fn();
      stop = vi.fn();
      constructor() {
        created.push(this);
      }
    }
    (window as unknown as { webkitSpeechRecognition: unknown }).webkitSpeechRecognition =
      FakeRecognition;
    render(<FloatingActions locale="en" labels={labels} footer={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Ask Vergeo" }));
    fireEvent.click(screen.getByRole("button", { name: "Speak your question" }));
    act(() => created[0]?.onerror?.({ error: "not-allowed" }));
    expect(screen.getByTestId("fab-voice-denied")).toHaveTextContent("Microphone is blocked");
  });

  it("explains when voice input is unavailable", () => {
    nav.pathname = "/en/c/all";
    render(<FloatingActions locale="en" labels={labels} footer={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Ask Vergeo" }));
    expect(screen.getByTestId("fab-voice-unsupported")).toBeInTheDocument();
  });

  it("detects the home path", () => {
    expect(isHomePath("/en", "en")).toBe(true);
    expect(isHomePath("/en/", "en")).toBe(true);
    expect(isHomePath("/en/search", "en")).toBe(false);
  });

  it("lifts the stack on account routes", () => {
    nav.pathname = "/en/account/business";
    render(<FloatingActions locale="en" labels={labels} footer={null} />);
    expect(screen.getByTestId("floating-actions")).toHaveClass("v-fab-stack--account");
  });

  it("detects account paths", () => {
    expect(isAccountPath("/en/account")).toBe(true);
    expect(isAccountPath("/en/account/business")).toBe(true);
    expect(isAccountPath("/en/search")).toBe(false);
  });

  it("hides the marketing footer on auth routes", () => {
    nav.pathname = "/en/login";
    render(<FloatingActions locale="en" labels={labels} footer={<footer>Site links</footer>} />);
    expect(screen.queryByText("Site links")).not.toBeInTheDocument();
  });

  it("lifts the stack on home, help, and saved routes", () => {
    nav.pathname = "/en/help";
    const { unmount } = render(<FloatingActions locale="en" labels={labels} footer={null} />);
    expect(screen.getByTestId("floating-actions")).toHaveClass("v-fab-stack--lifted");
    unmount();
    nav.pathname = "/en/wishlist";
    render(<FloatingActions locale="en" labels={labels} footer={null} />);
    expect(screen.getByTestId("floating-actions")).toHaveClass("v-fab-stack--lifted");
  });

  it("detects auth and lifted paths", () => {
    expect(isAuthPath("/en/login")).toBe(true);
    expect(isAuthPath("/en/signup")).toBe(true);
    expect(isAuthPath("/en/search")).toBe(false);
    expect(isFabLiftedPath("/en", "en")).toBe(true);
    expect(isFabLiftedPath("/en/help", "en")).toBe(true);
    expect(isFabLiftedPath("/en/wishlist", "en")).toBe(true);
    expect(isFabLiftedPath("/en/p/item", "en")).toBe(false);
  });

  it("detects checkout paths for FAB suppression", () => {
    expect(isCheckoutPath("/en/checkout", "en")).toBe(true);
    expect(isCheckoutPath("/en/checkout/card/pay_1", "en")).toBe(true);
    expect(isCheckoutPath("/en/cart", "en")).toBe(false);
    expect(isCheckoutPath("/en/p/item", "en")).toBe(false);
  });
});
