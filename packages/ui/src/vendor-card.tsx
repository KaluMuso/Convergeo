import { CornerRibbon } from "./corner-ribbon";

import type { TrustLevel, VendorTier } from "./corner-ribbon";
import type { ReactNode } from "react";

export type VendorStat = {
  label: string;
  value: string;
};

export type VendorCardProps = {
  as?: "article" | "div";
  name: string;
  categoryLabel: string;
  locationLabel: string;
  cover?: ReactNode;
  avatar?: ReactNode;
  /** The avatar draws its own frame (e.g. `VendorLogo`); skip the fixed circle clip. */
  avatarBare?: boolean;
  trust?: TrustLevel;
  trustLabel?: string;
  tier?: VendorTier;
  tierLabel?: string;
  stats: VendorStat[];
  ctaLabel: string;
  onCtaClick?: () => void;
  skeleton?: boolean;
  className?: string;
  /**
   * Compact shop card: logo centred on the cover, name with its verified badge, then area and
   * product count on one line and a single button. No stats block or divider.
   */
  compact?: boolean;
  /** Compact only: already pluralised, e.g. "1 product". */
  productCountLabel?: string;
  /** Compact only: small extra pill after the name (for example a founding shop). */
  extraBadge?: string;
};

const cardBaseStyle: React.CSSProperties = {
  background:
    "linear-gradient(145deg, color-mix(in srgb, var(--surface) 97%, var(--primary-tint)), var(--surface) 48%)",
  borderRadius: "var(--r-lg)",
  border: "1px solid var(--border)",
  overflow: "hidden",
  display: "flex",
  flexDirection: "column",
  minWidth: 0,
  position: "relative",
};

const shimmerBlock: React.CSSProperties = {
  background: "linear-gradient(90deg, var(--bg-2) 25%, var(--border) 50%, var(--bg-2) 75%)",
  backgroundSize: "200% 100%",
  animation: "shimmer 1.4s ease-in-out infinite",
};

function mergeClasses(...classes: Array<string | false | undefined>): string {
  return classes.filter(Boolean).join(" ");
}

function VendorCardSkeleton({ className }: { className?: string }) {
  return (
    <article
      className={mergeClasses("v-card v-card--static", className)}
      data-testid="vendor-card-skeleton"
      aria-busy="true"
      style={cardBaseStyle}
    >
      <div style={{ ...shimmerBlock, height: 96, width: "100%" }} />
      <div
        style={{
          padding: "var(--sp-3)",
          display: "flex",
          flexDirection: "column",
          gap: "var(--sp-2)",
        }}
      >
        <div style={{ ...shimmerBlock, height: 20, width: "70%", borderRadius: "var(--r-sm)" }} />
        <div style={{ ...shimmerBlock, height: 14, width: "50%", borderRadius: "var(--r-sm)" }} />
      </div>
    </article>
  );
}

export function VendorCard({
  as: Component = "article",
  name,
  categoryLabel,
  locationLabel,
  cover,
  avatar,
  avatarBare = false,
  trust,
  trustLabel,
  tier,
  tierLabel,
  stats,
  ctaLabel,
  onCtaClick,
  skeleton = false,
  className,
  compact = false,
  productCountLabel,
  extraBadge,
}: VendorCardProps) {
  if (skeleton) {
    return <VendorCardSkeleton className={className} />;
  }

  if (compact) {
    const showTrust = Boolean(trust && trustLabel && trust !== "self_listed");
    return (
      <Component
        className={mergeClasses("v-card", className)}
        data-testid="vendor-card"
        data-compact="true"
        style={cardBaseStyle}
      >
        <div
          className="v-card__media"
          style={{ position: "relative", height: 88, overflow: "visible" }}
        >
          <div
            className="v-cover-fallback"
            style={{ position: "absolute", inset: 0, overflow: "hidden" }}
          >
            {cover}
          </div>
          {avatar ? (
            <div
              data-testid="vendor-card-logo"
              style={{
                position: "absolute",
                bottom: -28,
                left: "50%",
                transform: "translateX(-50%)",
                zIndex: 1,
              }}
            >
              {avatar}
            </div>
          ) : null}
        </div>
        <div
          style={{
            padding: "var(--sp-3)",
            paddingTop: avatar ? "calc(var(--sp-3) + 28px)" : "var(--sp-3)",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            textAlign: "center",
            gap: "var(--sp-1)",
            minWidth: 0,
          }}
        >
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "center",
              columnGap: "var(--sp-2)",
              rowGap: "var(--sp-1)",
              maxWidth: "100%",
              minWidth: 0,
            }}
          >
            <h3
              style={{
                margin: 0,
                fontSize: "var(--fs-h3)",
                fontWeight: 600,
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
                minWidth: 0,
                maxWidth: "100%",
              }}
            >
              {name}
            </h3>
            {showTrust ? (
              <span
                data-testid="vendor-card-trust"
                data-trust={trust}
                style={{
                  flexShrink: 0,
                  padding: "2px 8px",
                  borderRadius: "var(--r-pill)",
                  fontSize: "var(--fs-micro)",
                  fontWeight: 600,
                  color: "var(--text)",
                  background: "var(--primary-tint)",
                  border: "1px solid var(--border)",
                }}
              >
                {trustLabel}
              </span>
            ) : null}
            {extraBadge ? (
              <span
                style={{
                  flexShrink: 0,
                  padding: "2px 8px",
                  borderRadius: "var(--r-pill)",
                  fontSize: "var(--fs-micro)",
                  fontWeight: 600,
                  color: "var(--accent-deep)",
                  background: "var(--accent-tint)",
                }}
              >
                {extraBadge}
              </span>
            ) : null}
          </div>
          <p
            data-testid="vendor-card-meta"
            style={{
              margin: 0,
              maxWidth: "100%",
              display: "flex",
              alignItems: "baseline",
              justifyContent: "center",
              gap: "var(--sp-1)",
              fontSize: "var(--fs-sm)",
              color: "var(--text-2)",
              minWidth: 0,
            }}
          >
            {locationLabel ? (
              <span
                style={{
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                  minWidth: 0,
                }}
              >
                {locationLabel}
              </span>
            ) : null}
            {locationLabel && productCountLabel ? <span aria-hidden="true">·</span> : null}
            {productCountLabel ? (
              <span data-testid="vendor-card-count" style={{ flexShrink: 0, whiteSpace: "nowrap" }}>
                {productCountLabel}
              </span>
            ) : null}
          </p>
          {onCtaClick ? (
            <button
              type="button"
              className="v-card__action v-card__action--primary"
              onClick={onCtaClick}
              data-testid="vendor-card-cta"
              style={{
                minHeight: 44,
                width: "100%",
                marginTop: "var(--sp-2)",
                borderRadius: "var(--r)",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {ctaLabel}
            </button>
          ) : (
            <span
              data-testid="vendor-card-cta-label"
              style={{
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                boxSizing: "border-box",
                minHeight: 44,
                width: "100%",
                marginTop: "var(--sp-2)",
                borderRadius: "var(--r-pill)",
                border: "1px solid var(--primary)",
                background: "var(--primary-tint)",
                fontSize: "var(--fs-sm)",
                fontWeight: 600,
                color: "var(--primary-deep)",
              }}
            >
              {ctaLabel}
            </span>
          )}
        </div>
      </Component>
    );
  }

  return (
    <Component
      className={mergeClasses("v-card", className)}
      data-testid="vendor-card"
      style={cardBaseStyle}
    >
      <div
        className="v-card__media"
        style={{
          position: "relative",
          height: 104,
          // Visible so the overlapping avatar is never clipped; the cover clips itself below.
          overflow: "visible",
        }}
      >
        <div
          className="v-cover-fallback"
          style={{
            position: "absolute",
            inset: 0,
            overflow: "hidden",
          }}
        >
          {cover}
        </div>
        {avatar ? (
          <div
            style={
              avatarBare
                ? { position: "absolute", bottom: -24, left: "var(--sp-3)", zIndex: 1 }
                : {
                    position: "absolute",
                    bottom: -24,
                    left: "var(--sp-3)",
                    zIndex: 1,
                    width: 56,
                    height: 56,
                    borderRadius: "50%",
                    border: "3px solid var(--surface)",
                    overflow: "hidden",
                    backgroundColor: "var(--bg-2)",
                  }
            }
          >
            {avatar}
          </div>
        ) : null}
      </div>
      <div
        style={{
          padding: "var(--sp-3)",
          paddingTop: avatar ? "var(--sp-8)" : "var(--sp-3)",
          display: "flex",
          flexDirection: "column",
          gap: "var(--sp-2)",
          minWidth: 0,
        }}
      >
        <h3
          style={{
            margin: 0,
            fontSize: "var(--fs-h3)",
            fontWeight: 600,
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {name}
        </h3>
        <p style={{ margin: 0, fontSize: "var(--fs-sm)", color: "var(--text-2)" }}>
          {categoryLabel}
        </p>
        <p
          style={{
            margin: 0,
            fontSize: "var(--fs-sm)",
            color: "var(--text-3)",
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {locationLabel}
        </p>
        {(trust && trustLabel) || (tier && tierLabel) ? (
          <CornerRibbon trust={trust} trustLabel={trustLabel} tier={tier} tierLabel={tierLabel} />
        ) : null}
        <div
          data-testid="vendor-stats"
          style={{
            display: "grid",
            gridTemplateColumns: `repeat(${Math.min(stats.length, 3)}, minmax(0, 1fr))`,
            gap: "var(--sp-2)",
            marginTop: "var(--sp-1)",
            paddingTop: "var(--sp-3)",
            borderTop: "1px solid color-mix(in srgb, var(--border) 76%, transparent)",
          }}
        >
          {stats.map((stat) => (
            <div key={stat.label} style={{ minWidth: 0, textAlign: "center" }}>
              <div
                style={{ fontSize: "var(--fs-h3)", fontWeight: 700, color: "var(--display-ink)" }}
              >
                {stat.value}
              </div>
              <div
                style={{
                  fontSize: "var(--fs-micro)",
                  color: "var(--text-3)",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                {stat.label}
              </div>
            </div>
          ))}
        </div>
        {onCtaClick ? (
          <button
            type="button"
            className="v-card__action v-card__action--primary"
            onClick={onCtaClick}
            data-testid="vendor-card-cta"
            style={{
              minHeight: 44,
              marginTop: "var(--sp-2)",
              borderRadius: "var(--r)",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            {ctaLabel}
          </button>
        ) : (
          <span style={{ fontSize: "var(--fs-sm)", fontWeight: 600, color: "var(--primary)" }}>
            {ctaLabel}
          </span>
        )}
      </div>
    </Component>
  );
}
