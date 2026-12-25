/**
 * Pure gating policy — deliberately dependency-free.
 *
 * Kept separate from `gating.ts` so it can be unit-tested directly by Node
 * (`--experimental-strip-types`) in ordinary CI, without a browser, a Playwright
 * run, or the E2E workflow. `gating.ts` is the thin wrapper that supplies the
 * strict flag from the existing certification-mode helper.
 */

export type GateKind =
  /** Part of the release-critical suite. In a certification run, missing => FAIL. */
  | "REQUIRED_STRICT"
  /** Genuinely optional founder gate (e.g. Lenco sandbox money, WhatsApp mock). */
  | "OPTIONAL_GATE"
  /** The feature itself is intentionally switched off. */
  | "FEATURE_DISABLED"
  /** The assertion does not apply at this viewport / target. */
  | "VIEWPORT_NOT_APPLICABLE";

/** Issue tracking the restore of the phone sign-in journeys. */
export const PHONE_SIGNIN_RESTORE_ISSUE = "#1967";

/**
 * The run-scoped owner approvals the phone sign-in journeys need before they may
 * request a sign-in code. The hosted workflow maps them only for a manual run with
 * the approve_phone_signin_run box ticked (a re-run keeps it), so otherwise they are the one thing allowed to turn a phone
 * journey into an explicit, labelled skip instead of a failure.
 */
export const OWNER_APPROVAL_FIXTURES: readonly string[] = [
  "E2E_OTP_RECIPIENT_APPROVED",
  "E2E_APPROVED_RUN_ID",
  "E2E_APPROVED_RUN_ATTEMPT",
  "E2E_APPROVED_CUSTOMER_PHONE",
  "E2E_APPROVED_VENDOR_PHONE",
  "verified staging handoff",
];

/** True when the ONLY thing missing is the owner's run-scoped approval. */
export function onlyOwnerApprovalMissing(fixtures: readonly string[]): boolean {
  return (
    fixtures.includes("E2E_OTP_RECIPIENT_APPROVED") &&
    fixtures.every((name) => OWNER_APPROVAL_FIXTURES.includes(name))
  );
}

export type GateVerdict = {
  action: "fail" | "skip";
  kind: GateKind;
  reason: string;
};

export type GateInput = {
  kind: GateKind;
  /** Human-readable journey label, e.g. "vendor authenticated sell flow". */
  journey: string;
  /** Missing fixture variable NAMES, never their values. */
  fixtures?: readonly string[];
  /** Extra non-secret context, e.g. "payment surface not reached". */
  detail?: string;
  /** True in integrated-staging / production-readiness certification. */
  strict: boolean;
};

/**
 * Only REQUIRED_STRICT escalates, and only in a certification run. Every other
 * kind keeps skipping exactly as before, so no genuinely optional founder gate
 * is turned into a failure.
 *
 * SECRET HYGIENE: `fixtures` carries variable NAMES only. Never pass an OTP
 * code, ticket PIN, service-role key, database URL or Vercel bypass secret —
 * the reason string surfaces in failure messages and test reports.
 */
export function resolveGatePolicy(input: GateInput): GateVerdict {
  const { kind, journey, fixtures = [], detail, strict } = input;
  const missing = fixtures.length ? ` — missing fixture(s): ${fixtures.join(", ")}` : "";
  const because = detail ? ` — ${detail}` : "";

  // Everything is configured except the owner's run-scoped approval: skip on
  // purpose and say so, so the skip cannot be mistaken for a pass. Any other
  // missing fixture (transport, map, codes, ticket PIN) keeps its normal verdict.
  if (onlyOwnerApprovalMissing(fixtures)) {
    return {
      action: "skip",
      kind: "FEATURE_DISABLED",
      reason: `FEATURE_DISABLED: ${journey} skipped on purpose: waiting on the owner's run approval for test sign-in codes (restore: ${PHONE_SIGNIN_RESTORE_ISSUE})${missing}${because}`,
    };
  }

  if (kind === "REQUIRED_STRICT" && strict) {
    return {
      action: "fail",
      kind,
      reason: `REQUIRED_STRICT: ${journey} is part of the release-critical suite and cannot be skipped in integrated-staging certification${missing}${because}`,
    };
  }
  return {
    action: "skip",
    kind,
    reason: `${kind}: ${journey} skipped${missing}${because}`,
  };
}
