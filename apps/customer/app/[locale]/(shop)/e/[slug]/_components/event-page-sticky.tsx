"use client";
import { useEffect, useMemo, useState } from "react";

import {
  EVENT_TICKET_PICKER_ID,
  EventStickyCta,
  type EventStickyCtaProps,
} from "./event-sticky-cta";
export function EventPageSticky(props: Omit<EventStickyCtaProps, "observeRef">) {
  // A new ref object once the picker is found: the bar's effect runs before this
  // one, so filling a stable ref here would never start the observer.
  const [picker, setPicker] = useState<HTMLElement | null>(null);
  useEffect(() => {
    setPicker(document.getElementById(EVENT_TICKET_PICKER_ID));
  }, []);
  const observeRef = useMemo(() => ({ current: picker }), [picker]);
  return <EventStickyCta {...props} observeRef={observeRef} />;
}
