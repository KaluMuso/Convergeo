/** Gates for the events poster detail experience (slice V4). */
export type EventPosterFlags = {
  /** Vertical shell v2 (storefront `vertical_shell_v2`). Default off. */
  verticalShellV2: boolean;
  /** Events pilot (`events_live`). Default off. */
  eventsLive: boolean;
};

/**
 * The poster hero replaces the generic event detail only when both flags are on.
 * Either flag off keeps the existing page (this experience renders nothing).
 */
export function isEventPosterExperienceEnabled(flags: EventPosterFlags): boolean {
  return flags.verticalShellV2 === true && flags.eventsLive === true;
}
