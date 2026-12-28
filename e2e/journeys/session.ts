import { ORIGINS, STUB_ORIGIN } from "./origins";

import type { BrowserContext, APIRequestContext } from "@playwright/test";

export type Role = keyof typeof ORIGINS;

export type StubRequest = {
  method: string;
  path: string;
  search: string;
  body: unknown;
  role: string | null;
  answered: boolean;
};

/** Fresh test data and a signed-in browser for one role. */
export async function signIn(
  context: BrowserContext,
  request: APIRequestContext,
  role: Role,
): Promise<void> {
  const reply = await request.post(`${STUB_ORIGIN}/__test/reset`, { data: { scenario: role } });
  const value = `base64-${Buffer.from(JSON.stringify(await reply.json())).toString("base64url")}`;
  await context.addCookies([{ name: "sb-127-auth-token", value, url: ORIGINS[role] }]);
}

export async function stubRequests(request: APIRequestContext): Promise<StubRequest[]> {
  return (await request.get(`${STUB_ORIGIN}/__test/requests`)).json();
}
