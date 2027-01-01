import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, expect, it } from "vitest";

import en from "../../../../../../packages/i18n/messages/en/vendor.json";
import { HomeTaskList } from "../../_components/home-tasks";
import { VendorNavCapabilitiesProvider } from "../../_components/vendor-nav-capabilities-context";
import { dispatchCutoffState } from "../../_lib/dispatch-cutoff";
import { buildHomeTasks, catalogueStarter } from "../../_lib/home-tasks";

import { FirstWeekChecklist } from "./first-week-checklist";

import type { VendorNavCapabilities } from "../../../../lib/nav-capabilities";
import type { BusinessType } from "../../_lib/business-type";

afterEach(cleanup);
const empty = { products: 0, services: 0, events: 0 };
const enabled = { listings: true, services: true, events: true };
function show(type: BusinessType, live = true) {
  const gates = {
    ...enabled,
    services: live,
    events: live,
    profile: true,
    jobs: true,
    source: true,
    scan: true,
  } as VendorNavCapabilities;
  const tasks = buildHomeTasks({
    kycOverall: "approved",
    needsActionCount: 0,
    hasDeliveryWaiting: false,
    cutoff: dispatchCutoffState(new Date()),
    starter: catalogueStarter(type, empty, gates),
    profile: !live,
  });
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor: en }} timeZone="Africa/Lusaka">
      <VendorNavCapabilitiesProvider capabilities={gates}>
        <FirstWeekChecklist locale="en" type={type} today={tasks} />
        <HomeTaskList locale="en" tasks={tasks} />
      </VendorNavCapabilitiesProvider>
    </NextIntlClientProvider>,
  );
}
it.each([
  ["shop", "firstProduct", "/listings/new"],
  ["wholesaler", "firstProduct", "/listings/new"],
  ["institution", "firstProduct", "/listings/new"],
  ["service_provider", "firstService", "/services/new"],
  ["event_organiser", "firstEvent", "/events/new"],
] as const)("gives an empty %s one creation link across both sections", (type, key, path) => {
  show(type);
  expect(screen.queryByText(en.home.tasks.progressComplete)).toBeNull();
  expect(screen.getByTestId("vendor-home-task").getAttribute("data-task")).toBe(key);
  expect(
    screen.getAllByRole("link").filter((link) => link.getAttribute("href") === "/en" + path),
  ).toHaveLength(1);
});
it.each(["service_provider", "event_organiser"] as const)(
  "falls back to profile once when %s is disabled",
  (type) => {
    show(type, false);
    expect(screen.getByTestId("vendor-home-task").getAttribute("data-task")).toBe(
      "completeProfile",
    );
    expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual(
      type === "event_organiser" ? ["/en/scan", "/en/profile"] : ["/en/profile"],
    );
  },
);
it("keeps jobs guidance for an empty transporter without suggesting a catalogue", () => {
  show("transporter");
  expect(screen.getByRole("link").getAttribute("href")).toBe("/en/jobs");
});
it.each([null, 1])("does not treat a count of %s as empty", (count) => {
  const counts = { products: count, services: count, events: count };
  for (const type of ["shop", "service_provider", "event_organiser"] as const)
    expect(catalogueStarter(type, counts, enabled)).toBeUndefined();
});
