import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {
    status = 0;
    code = "";
  },
  createApiClient: () => ({ request }),
}));
const translators = new Map<string, unknown>();
vi.mock("next-intl", () => ({
  useTranslations: (ns: string) => {
    if (!translators.has(ns)) {
      translators.set(
        ns,
        Object.assign((key: string) => `${ns}.${key}`, { has: () => false }),
      );
    }
    return translators.get(ns);
  },
}));

import VendorJobPage from "./page";

const job = {
  id: "job-1",
  category: "plumbing",
  category_label: "Plumbing",
  service_area: "Lusaka",
  description: "Fix a tap",
  preferred_date: null,
  own_quote: null,
  status: "open",
};
const booked = (stage: string) => ({
  job,
  booked: { ...job, order_id: "order-1", total_ngwee: 40000, stage, since: "" },
});
const show = () =>
  render(<VendorJobPage params={Promise.resolve({ locale: "en", id: "job-1" })} />);
const MARK = "services.completion.provider.markCta";

afterEach(() => {
  cleanup();
  request.mockReset();
});

describe("VendorJobPage", () => {
  it.each(["unpaid", "to_confirm", "completed"])("offers no done button when %s", async (stage) => {
    request.mockResolvedValue(booked(stage));
    show();
    expect(await screen.findByText(`vendor.jobs.booked.next.${stage}`)).toBeTruthy();
    expect(screen.queryByText(MARK)).toBeNull();
  });

  it("offers no done button for a job the shop has not won", async () => {
    request.mockResolvedValue({ job, booked: null });
    show();
    expect(await screen.findByText("vendor.jobs.booked.notBooked")).toBeTruthy();
    expect(screen.queryByText(MARK)).toBeNull();
  });

  it("marks a paid job done and then waits for the customer", async () => {
    request.mockResolvedValueOnce(booked("to_do")).mockResolvedValueOnce({ marked: true });
    show();
    await userEvent.setup().click(await screen.findByText(MARK));
    await waitFor(() =>
      expect(screen.getByTestId("job-next-step").dataset.stage).toBe("to_confirm"),
    );
    expect(request).toHaveBeenLastCalledWith("/jobs/job-1/complete", expect.anything());
  });

  it.each([
    ["to_do", "promptPaid"],
    ["unpaid", "promptUnpaid"],
  ])("lets the provider turn down a booked job (%s), with a reason", async (stage, prompt) => {
    const D = "vendor.jobs.booked.decline";
    request.mockResolvedValueOnce(booked(stage));
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByText(`${D}.open`));
    expect(screen.getByText(`${D}.${prompt}`)).toBeTruthy();
    await user.click(screen.getByText(`${D}.confirm`));
    expect(screen.getByText(`${D}.needReason`)).toBeTruthy();
    expect(request).toHaveBeenCalledTimes(1);

    await user.type(screen.getByRole("textbox"), "I am ill");
    request.mockRejectedValueOnce(new Error("network"));
    await user.click(screen.getByText(`${D}.confirm`));
    expect(await screen.findByText(`${D}.failed`)).toBeTruthy();

    request
      .mockResolvedValueOnce({})
      .mockResolvedValueOnce({ job: { ...job, status: "cancelled" }, booked: null });
    await user.click(screen.getByText(`${D}.confirm`));
    expect(await screen.findByText("vendor.jobs.booked.closed")).toBeTruthy();
    expect(request).toHaveBeenCalledWith("/vendor/orders/order-1/reject", {
      method: "POST",
      body: JSON.stringify({ reason: "I am ill" }),
    });
  });

  it.each(["to_confirm", "completed"])("can't turn down a job that is %s", async (stage) => {
    request.mockResolvedValue(booked(stage));
    show();
    await screen.findByText(`vendor.jobs.booked.next.${stage}`);
    expect(screen.queryByText("vendor.jobs.booked.decline.open")).toBeNull();
  });

  it("shows how to reach the customer only when the API sends it", async () => {
    request.mockResolvedValue(booked("to_do"));
    const first = show();
    await screen.findByText(MARK);
    expect(screen.queryByTestId("job-customer")).toBeNull();
    first.unmount();

    const phone = "+260970000111";
    const address = { landmark: "Blue gate", area: "Chalala", lat: -15.4, lng: 28.3 };
    request.mockResolvedValue({ ...booked("to_do"), customer: { phone, address } });
    show();
    const card = await screen.findByTestId("job-customer");
    expect(card.textContent).toContain("Blue gate, Chalala");
    const links = [...card.querySelectorAll("a")].map((link) => link.getAttribute("href"));
    expect(links[0]).toBe(`tel:${phone}`);
    expect(links[1]).toContain("destination=-15.4,28.3");
  });

  it("lets the shop retry when the job cannot be loaded", async () => {
    request.mockRejectedValueOnce(new Error("network")).mockResolvedValueOnce(booked("to_do"));
    show();
    await userEvent.setup().click(await screen.findByTestId("job-error-state-retry"));
    expect(await screen.findByText("Fix a tap")).toBeTruthy();
  });
});
