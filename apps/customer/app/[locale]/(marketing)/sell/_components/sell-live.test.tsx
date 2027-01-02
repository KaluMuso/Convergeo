// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import en from "../../../../../../../packages/i18n/messages/en/vendor.json";

vi.mock("./vendor-app", () => ({
  getVendorPortalUrl: () => null,
  getVendorLoginUrl: () => null,
}));

import { COMMISSION_RATES } from "./commission-rates";
import { CommissionTable } from "./commission-table";
import { Faq, FAQ_KEYS, faqAnswerKey } from "./faq";
import { Hero } from "./hero";
import { KycExplainer } from "./kyc-explainer";
import { NOTHING_LIVE, type SellLive } from "./sell-live";

const pitch = (en as unknown as { pitch: unknown }).pitch;

/** The real English copy, so a claim added to any message is caught. */
function t(key: string): string {
  const value = key
    .split(".")
    .reduce<unknown>((node, part) => (node as Record<string, unknown>)?.[part], pitch);
  if (typeof value !== "string") throw new Error(`missing message ${key}`);
  return value;
}

const ALL_LIVE: SellLive = { services: true, events: true, supplies: true };
const CLOSED = /services?\b|events?\b|tickets?\b|wholesale|supplies|banner/i;

function pageText(live?: SellLive): string {
  const { container } = render(
    <>
      <Hero locale="en" t={t} live={live} />
      <CommissionTable locale="en" rates={COMMISSION_RATES} t={t} live={live} />
      <KycExplainer t={t} live={live} />
      <Faq t={t} live={live} />
    </>,
  );
  return container.textContent ?? "";
}

afterEach(cleanup);

describe("Sell page names only what is switched on (#1735)", () => {
  it("says nothing about services, events or supplies while they are off", () => {
    expect(pageText(NOTHING_LIVE).match(CLOSED)).toBeNull();
  });

  it("uses the live supplies rate for retail stationery even when wholesale is off", () => {
    const { container } = render(
      <CommissionTable
        locale="en"
        rates={[{ categoryKey: "supplies", ratePct: 7 }]}
        t={(key, values) => (values ? String(values.rate) : t(key))}
        live={NOTHING_LIVE}
      />,
    );
    expect(container.querySelector('[data-category-key="stationery"]')?.textContent).toBe(
      "Office & stationery7",
    );
  });

  it("treats a missing reading as off", () => {
    expect(pageText(undefined).match(CLOSED)).toBeNull();
  });

  it("keeps the full pitch once all three are on", () => {
    const text = pageText(ALL_LIVE);
    expect(text).toContain(t("hero.subheadline"));
    expect(text).toContain(t("faq.items.whatCanISell.answer"));
    expect(text).toContain(t("commission.categories.supplies"));
  });

  it.each([
    ["services", "commission.categories.services"],
    ["events", "commission.categories.event_tickets"],
    ["supplies", "commission.categories.supplies"],
  ] as const)("shows the %s commission row only when %s is on", (flag, label) => {
    const rows = (live: SellLive) =>
      render(<CommissionTable locale="en" rates={COMMISSION_RATES} t={t} live={live} />).container
        .textContent;
    expect(rows(NOTHING_LIVE)).not.toContain(t(label));
    cleanup();
    expect(rows({ ...NOTHING_LIVE, [flag]: true })).toContain(t(label));
  });

  it("gives the structured data the same answers as the page", () => {
    const answers = FAQ_KEYS.map((key) => t(faqAnswerKey(key, NOTHING_LIVE))).join(" ");
    expect(answers.match(CLOSED)).toBeNull();
  });
});
