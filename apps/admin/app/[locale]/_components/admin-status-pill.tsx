export type AdminStatusTone = "neutral" | "success" | "warning" | "danger" | "info";

const toneClasses: Record<AdminStatusTone, string> = {
  neutral: "bg-bg-2 text-text-2",
  success: "bg-primary-tint text-success",
  warning: "bg-accent-tint text-accent-deep",
  danger: "bg-danger/10 text-danger",
  info: "bg-primary-tint text-primary",
};

/** Token-backed status chip for admin list rows (replaces ad-hoc rounded spans). */
export function AdminStatusPill({
  label,
  tone = "neutral",
  className,
}: {
  label: string;
  tone?: AdminStatusTone;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex min-h-7 items-center rounded-pill px-2.5 text-micro font-semibold uppercase leading-snug tracking-wide ${toneClasses[tone]}${className ? ` ${className}` : ""}`}
      data-testid="admin-status-pill"
      data-tone={tone}
    >
      {label}
    </span>
  );
}

export function adminStatusToneFromKey(status: string): AdminStatusTone {
  const key = status.trim().toLowerCase();
  if (
    key === "active" ||
    key === "approved" ||
    key === "live" ||
    key === "published" ||
    key === "completed"
  ) {
    return "success";
  }
  if (
    key === "pending" ||
    key === "pending_review" ||
    key === "draft" ||
    key === "paused" ||
    key === "scheduled" ||
    key === "info_requested"
  ) {
    return "warning";
  }
  if (
    key === "rejected" ||
    key === "suspended" ||
    key === "cancelled" ||
    key === "inactive" ||
    key === "archived" ||
    key === "ended"
  ) {
    return "danger";
  }
  return "neutral";
}
