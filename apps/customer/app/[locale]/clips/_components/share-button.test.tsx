// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import clipsMessages from "../../../../../../packages/i18n/messages/en/clips.json";

import { ClipShareButton, clipShareUrl } from "./share-button";

function renderButton(locale = "en") {
  return render(
    <NextIntlClientProvider locale={locale} messages={{ clips: clipsMessages }} onError={() => {}}>
      <ClipShareButton clipId="clip 1" vendorName="Alpha Traders" />
    </NextIntlClientProvider>,
  );
}

function setNavigator(key: "share" | "clipboard", value: unknown): void {
  Object.defineProperty(window.navigator, key, { configurable: true, value });
}

afterEach(() => {
  cleanup();
  setNavigator("share", undefined);
  setNavigator("clipboard", undefined);
});

describe("clip share button", () => {
  it("links to the per-clip page in the current locale", () => {
    expect(clipShareUrl("https://www.vergeo5.com", "bem", "abc/1")).toBe(
      "https://www.vergeo5.com/bem/clips/abc%2F1",
    );
  });

  it("opens the system share sheet with the clip page and vendor title", async () => {
    // user-event installs its own clipboard, so stub the browser after it.
    const user = userEvent.setup();
    const share = vi.fn().mockResolvedValue(undefined);
    setNavigator("share", share);
    renderButton();

    await user.click(screen.getByTestId("clip-share-button"));

    expect(share).toHaveBeenCalledWith({
      title: "Alpha Traders on Convergeo",
      url: `${window.location.origin}/en/clips/clip%201`,
    });
    expect(screen.getByTestId("clip-share-status")).toBeEmptyDOMElement();
  });

  it("copies the link where there is no share sheet", async () => {
    // user-event installs its own clipboard, so stub the browser after it.
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    setNavigator("share", undefined);
    setNavigator("clipboard", { writeText });
    renderButton();

    await user.click(screen.getByTestId("clip-share-button"));

    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/en/clips/clip%201`);
    await waitFor(() =>
      expect(screen.getByTestId("clip-share-status")).toHaveTextContent("Link copied"),
    );
  });

  it("says nothing when the person closes the share sheet", async () => {
    // user-event installs its own clipboard, so stub the browser after it.
    const user = userEvent.setup();
    const abort = Object.assign(new Error("closed"), { name: "AbortError" });
    setNavigator("share", vi.fn().mockRejectedValue(abort));
    renderButton();

    await user.click(screen.getByTestId("clip-share-button"));

    expect(screen.getByTestId("clip-share-status")).toBeEmptyDOMElement();
  });

  it("says the link could not be copied when copying fails", async () => {
    // user-event installs its own clipboard, so stub the browser after it.
    const user = userEvent.setup();
    setNavigator("share", undefined);
    setNavigator("clipboard", { writeText: vi.fn().mockRejectedValue(new Error("denied")) });
    renderButton();

    await user.click(screen.getByTestId("clip-share-button"));

    await waitFor(() =>
      expect(screen.getByTestId("clip-share-status")).toHaveTextContent("Could not copy the link"),
    );
  });
});
