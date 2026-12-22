import { expect, test } from "../fixtures/scanner-artifact-test";
import { path, lenco, requireVendorBaseUrl, str, urlOn } from "../fixtures/env";
import {
  loginStagingQaCustomer,
  loginStagingQaOrganiser,
  loginStagingQaVendor,
} from "../fixtures/staging-qa-auth";
import { payGroupCheckoutSandboxMomo } from "../fixtures/staging-qa-checkout";
import { organiserScanTicketManual } from "../fixtures/staging-qa-scan";
import { missingStagingQaCore, missingStagingQaPersona } from "../fixtures/staging-qa";
import { missingSandboxMomoEvidence } from "../fixtures/sandbox-momo-evidence";

test.use({ serviceWorkers: "block", viewport: { width: 390, height: 844 } });

const stagingQ6Prerequisites = [
  ...missingStagingQaCore(),
  ...missingSandboxMomoEvidence(lenco),
  ...stagingApprovalsMissing(),
];

function skipIfMissing(vars: string[], reason: string): void {
  if (vars.length === 0) return;
  test.skip(true, `${reason}: ${vars.join(", ")}`);
}

function stagingApprovalsMissing(): string[] {
  const missing: string[] = [];
  if (str("E2E_OTP_RECIPIENT_APPROVED") !== "1") missing.push("E2E_OTP_RECIPIENT_APPROVED");
  if (str("E2E_MOMO_PROVIDER_APPROVED") !== "1") missing.push("E2E_MOMO_PROVIDER_APPROVED");
  if (str("E2E_APPROVED_CUSTOMER_ORIGIN") !== str("E2E_BASE_URL")) {
    missing.push("E2E_APPROVED_CUSTOMER_ORIGIN");
  }
  return missing;
}

function futureInstanceFields(): { starts: string; ends: string } {
  const start = new Date(Date.now() + 8 * 24 * 60 * 60 * 1000);
  start.setUTCMinutes(0, 0, 0);
  const end = new Date(start.getTime() + 2 * 60 * 60 * 1000);
  const fmt = (d: Date) => d.toISOString().slice(0, 16);
  return { starts: fmt(start), ends: fmt(end) };
}

test.describe("staging batch Q6 @staging", () => {
  test.describe.configure({ mode: "serial" });
  test.skip(
    stagingQ6Prerequisites.length > 0,
    `staging Q6 prerequisites: ${stagingQ6Prerequisites.join(", ")}`,
  );

  test("(E) organiser event + 3 tiers → buy → wallet QR → scan → duplicate rejected", async ({
    page,
  }) => {
    test.setTimeout(600_000);

    const stamp = Date.now();
    const eventTitle = `E2E Q6 expo ${stamp}`;
    let eventId = "";
    let ticketId = "";
    let ticketPin = "";

    await test.step("organiser creates and publishes event", async () => {
      skipIfMissing(missingStagingQaPersona("organiser"), "organiser login");
      await loginStagingQaOrganiser(page, { next: path("/events/new") });
      await page.getByRole("textbox", { name: /title/i }).first().fill(eventTitle);
      await page
        .locator("textarea")
        .first()
        .fill("Batch Q6 staging certification — organiser-created event.");
      const venue = page.getByRole("textbox", { name: /venue/i }).first();
      if (await venue.isVisible()) await venue.fill("Lusaka Showgrounds");
      const { starts, ends } = futureInstanceFields();
      const startInputs = page.locator('input[type="datetime-local"]');
      await startInputs.nth(0).fill(starts);
      await startInputs.nth(1).fill(ends);
      const capacity = page.getByRole("spinbutton").first();
      if (await capacity.isVisible()) await capacity.fill("200");
      await page
        .getByRole("button", { name: /^save|create/i })
        .first()
        .click();
      await expect(page).toHaveURL(/\/events\/[0-9a-f-]+\/edit/, { timeout: 60_000 });
      const match = page.url().match(/\/events\/([0-9a-f-]+)\/edit/);
      if (!match) throw new Error("event id not found after create");
      eventId = match[1];
      await page.getByRole("button", { name: /publish/i }).click();
    });

    await test.step("organiser adds tier ticket type with 3 price tiers", async () => {
      await page.goto(urlOn(requireVendorBaseUrl(), `/events/${eventId}/tickets`));
      await page
        .getByRole("button", { name: /add|new ticket|create/i })
        .first()
        .click();
      await page
        .getByLabel(/kind|type/i)
        .selectOption("tier")
        .catch(async () => {
          await page.locator("select").first().selectOption("tier");
        });
      await page.getByRole("textbox", { name: /name/i }).first().fill("Tiered admission");
      await page.getByRole("textbox", { name: /price/i }).first().fill("80");
      await page.getByRole("button", { name: /^save/i }).first().click();
      const tierTypeRow = page.getByText("Tiered admission").first();
      await expect(tierTypeRow).toBeVisible({ timeout: 30_000 });
      await page
        .getByRole("button", { name: /pricing|tiers/i })
        .first()
        .click();
      // Tier rows are the `li.items-end` rows; the enclosing ticket-type <li> also contains
      // the early-bird price input, so match on the row's own class and require a quantity input.
      const tierItems = page.locator("li.items-end").filter({
        has: page.locator('input[inputmode="numeric"]'),
      });
      const tierRows = 3;
      for (let i = 0; i < tierRows; i += 1) {
        if (i >= 1) {
          await page.getByRole("button", { name: /add tier/i }).click();
        }
        const row = tierItems.nth(i);
        await row.locator('input[inputmode="numeric"]').fill(String(i + 1));
        await row.locator('input[inputmode="decimal"]').fill(String(80 - i * 5));
      }
      await page.getByRole("button", { name: /save tiers/i }).click();
    });

    await test.step("customer buys ticket (Lenco sandbox)", async () => {
      skipIfMissing(missingStagingQaPersona("customer"), "customer login");
      await loginStagingQaCustomer(page);
      await page.goto(path(`/search?q=${encodeURIComponent(eventTitle)}`));
      await page
        .getByRole("link", { name: new RegExp(eventTitle, "i") })
        .first()
        .click();
      await expect(page).toHaveURL(/\/e\//);
      const picker = page.locator('section[aria-labelledby^="ticket-picker-"]');
      await expect(picker).toBeVisible({ timeout: 30_000 });
      const buyResponse = page.waitForResponse(
        (res) =>
          new URL(res.url()).pathname === "/tickets/checkout" && res.request().method() === "POST",
      );
      await picker.getByRole("button", { name: /get ticket|pay|buy/i }).click();
      const checkoutRes = await buyResponse;
      expect(checkoutRes.ok()).toBeTruthy();
      const body = (await checkoutRes.json()) as { checkout_group_id?: string };
      expect(body.checkout_group_id).toBeTruthy();
      await page.goto(path(`/checkout?group=${encodeURIComponent(body.checkout_group_id!)}`));
      await payGroupCheckoutSandboxMomo(page);
    });

    await test.step("wallet shows QR for issued ticket", async () => {
      await page.goto(path("/account/tickets"));
      const ticketLink = page.locator(`a[href*="/account/tickets/"]`).first();
      await expect(ticketLink).toBeVisible({ timeout: 60_000 });
      const href = await ticketLink.getAttribute("href");
      ticketId = href?.split("/").pop() ?? "";
      expect(ticketId.length).toBeGreaterThan(10);
      await ticketLink.click();
      await expect(page.locator("[data-ticket-wallet]")).toBeVisible({ timeout: 30_000 });
      await expect(
        page
          .locator("[data-ticket-qr-window]:not([hidden])")
          .or(page.locator("[data-ticket-qr-expired]")),
      ).toBeVisible({ timeout: 30_000 });
      const pinBlock = page.locator("[data-ticket-pin]");
      await expect(pinBlock).toBeVisible({ timeout: 20_000 });
      ticketPin = ((await pinBlock.textContent()) ?? "").replace(/\s/g, "");
      expect(ticketPin).toMatch(/^\d{6}$/);
    });

    await test.step("organiser scans then duplicate is rejected", async () => {
      if (!/^\d{6}$/.test(ticketPin)) {
        test.skip(true, "ticket PIN not recovered — scanner leg blocked");
        return;
      }
      await organiserScanTicketManual(page, eventId, ticketId, ticketPin);
    });
  });

  test("(S) beauty service → book → vendor accepts → customer confirms → released", async ({
    page,
  }) => {
    test.setTimeout(600_000);

    const stamp = Date.now();
    let serviceSlug = "";
    let jobId = "";
    let orderId = "";

    await test.step("vendor lists bookable beauty service", async () => {
      skipIfMissing(missingStagingQaPersona("vendor"), "vendor login");
      await loginStagingQaVendor(page, { next: path("/services/new") });
      await page.getByRole("textbox", { name: /title/i }).first().fill(`Q6 Beauty ${stamp}`);
      await page.locator("select").first().selectOption("beauty");
      await page.locator("textarea").first().fill("Staging batch Q6 — express manicure.");
      await page.getByRole("textbox", { name: /area/i }).fill("Lusaka, Woodlands");
      await page
        .getByRole("textbox", { name: /from price|price/i })
        .first()
        .fill("150");
      await page.getByRole("checkbox", { name: /book online|bookable/i }).check();
      await page.getByLabel(/booking price/i).fill("150");
      const createResponse = page.waitForResponse(
        (res) =>
          res.request().method() === "POST" &&
          /\/vendor\/services\/?$/.test(new URL(res.url()).pathname),
      );
      await page.getByRole("button", { name: /publish/i }).click();
      const created = await createResponse;
      expect(created.ok()).toBeTruthy();
      const body = (await created.json()) as { service?: { slug?: string } };
      serviceSlug = body.service?.slug ?? "";
      expect(serviceSlug.length).toBeGreaterThan(1);
      await expect(page).toHaveURL(/\/services\/[0-9a-f-]+\/edit/, { timeout: 60_000 });
    });

    await test.step("customer requests booking and pays deposit (Lenco sandbox)", async () => {
      skipIfMissing(missingStagingQaPersona("customer"), "customer login");
      await loginStagingQaCustomer(page);
      await page.goto(path(`/s/${serviceSlug}`));
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible({ timeout: 30_000 });
      await page.getByRole("button", { name: /book/i }).first().click();
      await expect(page).toHaveURL(/checkout\?group=.*kind=service_deposit/, { timeout: 30_000 });
      const jobMatch = page.url().match(/[?&]job=([0-9a-f-]+)/);
      if (jobMatch) jobId = jobMatch[1];
      await payGroupCheckoutSandboxMomo(page);
      const orderMatch = page.url().match(/orders\/([0-9a-f-]+)/);
      if (orderMatch) orderId = orderMatch[1];
    });

    await test.step("vendor accepts the order", async () => {
      await loginStagingQaVendor(page, { next: path("/orders") });
      const confirm = page.getByRole("button", { name: /^confirm/i }).first();
      await expect(confirm).toBeVisible({ timeout: 60_000 });
      await confirm.click();
      const sheetConfirm = page.getByRole("button", { name: /^confirm/i }).last();
      if (await sheetConfirm.isVisible()) await sheetConfirm.click();
    });

    await test.step("vendor marks job complete", async () => {
      if (!jobId) {
        await loginStagingQaCustomer(page, { next: path("/account/jobs") });
        const jobLink = page.locator('a[href*="/account/jobs/"]').first();
        await expect(jobLink).toBeVisible({ timeout: 60_000 });
        jobId = (await jobLink.getAttribute("href"))?.split("/").pop() ?? "";
      }
      await loginStagingQaVendor(page, { next: path(`/jobs/${jobId}`) });
      await page.getByRole("button", { name: /mark.*complete|complete/i }).click();
      await expect(page.getByText(/marked|complete/i).first()).toBeVisible({ timeout: 30_000 });
    });

    await test.step("customer confirms completion — escrow released", async () => {
      await loginStagingQaCustomer(page, { next: path(`/account/jobs/${jobId}`) });
      await page.getByRole("button", { name: /confirm/i }).click();
      if (!orderId) {
        const orderLink = page.locator('a[href*="/account/orders/"]').first();
        if (await orderLink.isVisible()) {
          orderId = (await orderLink.getAttribute("href"))?.split("/").pop() ?? "";
        }
      }
      if (orderId) {
        await page.goto(path(`/account/orders/${orderId}`));
        const strip = page.getByTestId("order-escrow-strip");
        await expect(strip).toBeVisible({ timeout: 60_000 });
        await expect(strip.locator('li[aria-current="step"]')).toBeVisible();
      } else {
        await expect(page.getByText(/confirmed|released/i).first()).toBeVisible({
          timeout: 60_000,
        });
      }
    });
  });
});
