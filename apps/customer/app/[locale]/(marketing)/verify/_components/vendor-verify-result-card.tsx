import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import Link from "next/link";

import {
  formatJoinedDate,
  kycLevelKey,
  logoBackgroundImageStyle,
  normalizePublicLogoUrl,
  type PublicVendorTrust,
} from "../_lib/public-vendor-trust";

import { VendorVerifyBadge, type VendorVerifyBadgeLabels } from "./vendor-verify-badge";

function isCloudinaryPublicId(value: string): boolean {
  return !value.startsWith("http://") && !value.startsWith("https://");
}

function VendorLogoMark({ logoUrl, fallbackLetter }: { logoUrl: string; fallbackLetter: string }) {
  const safe = normalizePublicLogoUrl(logoUrl);
  if (!safe) {
    return null;
  }
  if (isCloudinaryPublicId(safe)) {
    return (
      // The image box is always 100% wide, so this wrapper sets its size.
      <div className="size-14 shrink-0 overflow-hidden rounded-lg border border-border">
        <CloudinaryImageStatic publicId={safe} alt="" width={56} ratio="1/1" />
      </div>
    );
  }
  const bgStyle = logoBackgroundImageStyle(safe);
  if (!bgStyle) {
    return null;
  }
  return (
    <div
      className="h-14 w-14 shrink-0 rounded-lg border border-border bg-cover bg-center"
      style={bgStyle}
      role="img"
      aria-label={fallbackLetter}
    />
  );
}

export type VendorVerifyResultLabels = VendorVerifyBadgeLabels & {
  shopName: string;
  joined: string;
  kycLevel: string;
  kycLevels: Record<"none" | "tier1" | "tier2" | "tier3", string>;
  viewShop: string;
};

type VendorVerifyResultCardProps = {
  locale: string;
  vendor: PublicVendorTrust;
  labels: VendorVerifyResultLabels;
};

export function VendorVerifyResultCard({ locale, vendor, labels }: VendorVerifyResultCardProps) {
  const joined = formatJoinedDate(vendor.joinedAt, locale);
  const kycKey = kycLevelKey(vendor.kycTier);
  const kycLabel = labels.kycLevels[kycKey];
  const logoMark = vendor.logoUrl ? (
    <VendorLogoMark logoUrl={vendor.logoUrl} fallbackLetter={vendor.displayName} />
  ) : null;

  return (
    <article
      data-testid="vendor-verify-result"
      className="space-y-4 rounded-xl border border-border bg-surface p-4 shadow-sm sm:p-6"
    >
      <div className="flex items-start gap-3">
        {logoMark ?? (
          <div
            className="flex h-14 w-14 shrink-0 items-center justify-center rounded-lg border border-border bg-surface-2 text-lg font-semibold text-text-2"
            aria-hidden
          >
            {vendor.displayName.slice(0, 1).toUpperCase()}
          </div>
        )}
        <div className="min-w-0 space-y-1">
          <h2 className="truncate font-display text-h3 text-display-ink">{vendor.displayName}</h2>
          <p className="text-sm text-text-2">
            <span className="sr-only">{labels.shopName}: </span>
            <span className="font-mono text-text">@{vendor.slug}</span>
          </p>
        </div>
      </div>

      <VendorVerifyBadge verified={vendor.verified} labels={labels} />

      <dl className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-lg border border-border bg-surface-2/80 p-3">
          <dt className="text-micro font-semibold uppercase tracking-wide text-text-3">
            {labels.kycLevel}
          </dt>
          <dd className="mt-1 text-sm font-medium text-text">{kycLabel}</dd>
        </div>
        <div className="rounded-lg border border-border bg-surface-2/80 p-3">
          <dt className="text-micro font-semibold uppercase tracking-wide text-text-3">
            {labels.joined}
          </dt>
          <dd className="mt-1 text-sm font-medium text-text">{joined ?? "—"}</dd>
        </div>
      </dl>

      <Link
        href={`/${locale}/v/${encodeURIComponent(vendor.slug)}`}
        className="inline-flex min-h-11 items-center text-sm font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-bg"
      >
        {labels.viewShop}
      </Link>
    </article>
  );
}
