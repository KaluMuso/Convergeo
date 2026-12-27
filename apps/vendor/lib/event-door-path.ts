import { LOCALES } from "@vergeo/i18n";

/**
 * An event's door scanner. People the organiser invited to work the door are not
 * sellers, so this one page asks for a sign-in but not for a shop. It shows nothing
 * by itself: the API checks the person's place on this event's team on every call.
 */
export function isEventDoorPath(pathname: string): boolean {
  const segments = pathname.replace(/\/$/, "").split("/");
  const [root, locale, section, eventId, page] = segments;
  return (
    segments.length === 5 &&
    root === "" &&
    (LOCALES as readonly string[]).includes(locale ?? "") &&
    section === "events" &&
    Boolean(eventId) &&
    page === "scan"
  );
}
