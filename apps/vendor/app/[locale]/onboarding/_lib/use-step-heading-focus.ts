import { useLayoutEffect, useRef } from "react";

/** Move focus to the step heading on enter — avoids focus landing on the page body. */
export function useStepHeadingFocus(stepKey: string | number) {
  const headingRef = useRef<HTMLHeadingElement>(null);

  useLayoutEffect(() => {
    const el = headingRef.current;
    if (!el) {
      return;
    }
    el.focus({ preventScroll: true });
  }, [stepKey]);

  return headingRef;
}
