import { describe, expect, it } from "vitest";

import bemMarketing from "../../../../../../packages/i18n/messages/bem/marketing.json";
import enMarketing from "../../../../../../packages/i18n/messages/en/marketing.json";
import nyaMarketing from "../../../../../../packages/i18n/messages/nya/marketing.json";

describe("/[locale]/browse route states (C020)", () => {
  it("has EN/bem/nya loading copy for the redirect skeleton", () => {
    expect(enMarketing.browse.loading).toMatch(/categories/i);
    expect(bemMarketing.browse.loading).toMatch(/^⚠/);
    expect(nyaMarketing.browse.loading).toMatch(/^⚠/);
  });
});
