"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";

const PwaShopPrompts = dynamic(() => import("./install-prompt").then((mod) => mod.PwaShopPrompts), {
  ssr: false,
});

type LazyInstallPromptProps = {
  installEnabled: boolean;
};

/** Defer PWA listeners until idle so first-load JS stays within perf budgets. */
export function LazyInstallPrompt({ installEnabled }: LazyInstallPromptProps) {
  const [idleReady, setIdleReady] = useState(false);

  useEffect(() => {
    const markReady = () => setIdleReady(true);
    if (typeof window.requestIdleCallback === "function") {
      const id = window.requestIdleCallback(markReady, { timeout: 4000 });
      return () => window.cancelIdleCallback(id);
    }
    const timer = window.setTimeout(markReady, 1);
    return () => window.clearTimeout(timer);
  }, []);

  if (!idleReady) {
    return null;
  }

  return <PwaShopPrompts installEnabled={installEnabled} />;
}
