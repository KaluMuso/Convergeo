import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import adminMessages from "../../../../../../packages/i18n/messages/en/admin.json";
import commonMessages from "../../../../../../packages/i18n/messages/en/common.json";

vi.mock("@vergeo/i18n", () => ({
  loadNamespace: vi.fn(async (_locale: string, namespace: string) =>
    namespace === "admin" ? adminMessages : namespace === "common" ? commonMessages : {},
  ),
  LOCALES: ["en", "bem", "nya", "fr", "zh"],
}));

vi.mock("next-intl", () => ({
  createTranslator: ({
    messages,
    namespace,
  }: {
    messages: Record<string, unknown>;
    namespace: string;
  }) => {
    const t = (key: string) => {
      const ns = messages[namespace] as Record<string, unknown>;
      return key.split(".").reduce<unknown>((acc, part) => {
        return acc && typeof acc === "object" ? (acc as Record<string, unknown>)[part] : undefined;
      }, ns) as string;
    };
    t.raw = t;
    return t;
  },
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({}),
  setRequestLocale: vi.fn(),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    className,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
  }) => (
    <a href={href} className={className}>
      {children}
    </a>
  ),
}));

afterEach(() => {
  vi.restoreAllMocks();
});

import AdminPermissionDeniedPage from "./page";

describe("admin permission-denied page", () => {
  it("renders landmark, 360px column, and sign-in link", async () => {
    const html = renderToStaticMarkup(
      await AdminPermissionDeniedPage({ params: Promise.resolve({ locale: "en" }) }),
    );
    expect(html).toContain('data-testid="admin-permission-denied-page"');
    expect(html).toContain("max-w-[360px]");
    expect(html).toContain("overflow-x-hidden");
    expect(html).toContain('href="/en/login"');
    expect(html).toContain("min-h-11");
    expect(html).toContain(adminMessages.accessDenied.title);
    expect(html).toContain(adminMessages.accessDenied.signInLink);
  });
});
