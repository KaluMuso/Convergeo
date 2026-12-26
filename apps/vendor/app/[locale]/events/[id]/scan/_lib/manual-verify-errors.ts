/**
 * Maps `POST /tickets/verify` failures (scanned QR or typed PIN) onto the
 * organiser scanner's result flash kinds.
 *
 * Every branch here is a *server* verdict being reported honestly to the door
 * staff: the browser never decides that a ticket is (or is not) checked in. In
 * particular `ticket_invalid_pin` and `ticket_already_checked_in` map to their
 * own kinds rather than the generic `rejected` one, because `rejected` is the
 * only kind that offers the organiser-override form — a wrong PIN or a
 * spent single-use ticket must never be overridable straight from the failure.
 */

import { ApiError } from "@vergeo/config";

import type { ScanResultKind } from "../_components/scan-result-flash";

/** Error codes raised by `services/api/app/routers/ticket_verify.py`. */
const KIND_BY_ERROR_CODE: Record<string, ScanResultKind> = {
  // Single-use enforcement: the ticket was already spent (409).
  ticket_already_checked_in: "conflict",
  // Wrong PIN for a real ticket (422).
  ticket_invalid_pin: "invalid_pin",
  // The rotating QR on the guest's phone is out of date (422).
  ticket_qr_stale: "stale_window",
  // The QR was not made by us for this ticket (422).
  ticket_invalid_code: "invalid_sig",
  // A real ticket, for another date or another event (409). An override would be
  // refused by the server as well, so none is offered.
  ticket_wrong_instance: "wrong_session",
  ticket_wrong_event: "wrong_session",
  // Caller holds no SCAN_ROLES membership on this event, or the ticket belongs
  // to another organiser (403).
  forbidden: "unauthorized",
  // No such ticket, or no such event (404).
  not_found: "unknown_ticket",
};

export function verifyErrorKind(code: string | undefined): ScanResultKind {
  if (!code) {
    return "rejected";
  }
  return KIND_BY_ERROR_CODE[code] ?? "rejected";
}

/**
 * True when the server answered and refused. A dropped connection, an outage, a
 * rate limit or an expired sign-in is not a verdict on the ticket.
 */
export function isServerVerdict(error: unknown): error is ApiError {
  return (
    error instanceof ApiError &&
    error.status >= 400 &&
    error.status < 500 &&
    error.status !== 401 &&
    error.status !== 408 &&
    error.status !== 429
  );
}
