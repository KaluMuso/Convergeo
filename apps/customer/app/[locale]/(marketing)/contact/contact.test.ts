import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { beforeEach, describe, expect, it } from "vitest";

import { checkRateLimit, DEFAULT_LIMIT, resetRateLimits } from "./_components/rate-limit";
import { MESSAGE_MAX, validateContact } from "./_components/validation";

const contactPageSource = readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), "page.tsx"),
  "utf8",
);

describe("contact validation", () => {
  it("rejects an empty submission", () => {
    const result = validateContact({ name: "", message: "" });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.errors.name).toBe("nameRequired");
      expect(result.errors.message).toBe("messageRequired");
    }
  });

  it("rejects a message that is too short", () => {
    const result = validateContact({ name: "Chanda", message: "hi" });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.errors.message).toBe("messageTooShort");
    }
  });

  it("rejects an over-long message", () => {
    const result = validateContact({
      name: "Chanda",
      message: "x".repeat(MESSAGE_MAX + 1),
    });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.errors.message).toBe("messageTooLong");
    }
  });

  it("strips CR/LF from the name to block email-header injection", () => {
    const result = validateContact({
      name: "Chanda\r\nBcc: evil@example.com",
      contact: "0971234567",
      message: "Please help me with my order thanks.",
    });
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.value.name).not.toContain("\n");
      expect(result.value.name).not.toContain("\r");
    }
  });

  it("accepts a valid submission and keeps the message body", () => {
    const result = validateContact({
      name: "Chanda Mwansa",
      contact: "chanda@example.com",
      message: "Hello, I have a question about my recent order.",
    });
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.value.name).toBe("Chanda Mwansa");
      expect(result.value.message).toContain("question about my recent order");
    }
  });
});

describe("contact page support channels", () => {
  it("hides the call/WhatsApp card when no support number is configured", () => {
    expect(contactPageSource).toContain("getSupportWhatsappNumber");
    expect(contactPageSource).toMatch(/\{supportChannels \? \(/);
    expect(contactPageSource).toContain('t("hero.subheadNoPhone")');
  });

  it("points visitors without a phone to the message form and hours", async () => {
    const { default: marketing } =
      await import("../../../../../../packages/i18n/messages/en/marketing.json");
    const subheadNoPhone = (marketing as { contact: { hero: { subheadNoPhone: string } } }).contact
      .hero.subheadNoPhone;
    expect(subheadNoPhone.toLowerCase()).toContain("message");
    expect(subheadNoPhone).not.toMatch(/whatsapp/i);
  });

  it("uses no-phone meta and hero copy in French and Chinese without draft markers", async () => {
    const { default: fr } =
      await import("../../../../../../packages/i18n/messages/fr/marketing.json");
    const { default: zh } =
      await import("../../../../../../packages/i18n/messages/zh/marketing.json");
    const frContact = (
      fr as { contact: { meta: { descriptionNoPhone: string }; hero: { subheadNoPhone: string } } }
    ).contact;
    const zhContact = (
      zh as { contact: { meta: { descriptionNoPhone: string }; hero: { subheadNoPhone: string } } }
    ).contact;
    for (const text of [
      frContact.meta.descriptionNoPhone,
      frContact.hero.subheadNoPhone,
      zhContact.meta.descriptionNoPhone,
      zhContact.hero.subheadNoPhone,
    ]) {
      expect(text).toBeTruthy();
      expect(text).not.toContain("⚠");
      expect(text).not.toMatch(/whatsapp/i);
    }
    expect(contactPageSource).toContain("meta.descriptionNoPhone");
  });
});

describe("contact rate limiting", () => {
  beforeEach(() => resetRateLimits());

  it("allows up to the limit then blocks further attempts in the window", () => {
    const key = "test-ip";
    for (let i = 0; i < DEFAULT_LIMIT; i += 1) {
      expect(checkRateLimit(key).allowed).toBe(true);
    }
    expect(checkRateLimit(key).allowed).toBe(false);
  });

  it("resets after the window elapses", () => {
    const key = "test-ip-2";
    const now = 1_000_000;
    for (let i = 0; i < DEFAULT_LIMIT; i += 1) {
      checkRateLimit(key, DEFAULT_LIMIT, 60_000, now);
    }
    expect(checkRateLimit(key, DEFAULT_LIMIT, 60_000, now).allowed).toBe(false);
    expect(checkRateLimit(key, DEFAULT_LIMIT, 60_000, now + 60_001).allowed).toBe(true);
  });

  it("requires a phone number or email so a promised reply can be sent", () => {
    const base = {
      name: "Chanda",
      message: "Please help me with my order thanks.",
    };
    expect(validateContact({ ...base, contact: "" })).toEqual({
      ok: false,
      errors: { contact: "contactRequired" },
    });
    expect(validateContact({ ...base, contact: "not a contact" })).toEqual({
      ok: false,
      errors: { contact: "contactInvalid" },
    });
    expect(validateContact({ ...base, contact: "+260 97 123 4567" }).ok).toBe(true);
    expect(validateContact({ ...base, contact: "chanda@example.com" }).ok).toBe(true);
  });
});
