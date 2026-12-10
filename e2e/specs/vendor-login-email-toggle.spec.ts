import { requireVendorBaseUrl, urlOn } from "../fixtures/env";
import { expect, test } from "../fixtures/test-base";

/**
 * Regression for #1376: the help-line "Use email instead" control was only
 * ~19px tall (text line-height) with no 44px touch target. Real taps aimed
 * slightly below the link label hit the form gap (elementFromPoint → FORM) and
 * never reached onEmailFallback; locator.click() at the box centre still passed.
 */
test.use({
  viewport: { width: 360, height: 800 },
  trace: "off",
  video: "off",
  screenshot: "off",
});

test("vendor login · phone help email toggle opens the email form (pointer click)", async ({
  page,
}) => {
  const origin = requireVendorBaseUrl();
  await page.goto(urlOn(origin, "/en/login"));

  const usePhone = page.getByRole("button", { name: /use phone instead/i });
  if (await usePhone.isVisible()) {
    await usePhone.click();
  }

  const toggle = page.getByRole("button", { name: /use email instead/i });
  await expect(toggle).toBeVisible({ timeout: 15_000 });
  const box = await toggle.boundingBox();
  if (!box) throw new Error("email toggle has no layout box");
  // Aim ~16px below the control centre — misses the old ~19px-tall link, hits min-h-11 target.
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2 + 16);

  await expect(page.getByLabel(/email address/i)).toBeVisible();
  await expect(page.getByLabel(/^password/i)).toBeVisible();
});
