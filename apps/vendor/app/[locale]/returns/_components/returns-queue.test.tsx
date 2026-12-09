import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("@vergeo/config", () => ({ createApiClient: () => ({ request }) }));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { VendorReturnsQueue } from "./returns-queue";

afterEach(() => {
  cleanup();
  request.mockReset();
});

describe("VendorReturnsQueue", () => {
  it("shows an empty state when the vendor queue is empty", async () => {
    request.mockResolvedValue([]);
    render(<VendorReturnsQueue locale="en" />);
    expect(await screen.findByTestId("returns-empty-state")).toBeTruthy();
    expect(screen.getByText("vendor.boards.states.returns.emptyTitle")).toBeTruthy();
  });
});
