import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const list = vi.fn();
const createBranch = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("../_lib/businesses-client", () => ({
  createBusinessesClient: () => ({ list, createBranch }),
  branchErrorKey: () => "branches.errors.generic",
  tooCloseValues: () => null,
}));
vi.mock("../../_components/location-picker/location-picker", () => ({
  LocationPicker: () => <div data-testid="location-picker" />,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { AddBranchForm, buildBranchPayload } from "./add-branch-form";

afterEach(() => {
  cleanup();
  list.mockReset();
  createBranch.mockReset();
});

describe("AddBranchForm (P7 / V084)", () => {
  it("shows error state with retry when business lookup fails", async () => {
    const user = userEvent.setup();
    list.mockRejectedValueOnce(new Error("network"));
    list.mockResolvedValueOnce({ businesses: [] });
    render(<AddBranchForm locale="en" businessId="biz-1" />);
    expect(await screen.findByTestId("branch-form-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("branch-form-error-state-retry"));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
  });

  it("says that buyers can see the shop's numbers", async () => {
    list.mockResolvedValueOnce({ businesses: [] });
    render(<AddBranchForm locale="en" businessId="biz-1" />);
    expect(await screen.findByLabelText(/form\.phone.*form\.phoneHelp$/)).toBeTruthy();
    expect(screen.getByLabelText(/form\.whatsapp.*form\.whatsappHelp$/)).toBeTruthy();
  });

  it("buildBranchPayload marks Sunday closed when requested", () => {
    const payload = buildBranchPayload({
      name: " Downtown ",
      kind: "online",
      lat: "",
      lng: "",
      landmark: "",
      address: "",
      mapUrl: "",
      phone: "260970000000",
      email: "",
      whatsapp: "",
      payout: "260970000001",
      rail: "mtn",
      open: "08:00",
      close: "18:00",
      sundayClosed: true,
    });
    expect(payload.display_name).toBe("Downtown");
    expect(payload.branch_kind).toBe("online");
    expect(payload.hours?.sun).toEqual({ closed: true });
  });
});
