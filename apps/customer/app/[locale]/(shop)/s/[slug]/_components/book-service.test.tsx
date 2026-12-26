// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import servicesMessages from "../../../../../../../../packages/i18n/messages/en/services.json";

import { BookService } from "./book-service";

const mocks = vi.hoisted(() => ({ request: vi.fn(), push: vi.fn() }));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: mocks.push }) }));
vi.mock("../../../../../../lib/customer-session", () => ({
  useSession: () => ({ session: { access_token: "token", user: { id: "buyer" } } }),
}));
vi.mock("@vergeo/config", async (original) => ({
  ...(await original<typeof import("@vergeo/config")>()),
  createApiClient: () => ({ request: mocks.request }),
}));

function open() {
  return render(
    <NextIntlClientProvider locale="en" messages={{ services: servicesMessages }}>
      <BookService locale="en" serviceId="svc-1" priceNgwee={25_000} />
    </NextIntlClientProvider>,
  );
}

const attempt = (call: number) =>
  JSON.parse(String(mocks.request.mock.calls[call]?.[1].body)).idempotency_key as string;

async function book() {
  await userEvent.setup().click(screen.getByRole("button"));
}

beforeEach(() => sessionStorage.clear());
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("returns to the same unpaid booking after leaving the checkout", async () => {
  mocks.request.mockResolvedValue({ checkout_group_id: "group-1", awaiting_payment: true });
  open();
  await book();
  cleanup();
  open();
  await book();
  await waitFor(() => expect(mocks.push).toHaveBeenCalledTimes(2));
  expect(attempt(1)).toBe(attempt(0));
});

it("starts a new booking when the last one is already paid or cancelled", async () => {
  mocks.request
    .mockResolvedValueOnce({ checkout_group_id: "old", awaiting_payment: false })
    .mockResolvedValueOnce({ checkout_group_id: "new", awaiting_payment: true });
  open();
  await book();
  await waitFor(() =>
    expect(mocks.push).toHaveBeenCalledWith("/en/checkout?group=new&kind=service_deposit"),
  );
  expect(attempt(1)).not.toBe(attempt(0));
});
