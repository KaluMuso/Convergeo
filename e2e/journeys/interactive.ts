import type { Locator } from "@playwright/test";

/**
 * Click only once the page has taken over the element.
 *
 * A page is visible before it is interactive: the server draws it, then React
 * attaches to it. The browser's own "network idle" does not say when that is
 * done, and a click before it can be thrown away without any error. React marks
 * every element it has attached to, so wait for that mark on the element about
 * to be clicked, then click once. There is no retry: if the link or button is
 * really broken, the click lands and the test's next check still fails.
 */
export async function clickWhenInteractive(target: Locator, timeout = 60_000): Promise<void> {
  const element = target.first();
  await element.waitFor({ state: "visible", timeout });
  const handle = await element.elementHandle({ timeout });
  if (!handle) throw new Error("clickWhenInteractive: the element disappeared before it was ready");
  await element
    .page()
    .waitForFunction(
      (node) => Object.keys(node).some((key) => key.startsWith("__reactProps$")),
      handle,
      { timeout },
    );
  await element.click({ timeout });
}
