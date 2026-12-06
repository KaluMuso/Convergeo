/**
 * Run `task` once the page has finished loading AND the main thread is idle.
 *
 * Used for non-critical bootstrap work (error reporting SDK) so its parse/eval cost does
 * not land inside the hydration window and inflate Total Blocking Time. Returns a
 * cancel function for effect cleanup.
 */
type IdleWindow = Window & {
  requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
  cancelIdleCallback?: (id: number) => void;
};

export function runWhenIdle(task: () => void, timeoutMs = 4000): () => void {
  const w = window as IdleWindow;
  let cancelled = false;
  let idle: number | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const schedule = () => {
    if (cancelled) return;
    if (typeof w.requestIdleCallback === "function") {
      idle = w.requestIdleCallback(
        () => {
          if (!cancelled) task();
        },
        { timeout: timeoutMs },
      );
    } else {
      timer = setTimeout(() => {
        if (!cancelled) task();
      }, 1500);
    }
  };

  if (document.readyState === "complete") {
    schedule();
  } else {
    w.addEventListener("load", schedule, { once: true });
  }

  return () => {
    cancelled = true;
    w.removeEventListener("load", schedule);
    if (idle !== undefined) w.cancelIdleCallback?.(idle);
    if (timer !== undefined) clearTimeout(timer);
  };
}
