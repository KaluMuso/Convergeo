"use client";

import { useEffect, useState } from "react";

const RELATED_CONTAINER_ID = "pdp-related";
const RELATED_RAIL_SELECTOR = '[data-testid="pdp-related"]';

function railPresent(): boolean {
  const container = document.getElementById(RELATED_CONTAINER_ID);
  return container?.querySelector(RELATED_RAIL_SELECTOR) != null;
}

/**
 * True once the related-items rail has actually rendered cards on the page. The rail
 * streams in after the buy box and renders nothing when there are no similar items, so
 * the "See similar items" link must only appear when there is something to jump to.
 */
export function useHasSimilarItems(): boolean {
  const [has, setHas] = useState(false);

  useEffect(() => {
    const update = (): void => setHas(railPresent());
    update();
    const container = document.getElementById(RELATED_CONTAINER_ID);
    if (!container) {
      return undefined;
    }
    const observer = new MutationObserver(update);
    observer.observe(container, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, []);

  return has;
}
