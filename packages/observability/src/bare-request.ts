/**
 * Server reports say which page or route failed, never what was asked of it. Query strings
 * carry sign-in codes, return paths, search text and locations; headers carry sessions.
 */
function withoutQuery(url: string): string {
  return url.split(/[?#]/)[0] ?? "";
}

/** For `captureRequestError`: the method and the path. */
export function bareRequest(request: { method: string; path: string }): {
  method: string;
  path: string;
  headers: Record<string, string>;
} {
  return { method: request.method, path: withoutQuery(request.path), headers: {} };
}

/**
 * For `beforeSend`: Sentry's own HTTP integrations attach the incoming request (URL, query,
 * headers) to the event whatever the caller passed, so cut it back to method and path.
 */
export function bareEvent<T extends object>(
  event: T & { request?: { method?: string; url?: string } },
): T {
  if (!event.request) return event;
  const { method, url } = event.request;
  return { ...event, request: { method, ...(url ? { url: withoutQuery(url) } : {}) } };
}

/** For `beforeBreadcrumb`: outgoing calls record their query separately and in the URL. */
export function bareBreadcrumb<T extends { data?: Record<string, unknown> }>(crumb: T): T {
  if (!crumb.data) return crumb;
  const data = { ...crumb.data };
  delete data["http.query"];
  delete data["http.fragment"];
  for (const key of ["url", "from", "to"]) {
    const value = data[key];
    if (typeof value === "string") data[key] = withoutQuery(value);
  }
  return { ...crumb, data };
}
