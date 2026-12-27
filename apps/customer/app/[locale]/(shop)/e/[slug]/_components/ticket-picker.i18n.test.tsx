// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import bemEvents from "../../../../../../../../packages/i18n/messages/bem/events.json";
import enEvents from "../../../../../../../../packages/i18n/messages/en/events.json";
import frEvents from "../../../../../../../../packages/i18n/messages/fr/events.json";
import nyaEvents from "../../../../../../../../packages/i18n/messages/nya/events.json";
import zhEvents from "../../../../../../../../packages/i18n/messages/zh/events.json";

import { TicketPicker } from "./ticket-picker";

vi.mock("@vergeo/auth", () => ({
  createBrowserClient: () => ({
    auth: {
      getSession: async () => ({ data: { session: null } }),
    },
  }),
}));

const LOCALES = {
  en: enEvents,
  fr: frEvents,
  zh: zhEvents,
  bem: bemEvents,
  nya: nyaEvents,
} as const;

const REQUIRED = [
  ["detail", "tickets"],
  ["ticketPurchase", "payCta"],
  ["ticketPurchase", "addToCart"],
  ["ticketPurchase", "quantity"],
] as const;

function messageAt(tree: Record<string, unknown>, path: readonly string[]): unknown {
  return path.reduce<unknown>((node, key) => {
    if (node && typeof node === "object" && key in node) {
      return (node as Record<string, unknown>)[key];
    }
    return undefined;
  }, tree);
}

describe("event ticket box copy (#1824)", () => {
  it("event routes give the client the events namespace", () => {
    const source = readFileSync(join(__dirname, "../../layout.tsx"), "utf8");
    expect(source).toContain('loadNamespace(locale as Locale, "events")');
    expect(source).toContain("<ExtraMessages");
  });

  it("every locale has real copy for the ticket box keys", () => {
    for (const [locale, messages] of Object.entries(LOCALES)) {
      for (const path of REQUIRED) {
        const value = messageAt(messages as Record<string, unknown>, path);
        expect(value, `${locale} ${path.join(".")}`).toEqual(expect.any(String));
        expect(String(value).length, `${locale} ${path.join(".")}`).toBeGreaterThan(0);
        expect(String(value), `${locale} ${path.join(".")}`).not.toContain("ticketPurchase.");
        expect(String(value), `${locale} ${path.join(".")}`).not.toBe(`events.${path.join(".")}`);
      }
    }
  });

  it("renders translated ticket box copy instead of raw keys", async () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ events: enEvents }}>
        <TicketPicker
          eventSlug="stg-bundle"
          instances={[
            {
              id: "inst-1",
              starts_at: "2099-06-01T10:00:00Z",
              ends_at: "2099-06-01T12:00:00Z",
              capacity: 20,
              spots_sold: 0,
              spots_remaining: 20,
              is_sold_out: false,
            },
          ]}
          ticketTypes={[
            {
              id: "tier-1",
              kind: "fixed",
              name: "General",
              price_ngwee: 5000,
              qty_cap: null,
              tickets_sold: 0,
              is_sold_out: false,
              is_free: false,
              attendee_named: false,
              early_bird_price_ngwee: null,
              early_bird_until: null,
              tiers: [],
            },
          ]}
          isSoldOut={false}
          paidTicketsLive
        />
      </NextIntlClientProvider>,
    );
    // The picker checks the session on mount; let that promise settle inside the test so it
    // cannot update state after the jsdom window is torn down.
    await act(async () => {});

    expect(screen.getByRole("heading", { name: enEvents.detail.tickets })).toBeInTheDocument();
    expect(screen.getByText(enEvents.ticketPurchase.quantity)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: enEvents.ticketPurchase.payCta }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: enEvents.ticketPurchase.addToCart }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/events\.ticketPurchase\./)).not.toBeInTheDocument();
    expect(screen.queryByText("events.detail.tickets")).not.toBeInTheDocument();
  });
});
