import { useEffect } from "react";

/**
 * A browser keeps the camera rule of the page it first loaded. Arriving here from
 * another page of the app, such as sign-in, keeps that page's rule, and it refuses
 * the camera. When this address is not the one the browser loaded, load it.
 */
export function useOwnPageLoad(): void {
  useEffect(() => {
    const [loaded] = performance.getEntriesByType("navigation");
    if (!loaded || !navigator.onLine) {
      return;
    }
    if (new URL(loaded.name, window.location.href).pathname !== window.location.pathname) {
      window.location.reload();
    }
  }, []);
}
