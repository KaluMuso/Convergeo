import { fetchPublicPilotAmounts, readPublicFeatureFlag } from "./shops-pilot-display";

/** Same flag names the API reads in `cod_phone_ok` (checkout_payment.py). */
export const COD_UNVERIFIED_PHONE_FLAG = "cod_unverified_contact_phone";
export const UNVERIFIED_CONTACT_PHONE_FLAG = "checkout_unverified_contact_phone";

/**
 * Pure rule: cash can be chosen for guests of the pilot only when BOTH contact-phone
 * flags are on. `pay_at_door` and `courier_dispatch` play no part, matching the API.
 */
export function isCashChoosable(flags: { codUnverifiedPhone: boolean; contactPhone: boolean }) {
  return flags.codUnverifiedPhone && flags.contactPhone;
}

/** Public `feature_flags` read (anon select is allowed); any failure reads as OFF. */
export async function readCashChoosable(): Promise<boolean> {
  const [codUnverifiedPhone, contactPhone] = await Promise.all([
    readPublicFeatureFlag(COD_UNVERIFIED_PHONE_FLAG),
    readPublicFeatureFlag(UNVERIFIED_CONTACT_PHONE_FLAG),
  ]);
  return isCashChoosable({ codUnverifiedPhone, contactPhone });
}

/**
 * What the storefront may say about cash: the real limit, and only when cash can be
 * chosen at all. `null` hides every cash line (flags off, or the limit is unknown).
 */
export async function readCashOffer(): Promise<{ capNgwee: number } | null> {
  const [choosable, amounts] = await Promise.all([readCashChoosable(), fetchPublicPilotAmounts()]);
  const cap = amounts.codCapNgwee;
  return choosable && cap !== null && cap > 0 ? { capNgwee: cap } : null;
}
