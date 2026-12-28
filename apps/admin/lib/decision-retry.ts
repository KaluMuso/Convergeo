import { ApiError } from "@vergeo/config";

/** Reference to quote to support: the API request id when the failure carried one. */
export function decisionFailureReference(error: unknown): string | null {
  if (error instanceof ApiError && error.requestId && error.requestId !== "unknown") {
    return error.requestId;
  }
  return null;
}
