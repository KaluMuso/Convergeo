// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const resend = vi.fn();

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({
    auth: { resend },
  }),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

import { VendorSignupEmailConfirmation } from "./vendor-signup-email-confirmation";

const labels = {
  title: "Open the link in your email",
  body: "Check your inbox.",
  sentTo: "Sent to",
  resend: "Send the link again",
  resendIn: "Send again in {seconds}s",
  resendLoading: "Sending…",
  wrongEmail: "Wrong email? Go back",
  resendFailed: "Resend failed",
  throttled: "Wait {seconds}s",
  generic: "Something went wrong",
};

describe("VendorSignupEmailConfirmation", () => {
  it("offers resend and wrong-email escape from the sign-up dead end", async () => {
    resend.mockResolvedValue({ error: null });
    const onWrongEmail = vi.fn();
    vi.useFakeTimers();
    try {
      render(
        <VendorSignupEmailConfirmation
          email="seller@example.com"
          labels={labels}
          onWrongEmail={onWrongEmail}
        />,
      );

      expect(screen.getByRole("status")).toHaveTextContent("seller@example.com");
      fireEvent.click(screen.getByRole("button", { name: labels.wrongEmail }));
      expect(onWrongEmail).toHaveBeenCalledOnce();

      await act(async () => {
        await vi.advanceTimersByTimeAsync(61_000);
      });
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: labels.resend }));
      });
      expect(resend).toHaveBeenCalledWith({
        type: "signup",
        email: "seller@example.com",
      });
    } finally {
      vi.useRealTimers();
    }
  });
});
