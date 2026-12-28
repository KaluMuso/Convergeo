// @vitest-environment node
import { describe, expect, it } from "vitest";

import en from "../../../../../../../packages/i18n/messages/en/legal.json";
import fr from "../../../../../../../packages/i18n/messages/fr/legal.json";
import zh from "../../../../../../../packages/i18n/messages/zh/legal.json";

import { numberedSteps } from "./numbered-steps";

describe("numberedSteps", () => {
  it.each([
    ["en", en],
    ["fr", fr],
    ["zh", zh],
  ])("splits both return step lists into five (%s)", (_locale, messages) => {
    for (const key of ["lane1Steps", "lane2Steps"] as const) {
      expect(numberedSteps(messages.returns.sections[key].body)).toHaveLength(5);
    }
  });

  it("leaves ordinary text alone, including text with amounts and dates", () => {
    expect(numberedSteps("Returns close after 2. No exceptions.")).toBeNull();
    expect(numberedSteps("1. Only one step, worth K2.50 within 48 hours.")).toBeNull();
  });
});
