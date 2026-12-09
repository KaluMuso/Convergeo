import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const listServices = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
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
});

describe("ServicesManageList", () => {
  it("shows an empty state when the vendor has no services", async () => {
    listServices.mockResolvedValue({ items: [] });
    render(<ServicesManageList locale="en" />);
    expect(await screen.findByTestId("services-empty-state")).toBeTruthy();
    expect(screen.getByText("services.vendor.boards.states.list.emptyTitle")).toBeTruthy();
  });
});
