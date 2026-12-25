import { createTranslator } from "next-intl";
import { describe, expect, it } from "vitest";

import events from "../../../../../../../../packages/i18n/messages/en/events.json";

import { addForDateLabel, countdownLabels } from "./template-labels";

const t = createTranslator({
  locale: "en",
  messages: { events },
  namespace: "events",
  onError: (error) => {
    throw error;
  },
}) as unknown as Parameters<typeof countdownLabels>[0];

describe("event client-filled labels", () => {
  it("keeps the placeholders the countdown and calendar links replace", () => {
    expect(countdownLabels(t).today).toBe("Today at {time}");
    expect(countdownLabels(t).days).toBe("Starts in {count} days");
    expect(addForDateLabel(t)).toBe("Add {date} to calendar");
  });
});
