import { expect, type Page } from "@playwright/test";

import { path, requireVendorBaseUrl } from "./env";
import { fillScannerCredential } from "./scanner-artifact-test";
import { loginStagingQaOrganiser } from "./staging-qa-auth";

export async function organiserScanTicketManual(
  page: Page,
  eventId: string,
  ticketId: string,
  pin: string,
): Promise<void> {
  requireVendorBaseUrl();
  const scanRoute = path(`/events/${eventId}/scan`);
  await loginStagingQaOrganiser(page, { next: scanRoute });
  await expect(page).toHaveURL(new RegExp(`/events/${eventId}/scan`));

  const scannerRoot = page.getByTestId("event-scan-root");
  const manualForm = page.getByTestId("event-scan-manual-fallback");
  const switchToManual = page.getByTestId("event-scan-switch-manual");

  await expect(scannerRoot).toBeVisible({ timeout: 20_000 });
  await expect(manualForm.or(switchToManual)).toBeVisible({ timeout: 20_000 });
  if (await switchToManual.isVisible()) {
    try {
      await switchToManual.click({ timeout: 3_000 });
    } catch {
      await expect(manualForm).toBeVisible({ timeout: 5_000 });
    }
  }
  await expect(manualForm).toBeVisible();

  const ticketIdInput = manualForm.getByTestId("event-scan-manual-ticket-id");
  const pinInput = manualForm.getByTestId("event-scan-manual-pin");
  const submit = manualForm.getByTestId("event-scan-manual-submit");

  await ticketIdInput.fill(ticketId);
  await fillScannerCredential(pinInput, pin);
  await submit.click();
  await expect(page.getByTestId("event-scan-flash-success")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("event-scan-flash-success")).toHaveAttribute(
    "data-scan-result-kind",
    "valid",
  );

  await ticketIdInput.fill(ticketId);
  await fillScannerCredential(pinInput, pin);
  await submit.click();
  const rejection = page.getByTestId("event-scan-flash-error");
  await expect(rejection).toBeVisible({ timeout: 20_000 });
  await expect(rejection).toHaveAttribute("data-scan-result-kind", "conflict");
}
