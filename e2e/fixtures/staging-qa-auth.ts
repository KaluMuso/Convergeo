import { expect, type Page } from "@playwright/test";

import { BASE_URL, path, requireVendorBaseUrl, urlOn } from "./env";
import { nationalNumberFromE164 } from "./phone";
import { guardApprovedOtpRequests } from "./outbound-approval";
import {
  missingStagingQaPersona,
  stagingQa,
  type StagingQaPersona,
} from "./staging-qa";

type LoginOptions = {
  /** Locale-prefixed path on the portal being opened. */
  next?: string;
  /** When set, login on the vendor origin (organiser + vendor flows). */
  portal?: "customer" | "vendor";
};

function personaLogin(persona: StagingQaPersona) {
  const creds =
    persona === "customer"
      ? stagingQa.customer
      : persona === "organiser"
        ? stagingQa.organiser
        : stagingQa.vendor;
  if (!creds) {
    throw new Error(
      `staging QA ${persona} login unavailable (${missingStagingQaPersona(persona).join(", ")})`,
    );
  }
  return creds;
}

async function loginViaPhoneOtp(
  page: Page,
  persona: StagingQaPersona,
  options: LoginOptions,
): Promise<void> {
  const { phone, otp } = personaLogin(persona);
  const useVendorPortal = options.portal === "vendor" || persona !== "customer";
  const origin = useVendorPortal ? requireVendorBaseUrl() : BASE_URL;
  const destination = options.next ?? path(useVendorPortal ? "/services" : "/");
  const loginQuery = `/login?next=${encodeURIComponent(destination)}`;
  // urlOn() adds the locale segment itself; path() already includes it.
  const targetUrl = useVendorPortal ? urlOn(origin, loginQuery) : path(loginQuery);

  await guardApprovedOtpRequests(
    page,
    persona === "customer" ? "customer" : "vendor",
    phone,
  );
  await page.goto(targetUrl);
  const phoneInput = page.getByRole("textbox", { name: /phone|mobile/i });
  await expect(phoneInput).toBeVisible({ timeout: 20_000 });
  await phoneInput.fill(nationalNumberFromE164(phone));
  await page
    .getByRole("button", { name: /continue|send|next|get code/i })
    .first()
    .click();
  await page.waitForURL(/\/otp(\?|$)/, { timeout: 20_000 });
  await page.getByRole("textbox", { name: "Digit 1 of 6" }).click();
  for (const digit of otp.slice(0, 6)) {
    await page.keyboard.type(digit);
  }
  await page.waitForURL(
    (url) => {
      if (useVendorPortal) {
        return url.origin === origin && url.pathname === destination.split(/[?#]/)[0];
      }
      return url.pathname === destination.split(/[?#]/)[0];
    },
    { timeout: 30_000 },
  );
}

export async function loginStagingQaCustomer(
  page: Page,
  options: Omit<LoginOptions, "portal"> = {},
): Promise<void> {
  await loginViaPhoneOtp(page, "customer", { ...options, portal: "customer" });
}

export async function loginStagingQaOrganiser(
  page: Page,
  options: Omit<LoginOptions, "portal"> = {},
): Promise<void> {
  await loginViaPhoneOtp(page, "organiser", { ...options, portal: "vendor" });
}

export async function loginStagingQaVendor(
  page: Page,
  options: Omit<LoginOptions, "portal"> = {},
): Promise<void> {
  await loginViaPhoneOtp(page, "vendor", { ...options, portal: "vendor" });
}