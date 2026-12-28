// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import {
  VENDOR_TEXT_LINK_CLASS,
  VENDOR_TEXT_LINK_MUTED_CLASS,
  VENDOR_TEXT_LINK_UNDERLINE_CLASS,
} from "../../../lib/vendor-text-link";

const here = dirname(fileURLToPath(import.meta.url));
const read = (relative: string) => readFileSync(join(here, relative), "utf8");

describe("vendor 360px follow-up layouts (task 21 part 2)", () => {
  it("exposes shared 44px text-link classes", () => {
    expect(VENDOR_TEXT_LINK_CLASS).toContain("min-h-11");
    expect(VENDOR_TEXT_LINK_UNDERLINE_CLASS).toContain("min-h-11");
    expect(VENDOR_TEXT_LINK_MUTED_CLASS).toContain("min-h-11");
  });

  it("uses 44px supplier profile and form back links", () => {
    expect(read("../source/_components/source-hub.tsx")).toContain(
      "VENDOR_TEXT_LINK_UNDERLINE_CLASS",
    );
    expect(read("../services/_components/service-form.tsx")).toContain("VENDOR_TEXT_LINK_CLASS");
    expect(read("../offers/_components/offer-form.tsx")).toContain("VENDOR_TEXT_LINK_CLASS");
    expect(read("../events/_components/event-form.tsx")).toContain("VENDOR_TEXT_LINK_MUTED_CLASS");
  });

  it("shows OpenStreetMap attribution as a visible link under the map", () => {
    const map = read("location-picker/location-picker-map.tsx");
    expect(map).toContain("attributionControl: false");
    const picker = read("location-picker/location-picker.tsx");
    expect(picker).toContain("location-picker-map-attribution");
    expect(picker).toContain("openstreetmap.org/copyright");
  });

  it("keeps mobile order accept/reject in a fixed sticky bar", () => {
    const bar = read("../orders/_components/action-bar.tsx");
    expect(bar).toContain("vendor-order-decision-sticky");
    expect(bar).toContain("VENDOR_STICKY_ACTIONS_OFFSET");
    expect(bar).toContain("max-lg:pb-36");
  });
});
