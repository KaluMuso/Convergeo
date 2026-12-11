const DEV_VENDOR_APP_URL = "http://localhost:3001";

function normaliseVendorAppUrl(raw: string | undefined): string | null {
  if (!raw?.trim()) {
    return null;
  }
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    return raw.trim().replace(/\/+$/, "");
  } catch {
    return null;
  }
}

function vendorAppOrigin(): string | null {
  const configured = normaliseVendorAppUrl(process.env.NEXT_PUBLIC_VENDOR_APP_URL);
  if (configured) {
    return configured;
  }
  if (process.env.NODE_ENV === "development") {
    return DEV_VENDOR_APP_URL;
  }
  return null;
}

/** Link for admins to open the vendor’s draft listings (vendor must sign in). */
export function buildVendorDraftsHref(locale: string, vendorSlug: string): string | null {
  const origin = vendorAppOrigin();
  if (!origin) {
    return null;
  }
  const slug = vendorSlug.trim();
  if (!slug) {
    return null;
  }
  return `${origin}/${locale}/listings`;
}
