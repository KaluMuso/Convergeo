/**
 * Solid black site chrome (header, bottom bar, sidebars). No blur, no
 * translucency, same in light and dark themes. Pair with `.v-chrome*` in
 * styles/base.css. Glass (`glassClass`) is only for buttons over photos and
 * overlays; never use it for chrome.
 */
export type ChromePlacement = "top" | "bottom" | "side" | "sheet";

export function chromeClass(
  placement: ChromePlacement = "top",
  options: { mobileOnly?: boolean } = {},
): string {
  const base = placement === "sheet" ? "v-chrome" : `v-chrome v-chrome--${placement}`;
  // mobileOnly: solid chrome below lg, plain page theme from lg up.
  return options.mobileOnly ? `${base} v-chrome--lg-off` : base;
}
