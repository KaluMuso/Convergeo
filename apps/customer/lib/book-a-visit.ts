/** Pilot “Book a visit” landing — field onboarding for Lusaka shops (Lane C-U24). */

// King, 11 Dec 2026: pilot support/call line is +260761359005 (hours Mon–Sat 08:00–18:00).
export const BOOK_A_VISIT_PHONE_DISPLAY = "+260761359005";
export const BOOK_A_VISIT_PHONE_TEL = "tel:+260761359005";

export function bookAVisitPath(locale: string): string {
  return `/${locale}/book-a-visit`;
}
