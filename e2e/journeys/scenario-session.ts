import { ORIGINS, STUB_ORIGIN } from "./origins";
import { stubRequests } from "./session";

import type { BrowserContext, APIRequestContext } from "@playwright/test";

export { stubRequests };

type AppRole = keyof typeof ORIGINS;

/** Reset a named stub scenario and sign in to the matching app origin. */
export async function signInScenario(
  context: BrowserContext,
  request: APIRequestContext,
  app: AppRole,
  scenario: string,
): Promise<void> {
  const reply = await request.post(`${STUB_ORIGIN}/__test/reset`, {
    data: { scenario, role: app },
  });
  const value = `base64-${Buffer.from(JSON.stringify(await reply.json())).toString("base64url")}`;
  await context.addCookies([{ name: "sb-127-auth-token", value, url: ORIGINS[app] }]);
}

export async function stubState(request: APIRequestContext): Promise<Record<string, unknown>> {
  return (await request.get(`${STUB_ORIGIN}/__test/state`)).json();
}