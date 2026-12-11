import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const listServices = vi.fn();
let mockSession: { access_token: string } | null = { access_token: "token" };

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: mockSession, loading: false }),
}));
vi.mock("../_lib/services-client", () => ({
  createServicesClient: () => ({ listServices }),
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { ServicesManageList } from "./services-manage-list";

afterEach(() => {
  cleanup();
  listServices.mockReset();
  mockSession = { access_token: "token" };
});

describe("ServicesManageList", () => {
  it("shows an error state with retry when loading fails", async () => {
    const user = userEvent.setup();
    listServices.mockRejectedValueOnce(new Error("network"));
    listServices.mockResolvedValueOnce({ items: [] });
    render(<ServicesManageList locale="en" />);
    expect(await screen.findByTestId("services-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("services-error-state-retry"));
    await waitFor(() => expect(listServices).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("services-empty-state")).toBeTruthy();
  });

  it("prompts signed-out vendors to sign in", async () => {
    mockSession = null;
    render(<ServicesManageList locale="nya" />);
    const signIn = await screen.findByTestId("services-sign-in");
    expect(signIn.getAttribute("href")).toBe("/nya/login");
  });

  it("shows an empty state when the vendor has no services", async () => {
    listServices.mockResolvedValue({ items: [] });
    render(<ServicesManageList locale="en" />);
    expect(await screen.findByTestId("services-empty-state")).toBeTruthy();
    expect(screen.getByText("services.vendor.boards.states.list.emptyTitle")).toBeTruthy();
  });
});
