/**
 * One attempt key per person and service, kept for the browser tab. Leaving the checkout and
 * pressing "Book" again then returns to the same unpaid booking instead of making a second one.
 */
function storageKey(userId: string, serviceId: string): string {
  return `convergeo.booking-attempt.${userId}.${serviceId}`;
}

export function newBookingAttempt(userId: string, serviceId: string): string {
  const attempt = crypto.randomUUID();
  try {
    sessionStorage.setItem(storageKey(userId, serviceId), attempt);
  } catch {
    // Storage can be blocked; the key still covers this request.
  }
  return attempt;
}

export function currentBookingAttempt(userId: string, serviceId: string): string {
  try {
    const saved = sessionStorage.getItem(storageKey(userId, serviceId));
    if (saved) return saved;
  } catch {
    // Storage can be blocked.
  }
  return newBookingAttempt(userId, serviceId);
}
