import { getApiBaseUrl } from "../../../../lib/api-base-url";

export type AccountServerFetchResult<T> = { ok: true; data: T } | { ok: false };

export async function fetchAccountAuthorizedJson<T>(
  accessToken: string,
  path: string,
  pick: (body: unknown) => T,
): Promise<AccountServerFetchResult<T>> {
  const base = getApiBaseUrl();
  if (!base) {
    return { ok: false };
  }
  try {
    const response = await fetch(`${base}${path}`, {
      headers: {
        Authorization: `Bearer ${accessToken}`,
        Accept: "application/json",
      },
      cache: "no-store",
    });
    if (!response.ok) {
      return { ok: false };
    }
    const body = (await response.json()) as unknown;
    return { ok: true, data: pick(body) };
  } catch {
    return { ok: false };
  }
}
