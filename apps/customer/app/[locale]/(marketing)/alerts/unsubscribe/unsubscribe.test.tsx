import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import UnsubscribeAlertPage, { generateMetadata } from "./page";

vi.mock("next-intl/server", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next-intl/server")>()),
  setRequestLocale: vi.fn(),
}));
vi.mock("../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

const TOKEN = "Ab_-".repeat(16);
const fetchMock = vi.fn();

async function renderPage(token?: string | string[], locale = "en") {
  render(
    await UnsubscribeAlertPage({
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

describe("alert unsubscribe page", () => {
  it("does nothing until the button is pressed, then turns the alert off once", async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    await renderPage(TOKEN);
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Turn off this alert" }));
    expect(await screen.findByRole("heading", { name: "This alert is off" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith(
      `https://api.example.test/alerts/unsubscribe?token=${TOKEN}`,
      expect.objectContaining({ method: "POST" }),
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("takes the token out of the address bar and still works", async () => {
    window.history.replaceState(null, "", `/en/alerts/unsubscribe?token=${TOKEN}`);
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    await renderPage(TOKEN);
    expect(window.location.search).toBe("");
    fireEvent.click(screen.getByRole("button"));
    await screen.findByRole("heading", { name: "This alert is off" });
    expect(fetchMock.mock.calls[0]?.[0]).toContain(TOKEN);
  });

  it.each([undefined, "", "short", `${TOKEN}x`, "<script>", [TOKEN, TOKEN]])(
    "says the link does not work for %j without calling the API",
    async (token) => {
      await renderPage(token);
      expect(screen.getByRole("heading", { name: "This link does not work" })).toBeTruthy();
      expect(screen.queryByRole("button")).toBeNull();
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it("says the link does not work when the API refuses the token", async () => {
    fetchMock.mockResolvedValue({ ok: false, status: 404 });
    await renderPage(TOKEN);
    fireEvent.click(screen.getByRole("button"));
    expect(await screen.findByRole("heading", { name: "This link does not work" })).toBeTruthy();
  });

  it.each([
    ["server error", () => Promise.resolve({ ok: false, status: 500 })],
    ["rate limit", () => Promise.resolve({ ok: false, status: 429 })],
    ["no network", () => Promise.reject(new Error("offline"))],
  ])("never claims success after a %s and lets the person try again", async (_name, reply) => {
    fetchMock.mockImplementation(reply);
    await renderPage(TOKEN);
    fireEvent.click(screen.getByRole("button"));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByText("This alert is off")).toBeNull();
    expect(screen.getByRole("button", { name: "Turn off this alert" })).toBeTruthy();
  });

  it("is kept out of search engines and leaks no referrer", async () => {
    const metadata = await generateMetadata({
      params: Promise.resolve({ locale: "en" }),
      searchParams: Promise.resolve({}),
    });
    expect(metadata.robots).toEqual({ index: false, follow: false });
    expect(metadata.referrer).toBe("no-referrer");
  });

  it("shows no placeholder mark in Bemba or Nyanja", async () => {
    for (const locale of ["bem", "nya"]) {
      await renderPage(TOKEN, locale);
      expect(document.body.textContent).toContain("Turn off this alert");
      expect(document.body.textContent).not.toContain("⚠");
      cleanup();
    }
  });
});
