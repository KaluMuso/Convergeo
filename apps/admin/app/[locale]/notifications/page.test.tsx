// @vitest-environment jsdom
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const notificationList = vi.fn(() => <div data-testid="notification-list-stub" />);

vi.mock("next/navigation", () => ({
  useParams: () => ({ locale: "en" }),
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

vi.mock("@vergeo/ui/src/notification-center", () => ({
  buildNotificationCopy: () => ({ labels: {}, renderMessage: () => null }),
}));

vi.mock("@vergeo/ui/src/notification-list", () => ({
  NotificationList: () => notificationList(),
}));

vi.mock("../../../lib/notifications-client", () => ({
  adminNotificationsApi: () => ({}),
}));

vi.mock("../_components/admin-page-client", () => ({
  AdminPageClient: ({
    children,
    className,
    "data-testid": testId,
  }: {
    children: React.ReactNode;
    className?: string;
    "data-testid"?: string;
  }) => (
    <div data-testid={testId} className={className}>
      {children}
    </div>
  ),
}));

import AdminNotificationsPage from "./page";

describe("admin notifications page", () => {
  it("exposes a screen-reader heading and overflow guard for 360px", () => {
    const html = renderToStaticMarkup(<AdminNotificationsPage />);
    expect(html).toContain('data-testid="admin-notifications-page"');
    expect(html).toContain("overflow-x-hidden");
    expect(html).toContain('id="admin-notifications-heading"');
    expect(html).toContain("center.title");
    expect(notificationList.mock.calls.length).toBeGreaterThan(0);
  });
});
