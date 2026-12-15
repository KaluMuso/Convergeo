import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

/**
 * #1584: pilot rule is that Convergeo pays the return trip. The buyer return page and
 * the public returns policy must not say the seller/vendor pays it.
 */
function messages(file: string): string {
  return readFileSync(
    resolve(__dirname, `../../../packages/i18n/messages/en/${file}.json`),
    "utf8",
  );
}

describe("return trip is paid by Convergeo in the pilot", () => {
  it("buyer return page says Convergeo pays", () => {
    const orders = JSON.parse(messages("orders")) as {
      return: { lane1: { body: string } };
    };
    expect(orders.return.lane1.body).toMatch(/Convergeo pays/);
    expect(orders.return.lane1.body).not.toMatch(/seller pays/i);
  });

  it("public returns policy does not charge return shipping to the vendor", () => {
    const legal = messages("legal");
    expect(legal).not.toMatch(/return shipping is charged to the vendor/i);
    expect(legal).toMatch(/Convergeo pays the return shipping/);
  });

  it("the faulty-or-wrong help article agrees", () => {
    const article = readFileSync(
      resolve(__dirname, "../content/help/returns-faulty-or-wrong.mdx"),
      "utf8",
    );
    expect(article).not.toMatch(/charged to the vendor/i);
    expect(article).toMatch(/Convergeo pays the return shipping/);
  });
});
