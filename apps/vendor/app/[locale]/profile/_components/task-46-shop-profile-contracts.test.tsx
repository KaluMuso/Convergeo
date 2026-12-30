// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const read = (name: string) => readFileSync(join(here, name), "utf8");
const readPicker = (name: string) =>
  readFileSync(join(here, "../../_components/location-picker", name), "utf8");

describe("task 46 — shop profile contracts", () => {
  it("shows a custom error when the shop display name is empty", () => {
    const editor = read("profile-editor.tsx");
    expect(editor).toContain("displayNameError");
    expect(editor).toContain("profile.errors.displayNameRequired");
    expect(editor).not.toMatch(/displayName[\s\S]*required\s*\/>/);
  });

  it("labels opening-hours time fields with the weekday", () => {
    const hours = read("hours-editor.tsx");
    expect(hours).toContain("profile.hours.openForDay");
    expect(hours).toContain("profile.hours.closeForDay");
  });

  it("names the map region and enlarges Leaflet zoom controls", () => {
    const map = readPicker("location-picker-map.tsx");
    const picker = readPicker("location-picker.tsx");
    expect(map).toContain('role="region"');
    expect(map).toContain("mapLabel");
    expect(picker).toContain("profile.location.typeHint");
    expect(
      readFileSync(join(here, "../../../../../../packages/ui/src/styles/base.css"), "utf8"),
    ).toContain(".v-location-picker-map .leaflet-control-zoom a");
  });
});
