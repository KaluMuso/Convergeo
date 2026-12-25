import { LcBadgeCheck, LcShield } from "@vergeo/ui/src/lucide-icons";

export type VendorVerifyBadgeLabels = {
  verified: string;
  unverified: string;
  verifiedDescription: string;
  unverifiedDescription: string;
};

type VendorVerifyBadgeProps = {
  verified: boolean;
  labels: VendorVerifyBadgeLabels;
};

export function VendorVerifyBadge({ verified, labels }: VendorVerifyBadgeProps) {
  const status = verified ? "verified" : "unverified";
  const title = verified ? labels.verified : labels.unverified;
  const description = verified ? labels.verifiedDescription : labels.unverifiedDescription;
  const Icon = verified ? LcBadgeCheck : LcShield;

  return (
    <div
      data-testid="vendor-verify-badge"
      data-status={status}
      className={[
        "flex gap-3 rounded-lg border p-4 motion-safe:transition-colors motion-safe:duration-fast motion-safe:ease-std",
        verified ? "border-success/50 bg-success/10" : "border-border bg-surface-2",
      ].join(" ")}
      role="status"
      aria-label={`${title}. ${description}`}
    >
      <span
        className={[
          "inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full border",
          verified
            ? "border-success/60 bg-surface text-success"
            : "border-border bg-surface text-text-2",
        ].join(" ")}
        aria-hidden
      >
        <Icon className="h-6 w-6" strokeWidth={2.25} />
      </span>
      <div className="min-w-0 space-y-1">
        <p className="font-semibold text-text">{title}</p>
        <p className="text-sm leading-relaxed text-text-2">{description}</p>
      </div>
    </div>
  );
}
