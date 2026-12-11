// @vitest-environment jsdom
import { NextIntlClientProvider } from "next-intl";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import admin from "../../../../../../packages/i18n/messages/en/admin.json";

import { ClipsAudienceNav } from "./ClipsAudienceNav";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    ...rest
  }: {
    children: React.ReactNode;
    href: string;
  } & Record<string, unknown>) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

function renderNav(customerEnabled: boolean, audience: "vendor" | "customer" = "vendor"): string {
  return renderToStaticMarkup(
    <NextIntlClientProvider locale="en" messages={{ admin }} timeZone="UTC">
      <ClipsAudienceNav locale="en" audience={audience} customerEnabled={customerEnabled} />
    </NextIntlClientProvider>,
  );
}

describe("ClipsAudienceNav", () => {
  it("hides the customer tab when the flag is off", () => {
    const html = renderNav(false);
    expect(html).not.toContain('data-testid="clips-audience-customer"');
    expect(html).toContain('data-testid="clips-audience-vendor"');
  });

  it("shows both tabs when customer clips are enabled", () => {
    const html = renderNav(true, "customer");
    expect(html).toContain('data-testid="clips-audience-customer"');
    expect(html).toContain('data-testid="clips-audience-vendor"');
  });
});
