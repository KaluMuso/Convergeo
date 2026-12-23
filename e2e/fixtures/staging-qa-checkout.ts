import { expect, type Page } from "@playwright/test";

import { lenco } from "./env";
import { completeSandboxMomoPush } from "./lenco";
import { nationalNumberFromE164 } from "./phone";
import { guardApprovedPaymentRequests } from "./outbound-approval";
import { missingSandboxMomoEvidence } from "./sandbox-momo-evidence";

function payerNationalFromSandbox(): string {
  const raw = lenco.testMomoNumber.trim();
  return nationalNumberFromE164(raw.startsWith("+") ? raw : `+260${raw.replace(/^0/, "")}`);
}

/**
 * Pay a ticket or service_deposit group checkout with the Lenco sandbox MoMo leg only.
 */
export async function payGroupCheckoutSandboxMomo(page: Page): Promise<void> {
  const missing = missingSandboxMomoEvidence(lenco);
  if (missing.length > 0) {
    throw new Error(`group checkout MoMo requires sandbox evidence: ${missing.join(", ")}`);
  }
  await guardApprovedPaymentRequests(page, "momo");
  await expect(page.getByTestId("group-checkout")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("checkout-payment-methods")).toBeVisible({ timeout: 30_000 });

  const methods = page.getByTestId("checkout-payment-methods");
  const methodRadios = methods.locator('input[name="payment-method"]');
  await methodRadios.first().check();
  await page.getByTestId("payment-rail-mtn").click();
  const payer = payerNationalFromSandbox();
  const payerInput = page.locator('input[autocomplete="tel-national"]');
  await expect(payerInput).toHaveCount(1);
  await payerInput.fill(payer);

  const continueBtn = methods.getByRole("button", { name: /continue|pay/i }).first();
  await continueBtn.click();
  await completeSandboxMomoPush(page);
  await expect(page.getByTestId("payment-confirming").or(page.getByTestId("group-checkout-closed")))
    .toBeVisible({ timeout: 120_000 })
    .catch(async () => {
      // Success may navigate away from the group surface.
      if (/checkout\/(success|pending)/.test(page.url())) return;
      throw new Error("group checkout: payment did not reach a success surface");
    });
}
