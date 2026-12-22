/**
 * Dedicated staging QA personas for Batch Q6 and similar long-form flows.
 *
 * Credentials are read ONLY from STAGING_QA_* environment variables. Values are
 * never logged, committed, or echoed in failure messages.
 */

import { str } from "./env";

export type StagingQaPersona = "customer" | "organiser" | "vendor";

export type StagingQaPhoneLogin = {
  phone: string;
  otp: string;
};

function phoneLogin(prefix: string): StagingQaPhoneLogin | null {
  const phone = str(`${prefix}_PHONE`);
  const otp = str(`${prefix}_OTP`);
  if (!phone || !/^\d{6}$/.test(otp)) {
    return null;
  }
  return { phone, otp };
}

export const stagingQa = {
  customer: phoneLogin("STAGING_QA_CUSTOMER"),
  organiser: phoneLogin("STAGING_QA_ORGANISER"),
  vendor: phoneLogin("STAGING_QA_VENDOR"),
};

/** Env var names only — safe for skip reasons and CI annotations. */
export function missingStagingQaPersona(persona: StagingQaPersona): string[] {
  const prefix =
    persona === "customer"
      ? "STAGING_QA_CUSTOMER"
      : persona === "organiser"
        ? "STAGING_QA_ORGANISER"
        : "STAGING_QA_VENDOR";
  const missing: string[] = [];
  if (!str(`${prefix}_PHONE`)) missing.push(`${prefix}_PHONE`);
  if (!/^\d{6}$/.test(str(`${prefix}_OTP`))) missing.push(`${prefix}_OTP`);
  return missing;
}

export function missingStagingQaCore(): string[] {
  return [
    ...new Set([
      ...missingStagingQaPersona("customer"),
      ...missingStagingQaPersona("organiser"),
      ...missingStagingQaPersona("vendor"),
    ]),
  ];
}
