// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import notifications from "../../../../../../packages/i18n/messages/en/notifications.json";

vi.mock("../../_components/notification-bell-island", () => ({
  notificationClientMessages: vi.fn().mockResolvedValue({ notifications }),
}));

vi.mock("./notifications-client", () => ({
  CustomerNotificationsPage: () => <div data-testid="notifications-client" />,
}));

vi.mock("next-intl/server", () => ({
  setRequestLocale: vi.fn(),
  getRequestConfig: (config: unknown) => config,
}));

vi.mock("next-intl", () => ({
  createTranslator: ({
    messages,
  }: {
    messages: { notifications?: typeof notifications };
    namespace: string;
  }) => {
    const bag = messages.notifications ?? notifications;
    return (key: string) => {
      const parts = key.split(".");
      let node: unknown = bag;
      for (const part of parts) {
        node =
          node && typeof node === "object" ? (node as Record<string, unknown>)[part] : undefined;
      }
      return typeof node === "string" ? node : key;
    };
  },
  NextIntlClientProvider: ({ children }: { children: React.ReactNode }) => children,
}));

import NotificationsLoading from "./loading";
import AccountNotificationsPage, { generateMetadata } from "./page";

afterEach(cleanup);

describe("notifications page", () => {
  it("renders the translated heading and client list", async () => {
    const tree = await AccountNotificationsPage({ params: Promise.resolve({ locale: "en" }) });
    render(tree);
    expect(screen.getByRole("heading", { name: notifications.center.title })).toBeInTheDocument();
    expect(screen.getByTestId("notifications-client")).toBeInTheDocument();
  });
});

describe("notifications page tab title", () => {
  it("uses the page heading as the tab title and stays out of search", async () => {
    const meta = await generateMetadata({ params: Promise.resolve({ locale: "en" }) });
    expect(meta.title).toBe(notifications.center.title);
    expect(meta.robots).toEqual({ index: false, follow: false });
  });

  it("keeps an unknown language out of search without a title", async () => {
    const meta = await generateMetadata({ params: Promise.resolve({ locale: "xx" }) });
    expect(meta.title).toBeUndefined();
    expect(meta.robots).toEqual({ index: false, follow: false });
  });
});

describe("notifications route states", () => {
  it("loading shell is an aria-hidden, string-free placeholder", () => {
    const { container } = render(<NotificationsLoading />);
    expect(screen.getByTestId("notifications-loading")).toHaveAttribute("aria-hidden", "true");
    expect(container.textContent).toBe("");
  });
});
