import { describe, expect, it } from "vitest";

import clips from "../../../../../packages/i18n/messages/en/clips.json";

/** clips_comments flag ON: engagement copy must stay human-readable (no raw keys). */
describe("clips engagement i18n (clips_comments flag ON)", () => {
  it("ships comment UI strings", () => {
    const engagement = clips.engagement as Record<string, string>;
    expect(engagement.comments).toBe("Comments");
    expect(engagement.commentPlaceholder!.length).toBeGreaterThan(5);
    expect(engagement.commentsOff).toMatch(/off/i);
    expect(engagement.commentSubmit).toBeTruthy();
  });
});
