/**
 * The development server compiles a route the first time it is asked for, and a
 * navigation that waits on that compile can time out on a small runner. Ask for
 * every route the journeys open, one at a time, before the first test.
 */
import { ORIGINS } from "./origins";

const ROUTES: [keyof typeof ORIGINS, string][] = [
  ["customer", "/en/search?q=kettle"],
  ["customer", "/en/p/journey-kettle"],
  ["customer", "/en/cart"],
  ["customer", "/en/checkout"],
  ["customer", "/en/checkout/pending/0c000000-0000-4000-8000-000000000001"],
  ["vendor", "/en/orders/0d000000-0000-4000-8000-000000000001"],
  ["vendor", "/en/login"],
  ["admin", "/en/orders/0d000000-0000-4000-8000-000000000002"],
];

export default async function warmUp(): Promise<void> {
  for (const [app, path] of ROUTES) {
    // Any answer will do, a redirect or an error included: the route is compiled.
    await fetch(`${ORIGINS[app]}${path}`, {
      redirect: "manual",
      signal: AbortSignal.timeout(180_000),
    });
  }
}
