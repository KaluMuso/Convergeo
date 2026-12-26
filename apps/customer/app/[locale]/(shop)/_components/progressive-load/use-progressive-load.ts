"use client";

import { usePrefersReducedData } from "@vergeo/ui/src/use-prefers-reduced-data";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

import {
  discardPlaceIfReloaded,
  ensureEntryId,
  loadSaver,
  readSnapshot,
} from "./progressive-load-restore";

/** Pages loaded by scrolling before the shopper must press Load more (keeps the footer reachable). */
export const DEFAULT_MAX_AUTO_LOADS = 3;

export type ProgressiveLoadStatus = "ready" | "loading" | "error" | "complete";

export type ProgressivePage<T> = {
  items: T[];
  /** Opaque cursor for the next page, or null when exhausted. */
  nextCursor: string | null;
};

export type ProgressiveLoadOptions<T extends { id: string }> = {
  /** Server-rendered first page (SEO / first paint). */
  initialItems: T[];
  /** Cursor for the page after `initialItems`, or null when none. */
  initialCursor: string | null;
  /**
   * Stable identity for the current filter/sort/query/locale set.
   * When this changes, items and cursor reset to the initial page.
   */
  resetKey: string;
  fetchPage: (cursor: string, signal: AbortSignal) => Promise<ProgressivePage<T>>;
  /**
   * When true (default), use IntersectionObserver to trigger one fetch when the
   * sentinel enters the viewport. Disabled when unsupported, when the user has
   * `Save-Data`, or when `preferButtonOnly` is set.
   */
  enableIntersectionObserver?: boolean;
  preferButtonOnly?: boolean;
  /** Scroll-triggered loads allowed before only the button loads more. */
  maxAutoLoads?: number;
  /** Keep loaded pages and scroll position for the browser Back button (default true). */
  restore?: boolean;
};

export type ProgressiveLoadResult<T extends { id: string }> = {
  items: T[];
  status: ProgressiveLoadStatus;
  hasMore: boolean;
  lastAppendedCount: number;
  /** True once at least one extra page has been added after the first one. */
  hasLoadedMore: boolean;
  errorMessage: string | null;
  loadMore: () => void;
  sentinelRef: RefObject<HTMLDivElement | null>;
};

function mergeUniqueById<T extends { id: string }>(existing: T[], incoming: T[]): T[] {
  if (incoming.length === 0) return existing;
  const seen = new Set(existing.map((item) => item.id));
  const appended: T[] = [];
  for (const item of incoming) {
    if (seen.has(item.id)) continue;
    seen.add(item.id);
    appended.push(item);
  }
  return appended.length === 0 ? existing : [...existing, ...appended];
}

/**
 * Accessible cursor/page progressive loading for discovery lists.
 *
 * - Baseline: explicit Load more (keyboard / AT / failure / reduced-data).
 * - Enhancement: IntersectionObserver edge-trigger (one fetch per enter).
 * - Guards: abort + request generation, id dedupe, cursor-loop detection.
 */
export function useProgressiveLoad<T extends { id: string }>(
  options: ProgressiveLoadOptions<T>,
): ProgressiveLoadResult<T> {
  const {
    initialItems,
    initialCursor,
    resetKey,
    fetchPage,
    enableIntersectionObserver = true,
    preferButtonOnly = false,
    maxAutoLoads = DEFAULT_MAX_AUTO_LOADS,
    restore = true,
  } = options;

  const prefersReducedData = usePrefersReducedData();

  const [items, setItems] = useState(initialItems);
  const [cursor, setCursor] = useState<string | null>(initialCursor);
  const [status, setStatus] = useState<ProgressiveLoadStatus>(initialCursor ? "ready" : "complete");
  const [lastAppendedCount, setLastAppendedCount] = useState(0);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [hasLoadedMore, setHasLoadedMore] = useState(false);

  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const requestIdRef = useRef(0);
  const cursorRef = useRef(cursor);
  const statusRef = useRef(status);
  const seenCursorsRef = useRef<Set<string>>(new Set());
  const fetchPageRef = useRef(fetchPage);
  /** Re-arm IO only after the sentinel leaves the viewport (no idle loops). */
  const ioArmedRef = useRef(true);
  const autoLoadsRef = useRef(0);
  const pendingScrollRef = useRef<{ y: number; items: T[] } | null>(null);
  const restoringRef = useRef(false);
  // Pending "scroll again" timers of a restore; cancelled when the list goes away.
  const restoreTimersRef = useRef<{ frame: number | null; timeout: number | null }>({
    frame: null,
    timeout: null,
  });
  const cancelRestoreTimers = () => {
    const timers = restoreTimersRef.current;
    if (timers.frame !== null) window.cancelAnimationFrame(timers.frame);
    if (timers.timeout !== null) window.clearTimeout(timers.timeout);
    timers.frame = null;
    timers.timeout = null;
  };
  const entryIdRef = useRef<string | null>(null);
  const placeSavedRef = useRef(false);
  const itemsRef = useRef(items);
  const resetKeyRef = useRef(resetKey);

  cursorRef.current = cursor;
  statusRef.current = status;
  fetchPageRef.current = fetchPage;
  itemsRef.current = items;
  resetKeyRef.current = resetKey;

  // Reset when filters / sort / query / locale change (new SSR page props).
  useLayoutEffect(() => {
    cancelRestoreTimers();
    abortRef.current?.abort();
    abortRef.current = null;
    requestIdRef.current += 1;
    seenCursorsRef.current = new Set();
    ioArmedRef.current = true;
    autoLoadsRef.current = 0;
    placeSavedRef.current = false;
    restoringRef.current = false;
    pendingScrollRef.current = null;

    // Back button: bring the loaded pages and the scroll position back.
    if (restore) discardPlaceIfReloaded();
    // Writes below only count while the shopper is still on this history entry.
    entryIdRef.current = restore ? ensureEntryId() : null;
    const restored = restore ? readSnapshot<T>(resetKey) : null;
    if (restored && restored.snapshot.items.length > initialItems.length) {
      const fresh = new Map(initialItems.map((item) => [item.id, item]));
      const restoredItems = restored.snapshot.items.map((item) => fresh.get(item.id) ?? item);
      setItems(restoredItems);
      setCursor(restored.snapshot.cursor);
      setStatus(restored.snapshot.cursor ? "ready" : "complete");
      setHasLoadedMore(true);
      // Restored lists wait for a deliberate press rather than loading again.
      autoLoadsRef.current = maxAutoLoads;
      pendingScrollRef.current = { y: restored.scrollY, items: restoredItems };
      restoringRef.current = true;
      placeSavedRef.current = true;
    } else {
      setItems(initialItems);
      setCursor(initialCursor);
      setStatus(initialCursor ? "ready" : "complete");
      setHasLoadedMore(false);
    }
    setLastAppendedCount(0);
    setErrorMessage(null);
  }, [resetKey, initialItems, initialCursor]);

  // Scroll only once the restored items are in the page, so the height is right.
  useLayoutEffect(() => {
    const pending = pendingScrollRef.current;
    if (!pending || items !== pending.items) return;
    pendingScrollRef.current = null;
    const { y } = pending;
    if (y <= 0) {
      restoringRef.current = false;
      return;
    }
    window.scrollTo(0, y);
    // The router or browser may scroll after us; apply again on the next frames.
    cancelRestoreTimers();
    restoreTimersRef.current.frame = window.requestAnimationFrame(() => {
      restoreTimersRef.current.frame = null;
      window.scrollTo(0, y);
    });
    restoreTimersRef.current.timeout = window.setTimeout(() => {
      restoreTimersRef.current.timeout = null;
      window.scrollTo(0, y);
      restoringRef.current = false;
    }, 150);
  }, [items]);

  // Leaving the list must not leave a timer that scrolls the next page the shopper opens.
  useEffect(() => cancelRestoreTimers, []);

  useEffect(() => {
    if (!restore) return;
    let timer: number | null = null;
    const onScroll = () => {
      if (timer !== null) return;
      timer = window.setTimeout(() => {
        timer = null;
        if (restoringRef.current || pendingScrollRef.current) return;
        // Only a list that has a saved place needs its scroll kept.
        const id = entryIdRef.current;
        if (!id || !placeSavedRef.current) return;
        const y = window.scrollY;
        void loadSaver().then((saver) => saver?.saveScroll(id, y));
      }, 200);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [restore]);

  const persistPlace = (list: T[], nextCursor: string | null) => {
    const id = entryIdRef.current;
    if (!id) return;
    placeSavedRef.current = true;
    const snapshot = { resetKey: resetKeyRef.current, items: list, cursor: nextCursor };
    const y = window.scrollY;
    void loadSaver().then((saver) => {
      saver?.saveSnapshot(id, snapshot);
      saver?.saveScroll(id, y);
    });
  };
  const persistPlaceRef = useRef(persistPlace);
  persistPlaceRef.current = persistPlace;

  const loadMore = useCallback(() => {
    const next = cursorRef.current;
    if (!next) return;
    if (statusRef.current === "loading") return;
    if (restore) void loadSaver();
    if (seenCursorsRef.current.has(next)) {
      // Cursor loop — stop rather than re-fetch the same page forever.
      setCursor(null);
      setStatus("complete");
      return;
    }

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const requestId = ++requestIdRef.current;
    seenCursorsRef.current.add(next);

    setStatus("loading");
    setErrorMessage(null);

    void fetchPageRef
      .current(next, controller.signal)
      .then((page) => {
        if (requestId !== requestIdRef.current) return;
        if (controller.signal.aborted) return;

        const merged = mergeUniqueById(itemsRef.current, page.items);
        setLastAppendedCount(Math.max(0, merged.length - itemsRef.current.length));
        setItems(merged);
        setHasLoadedMore(true);

        const nextCursor = page.nextCursor;
        if (nextCursor && (nextCursor === next || seenCursorsRef.current.has(nextCursor))) {
          setCursor(null);
          setStatus("complete");
          if (restore) persistPlaceRef.current(merged, null);
          return;
        }

        setCursor(nextCursor);
        setStatus(nextCursor ? "ready" : "complete");
        if (restore) persistPlaceRef.current(merged, nextCursor);
      })
      .catch((err: unknown) => {
        if (requestId !== requestIdRef.current) return;
        if (controller.signal.aborted) return;
        // Allow retry of the same cursor after failure.
        seenCursorsRef.current.delete(next);
        const message = err instanceof Error ? err.message : "Failed to load more results";
        setErrorMessage(message);
        setStatus("error");
        setLastAppendedCount(0);
      });
  }, []);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!enableIntersectionObserver || preferButtonOnly) return;
    if (typeof IntersectionObserver === "undefined") return;
    if (prefersReducedData) return;
    if (status !== "ready" || !cursor) return;
    if (autoLoadsRef.current >= maxAutoLoads) return;

    const node = sentinelRef.current;
    if (!node) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (!entry) return;
        if (!entry.isIntersecting) {
          ioArmedRef.current = true;
          return;
        }
        if (!ioArmedRef.current) return;
        if (statusRef.current !== "ready" || !cursorRef.current) return;
        if (autoLoadsRef.current >= maxAutoLoads) return;
        autoLoadsRef.current += 1;
        ioArmedRef.current = false;
        loadMore();
      },
      { root: null, rootMargin: "200px 0px", threshold: 0 },
    );

    observer.observe(node);
    return () => observer.disconnect();
  }, [
    enableIntersectionObserver,
    preferButtonOnly,
    prefersReducedData,
    maxAutoLoads,
    status,
    cursor,
    loadMore,
  ]);

  return {
    items,
    status,
    hasMore: Boolean(cursor) && status !== "complete",
    lastAppendedCount,
    hasLoadedMore,
    errorMessage,
    loadMore,
    sentinelRef,
  };
}
