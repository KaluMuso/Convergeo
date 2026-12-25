/**
 * What a server error report may say about its request: the method and the path.
 * Headers and the query string can carry sessions and invite tokens, so they are dropped.
 */
export function bareRequest(request: { method: string; path: string }): {
  method: string;
  path: string;
  headers: Record<string, string>;
} {
  return {
    method: request.method,
    path: request.path.split(/[?#]/)[0] ?? "",
    headers: {},
  };
}
