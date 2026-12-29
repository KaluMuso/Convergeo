export const OG_IMAGE_DEFAULT_NAME = "Convergeo";
/** Keeps long share titles readable on the 1200px card. */
export const OG_IMAGE_NAME_MAX_LENGTH = 120;
export const OG_IMAGE_PRICE_MAX_LENGTH = 40;

export type NormalizedOgImageParams = {
  displayName: string;
  displayPrice: string | null;
};

export function normalizeOgImageParams(raw: {
  name?: string | null;
  price?: string | null;
}): NormalizedOgImageParams {
  const nameTrimmed = raw.name?.trim() ?? "";
  const priceTrimmed = raw.price?.trim() ?? "";

  const displayName = (nameTrimmed.length > 0 ? nameTrimmed : OG_IMAGE_DEFAULT_NAME).slice(
    0,
    OG_IMAGE_NAME_MAX_LENGTH,
  );

  const displayPrice =
    priceTrimmed.length > 0 ? priceTrimmed.slice(0, OG_IMAGE_PRICE_MAX_LENGTH) : null;

  return { displayName, displayPrice };
}
