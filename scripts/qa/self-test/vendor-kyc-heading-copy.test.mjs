import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");

/** QA-1 #1188 — vendor KYC step heading must stay plain (no T1 jargon). */
describe("vendor.onboarding.kyc.heading copy contract", () => {
  it("EN heading is Check your ID without internal tier jargon", () => {
    const vendorMessagesPath = path.join(REPO_ROOT, "packages/i18n/messages/en/vendor.json");
    const messages = JSON.parse(readFileSync(vendorMessagesPath, "utf8"));
    const heading = messages.onboarding?.kyc?.heading;
    assert.equal(heading, "Check your ID");
    assert.doesNotMatch(heading, /T1/i);
    assert.doesNotMatch(heading, /verification/i);
  });
});