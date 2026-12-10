import { requireVendorBaseUrl, urlOn } from "../fixtures/env";
import { expect, test } from "../fixtures/test-base";

/**
 * Regression for #1376: the phone help-line "Use email instead" control lived
 * inside a <p> (invalid HTML). Browsers reparent the <button> on parse, which
 * breaks React's pointer handlers after hydration while element.click() still
 * works.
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

  const toggle = page.getByRole("button", { name: /use email instead/i });
  await expect(toggle).toBeVisible({ timeout: 15_000 });
  await toggle.click({ force: false });

  await expect(page.getByLabel(/email address/i)).toBeVisible();
  await expect(page.getByLabel(/^password/i)).toBeVisible();
});
