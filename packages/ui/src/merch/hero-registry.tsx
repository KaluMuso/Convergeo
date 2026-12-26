import type { ComponentType } from "react";

import { HeroCarousel } from "./hero-carousel";
import { HeroDefault } from "./hero-default";
import { HeroEditorialLight } from "./hero-editorial-light";
import { HeroGradientDark } from "./hero-gradient-dark";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type HeroVariantComponent = ComponentType<any>;

// The homepage builds its own carousel from ad placements. A merch slot has no slides or
// button labels to give one, so a slot saved as "carousel" shows the default hero.
const HERO_VARIANTS: Record<string, HeroVariantComponent> = {
  "editorial-light": HeroEditorialLight,
  "gradient-dark": HeroGradientDark,
};

export function resolveHeroVariant(variantKey: string): HeroVariantComponent {
  return HERO_VARIANTS[variantKey] ?? HeroDefault;
}

export { HeroCarousel, HeroDefault, HeroEditorialLight, HeroGradientDark };
export type { HeroCarouselLabels, HeroCarouselProps, HeroCarouselSlide } from "./hero-carousel";
