// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import accountMessages from "../../../../../../../packages/i18n/messages/en/account.json";

const replace = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
}));

import { ReturnsRedirectPanel } from "./returns-redirect-panel";

const labels = {
  title: accountMessages.hub.returnsTitle,
  body: accountMessages.hub.returnsBody,
  cta: accountMessages.hub.returnsCta,
  redirecting: accountMessages.hub.returnsRedirecting,
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.useRealTimers();
});

describe("ReturnsRedirectPanel", () => {
  it("renders hub copy and orders CTA", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ account: accountMessages }}>
        <ReturnsRedirectPanel locale="en" labels={labels} />
      </NextIntlClientProvider>,
    );
    expect(screen.getByRole("heading", { name: labels.title })).toBeInTheDocument();
    expect(screen.getByText(labels.body)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: labels.cta })).toHaveAttribute(
      "href",
      "/en/account/orders?from=returns",
    );
  });

  it("schedules redirect to orders", () => {
    vi.useFakeTimers();
    render(
      <NextIntlClientProvider locale="en" messages={{ account: accountMessages }}>
        <ReturnsRedirectPanel locale="en" labels={labels} />
      </NextIntlClientProvider>,
    );
    vi.advanceTimersByTime(1500);
    expect(replace).toHaveBeenCalledWith("/en/account/orders?from=returns");
  });
});
