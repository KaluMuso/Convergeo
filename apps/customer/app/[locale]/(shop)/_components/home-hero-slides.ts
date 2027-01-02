/**
 * Curated fallback hero slides for the default (no-campaign) home carousel.
 * Slide 1 is the brand illustration; category slides use `categories/2026-12/*`
 * on Cloudinary (see `docs/ops/category-photos-2026-12.md`). `alwaysShown`
 * slides keep the illustration when they carry no category photo.
 */
export type HomeHeroSlideDef = {
  key: string;
  /** Cloudinary public id; omitted for the brand illustration slide. */
  publicId?: string;
  /**
   * Representative category slug for stock gating. Omitted on the brand slide.
   * Hidden when GET /categories marks the slug (or its subtree) as `has_listings: false`.
   */
  categorySlug?: string;
  titleKey: string;
  subtitleKey?: string;
  /** Slide 1 carries brand wordmark + primary CTAs. */
  primary?: boolean;
  /**
   * Slides that are always true (no stock signal needed) and never dropped. They keep the
   * carousel at three or more slides even when most category slides are hidden.
   */
  alwaysShown?: boolean;
  /** Locale-relative path (no locale prefix) for the single slide button. */
  ctaPath?: string;
  /** catalog message key for the slide button label. */
  ctaLabelKey?: string;
};

export const HOME_HERO_FALLBACK_SLIDES: HomeHeroSlideDef[] = [
  {
    key: "marketplace",
    titleKey: "home.hero.fallbackTitle",
    subtitleKey: "home.hero.fallbackSubtitle",
    primary: true,
  },
  {
    key: "fashion",
    categorySlug: "chitenge-fabric",
    publicId: "categories/2026-12/chitenge-fabric",
    titleKey: "home.hero.slides.fashion.title",
    subtitleKey: "home.hero.slides.fashion.subtitle",
  },
  {
    key: "tech",
    categorySlug: "laptops-computers",
    publicId: "categories/2026-12/laptops-computers",
    titleKey: "home.hero.slides.tech.title",
    subtitleKey: "home.hero.slides.tech.subtitle",
  },
  {
    key: "power",
    categorySlug: "solar-power",
    publicId: "categories/2026-12/solar-power",
    titleKey: "home.hero.slides.power.title",
    subtitleKey: "home.hero.slides.power.subtitle",
  },
  {
    key: "essentials",
    categorySlug: "kitchenware",
    publicId: "categories/2026-12/kitchenware",
    titleKey: "home.hero.slides.essentials.title",
    subtitleKey: "home.hero.slides.essentials.subtitle",
  },
  {
    key: "office",
    categorySlug: "office-stationery",
    // publicId: "categories/2026-12/paper-notebooks",
    titleKey: "home.hero.slides.office.title",
    subtitleKey: "home.hero.slides.office.subtitle",
    ctaPath: "/c/office-stationery",
    ctaLabelKey: "home.hero.slides.office.cta",
  },
  {
    key: "protection",
    alwaysShown: true,
    titleKey: "home.hero.slides.protection.title",
    subtitleKey: "home.hero.slides.protection.subtitle",
    ctaPath: "/help",
    ctaLabelKey: "home.hero.slides.protection.cta",
  },
  {
    key: "sell",
    alwaysShown: true,
    titleKey: "home.hero.slides.sell.title",
    subtitleKey: "home.hero.slides.sell.subtitle",
    ctaPath: "/sell",
    ctaLabelKey: "home.hero.slides.sell.cta",
  },
];
