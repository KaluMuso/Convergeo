import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import UnsubscribeOffersPage, { generateMetadata } from "./page";

vi.mock("next-intl/server", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next-intl/server")>()),
  setRequestLocale: vi.fn(),
}));
vi.mock("../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

const TOKEN = "Ab_-".repeat(16);
const fetchMock = vi.fn();

async function renderPage(token?: string, locale = "en") {
  render(
    await UnsubscribeOffersPage({
      params: Promise.resolve({ locale }),
      searchParams: Promise.resolve({ token }),
    }),
  );
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("offer email unsubscribe page", () => {
  it("does nothing until the button is pressed, then stops offer emails only", async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    await renderPage(TOKEN);
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Stop offer emails" }));
    expect(await screen.findByRole("heading", { name: "Offer emails are off" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith(
      `https://api.example.test/marketing-email/unsubscribe?token=${TOKEN}`,
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("says a broken link does not work without calling the API", async () => {
    await renderPage("short");
    expect(screen.getByRole("heading", { name: "This link does not work" })).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("never claims success after a server error", async () => {
    fetchMock.mockResolvedValue({ ok: false, status: 500 });
    await renderPage(TOKEN);
    fireEvent.click(screen.getByRole("button"));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByText("Offer emails are off")).toBeNull();
  });

  it("is kept out of search engines and leaks no referrer", async () => {
    const metadata = await generateMetadata({
      params: Promise.resolve({ locale: "en" }),
      searchParams: Promise.resolve({}),
    });
    expect(metadata.robots).toEqual({ index: false, follow: false });
    expect(metadata.referrer).toBe("no-referrer");
  });

  it("shows plain English, not a placeholder mark, in Bemba and Nyanja", async () => {
    for (const locale of ["bem", "nya"]) {
      await renderPage(TOKEN, locale);
      expect(document.body.textContent).toContain("Stop offer emails");
      expect(document.body.textContent).not.toContain("⚠");
      cleanup();
    }
  });
});
