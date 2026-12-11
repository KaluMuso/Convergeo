/**
 * Solid app chrome (header, bottom bar, sidebars). Opaque black surfaces with no
 * backdrop blur — distinct from {@link glassClass} which stays for floats over media.
 */
export type ChromeVariant = "bar" | "bar-bottom" | "sidebar";

export function chromeClass(variant: ChromeVariant = "bar"): string {
  switch (variant) {
    case "bar-bottom":
      return "v-chrome v-chrome--bar v-chrome--bar-bottom";
    case "sidebar":
      return "v-chrome v-chrome--sidebar";
    default:
      return "v-chrome v-chrome--bar";
  }
}
