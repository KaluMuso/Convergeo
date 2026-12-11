import { VerticalShell } from "@vergeo/ui/src/vertical-shell";

import type { ReactNode } from "react";

/**
 * Pure black page chrome when storefront `vertical_shell_v2` is on.
 * Token overrides stay on this subtree so `bg-bg` / `text-text` flip with the flag.
 * Glass cards keep the root surface mix and sit on top of the black ground.
 */
export const SUPPLIES_BLACK_CHROME_CLASS =
  "bg-bg text-text -mx-3 md:-mx-5 lg:-mx-6 [--bg:#000000] [--bg-2:#050505] [--text:#fafafa] [--text-2:#d4d4d8] [--text-3:#a1a1aa] [--display-ink:#ffffff] [--border:rgba(255,255,255,0.16)] [--price:#fafafa]";

export function suppliesBlackChromeClass(verticalShellV2: boolean): string {
  return verticalShellV2 ? SUPPLIES_BLACK_CHROME_CLASS : "";
}

export function SuppliesChrome({
  verticalShellV2,
  children,
}: {
  verticalShellV2: boolean;
  children: ReactNode;
}) {
  return (
    <div
      data-testid="supplies-chrome"
      data-chrome={verticalShellV2 ? "black" : "default"}
      className={[
        "animate-page-in motion-reduce:animate-none",
        suppliesBlackChromeClass(verticalShellV2),
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <VerticalShell>{children}</VerticalShell>
    </div>
  );
}
