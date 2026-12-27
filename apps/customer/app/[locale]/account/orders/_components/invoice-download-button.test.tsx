import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../lib/api-base-url", () => ({ getApiBaseUrl: () => "https://api.test" }));

import { InvoiceDownloadButton } from "./invoice-download-button";

const ORDER = "0a1b2c3d-0000-4000-8000-000000000001";
const fetchMock = vi.fn();
const saved: { href: string; name: string }[] = [];

function renderButton() {
  render(
    <InvoiceDownloadButton
      orderId={ORDER}
      accessToken="token-1"
      label="Download"
      errorLabel="Could not download"
    />,
  );
  return userEvent.setup().click(screen.getByRole("button", { name: "Download" }));
}

beforeEach(() => {
  saved.length = 0;
  vi.stubGlobal("fetch", fetchMock);
  URL.createObjectURL = vi.fn(() => "blob:invoice");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push({ href: this.href, name: this.download });
  });
});

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("InvoiceDownloadButton", () => {
  it("saves the PDF fetched with the buyer's own sign-in, without making a link", async () => {
    fetchMock.mockResolvedValueOnce(new Response("%PDF-", { status: 200 }));
    await renderButton();
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]).toEqual({ href: "blob:invoice", name: "convergeo-invoice-0a1b2c3d.pdf" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`https://api.test/invoices/${ORDER}`);
    expect(init.headers).toEqual({ Authorization: "Bearer token-1" });
    expect(document.querySelector("a")).toBeNull();
  });

  it.each([
    ["the server refuses", () => Promise.resolve(new Response("{}", { status: 404 }))],
    ["the connection drops", () => Promise.reject(new TypeError("network"))],
  ])("shows the error and saves nothing when %s", async (_name, answer) => {
    fetchMock.mockImplementationOnce(answer);
    await renderButton();
    expect((await screen.findByRole("alert")).textContent).toBe("Could not download");
    expect(saved).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Download" })).toHaveProperty("disabled", false);
  });
});
