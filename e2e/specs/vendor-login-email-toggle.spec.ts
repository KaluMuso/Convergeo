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

  const centerX = box.x + box.width / 2;
  const centerY = box.y + box.height / 2;
  const tapY = centerY + 16;

  const elementTagAt = (x: number, y: number) =>
    page.evaluate(
      ({ px, py }) => {
        const el = document.elementFromPoint(px, py);
        if (!el) return null;
        const type = el instanceof HTMLButtonElement ? el.type : "";
        return type ? `${el.tagName}[type=${type}]` : el.tagName;
      },
      { px: x, py: y },
    );

  // Centre of the control must be the fallback button (not an overlay / invalid markup reparent).
  await expect(elementTagAt(centerX, centerY)).resolves.toMatch(/^BUTTON/i);
  // Offset tap must still hit the button once min-h-11 expands the touch target (fails on parent ~19px box).
  await expect(elementTagAt(centerX, tapY)).resolves.toMatch(/^BUTTON/i);

  await page.mouse.click(centerX, tapY);

  await expect(page.getByLabel(/email address/i)).toBeVisible();
  await expect(page.getByLabel(/^password/i)).toBeVisible();
});
