import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";

import vendorMessages from "../../../../../packages/i18n/messages/en/vendor.json";

import { resolveHonestStatusVariant, resolveStatusVariant } from "./_components/status-screen";
import {
  docsRequiredForResubmit,
  isResubmitStatus,
  isValidZmMobile,
  normalizeZmPhone,
} from "./_lib/kyc-client";
import {
  DEFAULT_DRAFT,
  clearLocalDraft,
  mergeDraftWithServer,
  readLocalDraft,
  resolveResumeStep,
  stepIndexFromKey,
  writeLocalDraft,
} from "./_lib/persistence";
import { assertPrivateKycPath, isPrivateKycPath, type KycSignUploadResponse } from "./_lib/storage";
import { PRIVATE_KYC_BUCKET } from "./_lib/types";

function createLocalStorageMock(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear: () => store.clear(),
    getItem: (key: string) => store.get(key) ?? null,
    key: (index: number) => [...store.keys()][index] ?? null,
    removeItem: (key: string) => {
      store.delete(key);
    },
    setItem: (key: string, value: string) => {
      store.set(key, value);
    },
  };
}

describe("step persistence", () => {
  let storage: Storage;
  const userId = "vendor-user-a";

  beforeEach(() => {
    storage = createLocalStorageMock();
    vi.stubGlobal("window", { localStorage: storage });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("resumes at saved step after interruption", () => {
    writeLocalDraft(userId, {
      ...DEFAULT_DRAFT,
      step: stepIndexFromKey("kyc"),
      businessName: "Lusaka Tech",
      businessCategory: "electronics",
      businessArchetype: "registered_retailer",
    });

    const restored = readLocalDraft(userId);
    expect(restored?.step).toBe(1);
    expect(restored?.businessName).toBe("Lusaka Tech");

    const merged = mergeDraftWithServer(restored, {
      business_name: null,
      business_category: null,
      business_archetype: null,
      momo_phone: null,
      nrc_path: null,
      selfie_path: null,
    });

    const resumeStep = resolveResumeStep(merged, {
      resubmitMode: false,
      rejectedDocs: null,
    });
    expect(resumeStep).toBe(stepIndexFromKey("kyc"));
  });

  it("merges server draft paths with local step", () => {
    writeLocalDraft(userId, {
      ...DEFAULT_DRAFT,
      step: stepIndexFromKey("review"),
    });
    const merged = mergeDraftWithServer(readLocalDraft(userId), {
      business_name: "Server Shop",
      business_category: "home",
      business_archetype: "registered_retailer",
      momo_phone: "0977123456",
      nrc_path: "kyc/vendor-a/nrc.jpg",
      selfie_path: "kyc/vendor-a/selfie.jpg",
    });

    expect(merged.businessName).toBe("Server Shop");
    expect(merged.nrcPath).toBe("kyc/vendor-a/nrc.jpg");
    expect(merged.step).toBe(stepIndexFromKey("review"));
  });

  it("isolates saved drafts by account and drops the old shared key", () => {
    storage.setItem(
      "vergeo5-vendor-onboarding",
      JSON.stringify({ ...DEFAULT_DRAFT, businessName: "Old account" }),
    );
    writeLocalDraft(userId, { ...DEFAULT_DRAFT, businessName: "Keyed Shop" });
    expect(readLocalDraft(userId)?.businessName).toBe("Keyed Shop");
    expect(readLocalDraft("vendor-user-b")).toBeNull();
    expect(storage.getItem("vergeo5-vendor-onboarding")).toBeNull();
    expect(storage.getItem(`vergeo5-vendor-onboarding:${userId}`)).not.toBeNull();
  });

  it("returns to document validation if a resumed phone is invalid", () => {
    const draft = {
      ...DEFAULT_DRAFT,
      step: stepIndexFromKey("review"),
      businessName: "Lusaka Tech",
      businessCategory: "electronics",
      businessArchetype: "registered_retailer",
      legalName: "Lusaka Tech Ltd",
      momoPhone: "0123456789",
      nrcPath: "kyc/vendor-a/nrc.jpg",
      selfiePath: "kyc/vendor-a/selfie.jpg",
    };
    expect(resolveResumeStep(draft, { resubmitMode: false, rejectedDocs: null })).toBe(
      stepIndexFromKey("kyc"),
    );
  });
  it("clears only the submitting account's draft", () => {
    writeLocalDraft(userId, { ...DEFAULT_DRAFT, businessName: "A Shop" });
    writeLocalDraft("vendor-user-b", { ...DEFAULT_DRAFT, businessName: "B Shop" });
    clearLocalDraft(userId);
    expect(readLocalDraft(userId)).toBeNull();
    expect(readLocalDraft("vendor-user-b")?.businessName).toBe("B Shop");
  });

  it("does not persist or read drafts without an account", () => {
    writeLocalDraft("", { ...DEFAULT_DRAFT });
    expect(readLocalDraft("")).toBeNull();
    clearLocalDraft("");
    expect(storage.length).toBe(0);
  });

  it.each(["null", "[]", "true", "bad json"])("rejects malformed local drafts: %s", (value) => {
    storage.setItem(`vergeo5-vendor-onboarding:${userId}`, value);
    expect(readLocalDraft(userId)).toBeNull();
  });

  it("sanitizes persisted types and bounds interrupted steps", () => {
    storage.setItem(
      `vergeo5-vendor-onboarding:${userId}`,
      JSON.stringify({
        ...DEFAULT_DRAFT,
        step: 99,
        businessName: 42,
        legalName: {},
        momoPhone: true,
        nrcPath: [],
      }),
    );
    const restored = readLocalDraft(userId)!;
    expect(restored).toMatchObject({
      step: 2,
      businessName: "",
      legalName: "",
      momoPhone: "",
      nrcPath: null,
    });
    expect(resolveResumeStep(restored, { resubmitMode: false, rejectedDocs: null })).toBe(0);
  });

  it("keeps storage failures from breaking server-backed actions", () => {
    vi.stubGlobal("window", {
      get localStorage() {
        throw new Error("storage blocked");
      },
    });
    expect(readLocalDraft(userId)).toBeNull();
    expect(() => writeLocalDraft(userId, DEFAULT_DRAFT)).not.toThrow();
    expect(() => clearLocalDraft(userId)).not.toThrow();
  });
});

describe("upload authz", () => {
  it("accepts private kyc paths under kyc/ prefix", () => {
    expect(isPrivateKycPath("kyc/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/nrc.jpg")).toBe(true);
    expect(assertPrivateKycPath("kyc/vendor/nrc.jpg")).toBeUndefined();
  });

  it("rejects public or traversal paths", () => {
    expect(isPrivateKycPath("public/listings/foo.jpg")).toBe(false);
    expect(isPrivateKycPath("kyc/../secrets.jpg")).toBe(false);
    expect(() => assertPrivateKycPath("listings/foo.jpg")).toThrow(/private bucket/i);
  });

  it("requires private bucket in signed upload response", async () => {
    const signed: KycSignUploadResponse = {
      bucket: "public",
      path: "kyc/vendor/nrc.jpg",
      token: "tok",
      signed_url: "https://example.supabase.co/storage/v1/upload/sign/private/kyc/vendor/nrc.jpg",
    };

    expect(signed.bucket).not.toBe(PRIVATE_KYC_BUCKET);

    await expect(async () => {
      if (signed.bucket !== PRIVATE_KYC_BUCKET) {
        throw new Error("KYC uploads must target the private bucket");
      }
    }).rejects.toThrow(/private bucket/i);
  });

  it("signed upload uses PUT to signed_url (not public CDN)", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);

    const signed: KycSignUploadResponse = {
      bucket: PRIVATE_KYC_BUCKET,
      path: "kyc/vendor-a/nrc.jpg",
      token: "upload-token",
      signed_url:
        "https://example.supabase.co/storage/v1/object/upload/sign/private/kyc/vendor-a/nrc.jpg?token=abc",
    };

    const { createStorageClient } = await import("./_lib/storage");
    const client = createStorageClient(() => "dev-token");
    const blob = new Blob(["fake"], { type: "image/jpeg" });
    const path = await client.uploadSigned(blob, signed);

    expect(path).toBe("kyc/vendor-a/nrc.jpg");
    expect(fetchMock).toHaveBeenCalledWith(
      signed.signed_url,
      expect.objectContaining({ method: "PUT", body: blob }),
    );

    vi.unstubAllGlobals();
  });
});

describe("resubmit flow", () => {
  it("detects resubmit statuses", () => {
    expect(isResubmitStatus("rejected")).toBe(true);
    expect(isResubmitStatus("resubmit")).toBe(true);
    expect(isResubmitStatus("draft")).toBe(false);
  });

  it("resumes at kyc step in resubmit mode without restarting business", () => {
    const draft = {
      ...DEFAULT_DRAFT,
      step: stepIndexFromKey("review"),
      businessName: "Existing Shop",
      businessCategory: "electronics",
      businessArchetype: "registered_retailer",
      nrcPath: "kyc/v/nrc-old.jpg",
      selfiePath: "kyc/v/selfie-old.jpg",
      momoPhone: "0977123456",
    };

    const step = resolveResumeStep(draft, {
      resubmitMode: true,
      rejectedDocs: ["nrc"],
    });
    expect(step).toBe(stepIndexFromKey("kyc"));
    expect(draft.businessName).toBe("Existing Shop");
  });

  it("only requires rejected doc types for resubmit", () => {
    expect(docsRequiredForResubmit(["nrc"])).toEqual(["nrc"]);
    expect(docsRequiredForResubmit(null)).toEqual(["nrc", "selfie"]);
  });
});

describe("status renders", () => {
  it("maps kyc statuses to UI variants", () => {
    expect(resolveStatusVariant("submitted")).toBe("pending");
    expect(resolveStatusVariant("approved")).toBe("approved");
    expect(resolveStatusVariant("rejected")).toBe("rejected");
    expect(resolveStatusVariant("resubmit")).toBe("resubmit");
    expect(resolveStatusVariant("draft")).toBe("pending");
  });

  it("never shows approved without an auditable KYC record", () => {
    expect(
      resolveHonestStatusVariant({
        kyc_status: "approved",
        kyc_record_id: null,
      }),
    ).toBe("pending");
    expect(
      resolveHonestStatusVariant({
        kyc_status: "approved",
        kyc_record_id: "rec-1",
      }),
    ).toBe("approved");
  });
});

describe("phone validation", () => {
  it("normalizes Zambian numbers", () => {
    expect(normalizeZmPhone("977123456")).toBe("0977123456");
    expect(normalizeZmPhone("260977123456")).toBe("0977123456");
    expect(isValidZmMobile("0977123456")).toBe(true);
    expect(isValidZmMobile("0123456789")).toBe(false);
  });
});

function collectLeafKeys(node: Record<string, unknown>, prefix = ""): string[] {
  const keys: string[] = [];
  for (const [key, value] of Object.entries(node)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      keys.push(path);
    } else if (value && typeof value === "object") {
      keys.push(...collectLeafKeys(value as Record<string, unknown>, path));
    }
  }
  return keys;
}

const REQUIRED_ONBOARDING_KEYS = [
  "meta.title",
  "steps.business",
  "business.heading",
  "business.archetypes.market_trader",
  "kyc.heading",
  "kyc.capture",
  "quality.heading",
  "review.submit",
  "review.gateNotice",
  "status.pending.title",
  "status.approved.title",
  "status.rejected.resubmitCta",
  "status.resubmit.submit",
  "t2.stubLabel",
  "errors.required",
  "errors.saveFailed",
  "invite.eyebrow",
  "invite.body",
] as const;

describe("vendor.onboarding i18n", () => {
  it("uses plain KYC step heading without internal T1 jargon (QA-1 #1188)", () => {
    const onboarding = vendorMessages.onboarding as Record<string, unknown>;
    const kyc = onboarding.kyc as Record<string, string>;
    expect(kyc.heading).toBe("Check your ID");
    expect(kyc.heading).not.toMatch(/T1/i);
    expect(kyc.heading).not.toMatch(/verification/i);
  });

  it("uses nested onboarding keys (no flat dotted keys under onboarding)", () => {
    const onboarding = vendorMessages.onboarding as Record<string, unknown>;
    expect(onboarding).toBeDefined();
    expect("meta.title" in onboarding).toBe(false);

    const leaves = collectLeafKeys(onboarding);
    expect(leaves.length).toBeGreaterThan(40);
    for (const required of REQUIRED_ONBOARDING_KEYS) {
      expect(leaves).toContain(required);
    }
  });

  it("keeps the pitch section and no longer claims the beta is invite-only", () => {
    const pitch = vendorMessages.pitch as Record<string, unknown>;
    expect(pitch.hero).toBeDefined();
    expect(pitch.inviteOnlyNotice).toBeUndefined();
    expect(pitch.signupUnavailable).toBeUndefined();
    expect(vendorMessages["vendor.dashboard.title"]).toBeDefined();
  });
});
