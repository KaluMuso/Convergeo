"use client";

import dynamic from "next/dynamic";

const InstallPrompt = dynamic(() => import("./install-prompt"), { ssr: false });

/** Defer PWA install/update listeners off the shop first-load critical path. */
export function LazyInstallPrompt() {
  return <InstallPrompt />;
}
