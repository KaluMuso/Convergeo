// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, expect, it, vi } from "vitest";

import servicesMessages from "../../../../../../../../packages/i18n/messages/en/services.json";

import { BookedJob, type JobBooking } from "./booked-job";

const requests = vi.hoisted(() => vi.fn());
vi.mock("@vergeo/config", () => {
  class ApiError extends Error {
    constructor(
      message: string,
      readonly status: number,
    ) {
      super(message);
    }
  }
  return { ApiError, createApiClient: () => ({ request: requests }) };
});

const PHONE = "+260970000222";
const booking = (over: Partial<JobBooking> = {}): JobBooking => ({
  stage: "to_do",
  since: "2026-12-25T10:00:00Z",
  provider_name: "Mary",
  provider_phone: PHONE,
  address: null,
  ...over,
});
const answer = (first: JobBooking | Error, addresses: unknown[] = []) =>
  requests.mockImplementation((path: string, init?: { method?: string }) => {
    if (path === "/account/addresses") return Promise.resolve(addresses);
    if (init?.method === "PUT")
      return Promise.resolve(booking({ address: { landmark: "Blue gate", area: "Chalala" } }));
    return first instanceof Error ? Promise.reject(first) : Promise.resolve(first);
  });
const show = () =>
  render(
    <NextIntlClientProvider locale="en" messages={{ services: servicesMessages }}>
      <BookedJob locale="en" jobId="j1" accessToken="t" />
    </NextIntlClientProvider>,
  );

afterEach(() => {
  cleanup();
  requests.mockReset();
});

it("shows no way to call and no address form before payment", async () => {
  answer(booking({ stage: "unpaid", provider_phone: null }));
  show();
  expect(await screen.findByText("Waiting for your payment")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /Call/ })).not.toBeInTheDocument();
  expect(screen.queryByText(servicesMessages.booked.address.title)).not.toBeInTheDocument();
});

it("shows the phone after payment and shares the chosen address", async () => {
  answer(booking(), [
    { id: "a1", label: "Home", landmark: "Blue gate" },
    { id: "a2", label: null, landmark: "Shop 4" },
  ]);
  show();
  expect(await screen.findByRole("link", { name: `Call Mary: ${PHONE}` })).toHaveAttribute(
    "href",
    `tel:${PHONE}`,
  );
  const save = await screen.findByRole("button", { name: servicesMessages.booked.address.save });
  expect(save).toBeDisabled();
  await userEvent.selectOptions(screen.getByRole("combobox"), "a1");
  await userEvent.click(save);
  expect(await screen.findByText("Blue gate, Chalala")).toBeInTheDocument();
  expect(requests).toHaveBeenCalledWith("/jobs/j1/address", {
    method: "PUT",
    body: JSON.stringify({ address_id: "a1" }),
  });
});

it("points to the address book when nothing is saved", async () => {
  answer(booking());
  show();
  expect(await screen.findByText(servicesMessages.booked.address.none)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: servicesMessages.booked.address.add })).toHaveAttribute(
    "href",
    "/en/account/addresses",
  );
});

it("offers a retry when loading fails", async () => {
  answer(new Error("offline"));
  show();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    servicesMessages.booked.errors.loadFailed,
  );
  answer(booking({ stage: "completed", provider_phone: null }));
  await userEvent.click(screen.getByRole("button", { name: servicesMessages.booked.retry }));
  expect(await screen.findByText("Finished")).toBeInTheDocument();
});
