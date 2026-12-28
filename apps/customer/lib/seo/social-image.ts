/**
 * Default social share image for pages that do not supply their own.
 *
 * Points at the locale's OpenGraph route (`app/[locale]/(shop)/opengraph-image/route.tsx`,
 * 1200x630). Without this, pages that set their own `openGraph` object, or that
 * have none, shared to WhatsApp, Facebook and X with no preview image.
 */
export const SOCIAL_IMAGE_WIDTH = 1200;
export const SOCIAL_IMAGE_HEIGHT = 630;

export function defaultSocialImages(locale: string) {
  return [
    {
      url: `/${locale}/opengraph-image?type=home`,
      width: SOCIAL_IMAGE_WIDTH,
      height: SOCIAL_IMAGE_HEIGHT,
      alt: "Convergeo",
    },
  ];
}
