import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { zmwDecimalToNgwee } from "../../listings/new/_lib/money";

import { isAppointmentCategory } from "./archetype";

import type { ServiceVertical } from "./services-client";

/** Service packages — vendor client + pure validation (docs/plan/service-packages.md). */

/** A service may carry at most this many ACTIVE packages (API: `package_limit_reached`). */
export const MAX_PACKAGES = 10;

export const PACKAGE_LIMITS = {
  nameMin: 2,
  nameMax: 40,
  descriptionMax: 300,
  deliveryMin: 1,
  deliveryMax: 90,
  revisionsMax: 10,
  includesMax: 8,
  includeItemMax: 120,
} as const;

export type ServicePackage = {
  id: string;
  /** Legacy Basic/Standard/Premium label on rows that predate the open list. */
  tier?: "basic" | "standard" | "premium" | null;
  sort_order?: number;
  name: string;
  description: string | null;
  /** Integer ngwee; null = request a quote. */
  price_ngwee: number | null;
  delivery_days: number;
  revisions: number | null;
  includes: string[];
  status: "active" | "archived";
  updated_at: string | null;
  attributes?: Record<string, unknown>;
};

export type PackagePayload = {
  name: string;
  description: string | null;
  price_ngwee: number | null;
  delivery_days: number;
  revisions: number | null;
  includes: string[];
  attributes: Record<string, unknown>;
};

/** What the form edits — strings, as typed. */
export type PackageDraft = {
  name: string;
  description: string;
  priceMode: "fixed" | "quote";
  price: string;
  deliveryDays: string;
  revisionsApplicable: boolean;
  revisions: string;
  includes: string;
  /** Appointment archetype — duration in minutes (step 5). */
  durationMin: string;
  menuGroup: string;
  priceIsFrom: boolean;
  homeVisit: boolean;
};

export type PackageField =
  "name" | "description" | "price" | "delivery" | "revisions" | "includes" | "duration";

export function emptyDraft(): PackageDraft {
  return {
    name: "",
    description: "",
    priceMode: "fixed",
    price: "",
    deliveryDays: "3",
    revisionsApplicable: true,
    revisions: "1",
    includes: "",
    durationMin: "30",
    menuGroup: "",
    priceIsFrom: false,
    homeVisit: false,
  };
}

function appointmentAttrsFromDraft(draft: PackageDraft): Record<string, unknown> {
  const duration = Number(draft.durationMin.trim());
  const attrs: Record<string, unknown> = {
    duration_min: duration,
    price_is_from: draft.priceIsFrom,
    home_visit: draft.homeVisit,
  };
  const group = draft.menuGroup.trim();
  if (group) {
    attrs.group = group;
  }
  return attrs;
}

function readAppointmentAttrs(
  attrs: Record<string, unknown> | undefined,
): Pick<PackageDraft, "durationMin" | "menuGroup" | "priceIsFrom" | "homeVisit"> {
  const durationRaw = attrs?.duration_min;
  const duration =
    typeof durationRaw === "number" && Number.isInteger(durationRaw) ? String(durationRaw) : "30";
  const group = typeof attrs?.group === "string" ? attrs.group : "";
  return {
    durationMin: duration,
    menuGroup: group,
    priceIsFrom: attrs?.price_is_from === true,
    homeVisit: attrs?.home_visit === true,
  };
}

export function draftFromPackage(
  pkg: ServicePackage,
  toZmw: (ngwee: number) => string,
): PackageDraft {
  return {
    name: pkg.name,
    description: pkg.description ?? "",
    priceMode: pkg.price_ngwee === null ? "quote" : "fixed",
    price: pkg.price_ngwee === null ? "" : toZmw(pkg.price_ngwee),
    deliveryDays: String(pkg.delivery_days),
    revisionsApplicable: pkg.revisions !== null,
    revisions: pkg.revisions === null ? "0" : String(pkg.revisions),
    includes: pkg.includes.join("\n"),
    ...readAppointmentAttrs(pkg.attributes),
  };
}

const WHOLE = /^\d+$/;

/**
 * Mirror of the API's checks, so the vendor sees which field is wrong before a
 * round trip. Money goes through `zmwDecimalToNgwee` (BigInt) — never a float.
 */
export function validateDraft(
  draft: PackageDraft,
  options?: { category?: ServiceVertical },
):
  | { ok: true; payload: PackagePayload }
  | { ok: false; errors: Partial<Record<PackageField, string>> } {
  const appointment = options?.category ? isAppointmentCategory(options.category) : false;
  const errors: Partial<Record<PackageField, string>> = {};
  const L = PACKAGE_LIMITS;

  const name = draft.name.trim();
  if (name.length < L.nameMin || name.length > L.nameMax) errors.name = "errors.name";

  const description = draft.description.trim();
  if (description.length > L.descriptionMax) errors.description = "errors.description";

  let price: number | null = null;
  if (draft.priceMode === "fixed") {
    try {
      price = zmwDecimalToNgwee(draft.price);
      if (price <= 0) errors.price = "errors.price";
    } catch {
      errors.price = "errors.price";
    }
  }

  let delivery = 1;
  if (!appointment) {
    const deliveryRaw = draft.deliveryDays.trim();
    delivery = WHOLE.test(deliveryRaw) ? Number(deliveryRaw) : NaN;
    if (!Number.isInteger(delivery) || delivery < L.deliveryMin || delivery > L.deliveryMax) {
      errors.delivery = "errors.delivery";
    }
  }

  if (appointment) {
    const durRaw = draft.durationMin.trim();
    const duration = WHOLE.test(durRaw) ? Number(durRaw) : NaN;
    if (!Number.isInteger(duration) || duration < 5 || duration > 480 || duration % 5 !== 0) {
      errors.duration = "errors.duration";
    }
  }

  let revisions: number | null = null;
  if (!appointment && draft.revisionsApplicable) {
    const raw = draft.revisions.trim();
    revisions = WHOLE.test(raw) ? Number(raw) : NaN;
    if (!Number.isInteger(revisions) || revisions < 0 || revisions > L.revisionsMax) {
      errors.revisions = "errors.revisions";
    }
  }

  const includes = draft.includes
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  if (includes.length > L.includesMax || includes.some((item) => item.length > L.includeItemMax)) {
    errors.includes = "errors.includes";
  }

  if (Object.keys(errors).length > 0) return { ok: false, errors };
  return {
    ok: true,
    payload: {
      name,
      description: description || null,
      price_ngwee: price,
      delivery_days: appointment ? 1 : delivery,
      revisions: appointment ? null : revisions,
      includes,
      attributes: appointment ? appointmentAttrsFromDraft(draft) : {},
    },
  };
}

export function createPackagesClient(getToken: () => string | null | Promise<string | null>) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });
  const base = (serviceId: string) => `/vendor/services/${encodeURIComponent(serviceId)}/packages`;
  const one = (serviceId: string, packageId: string) =>
    `${base(serviceId)}/${encodeURIComponent(packageId)}`;
  return {
    list(serviceId: string): Promise<{
      service_id: string;
      max_packages?: number;
      items: ServicePackage[];
    }> {
      return client.request(base(serviceId));
    },
    create(serviceId: string, payload: PackagePayload): Promise<ServicePackage> {
      return client.request(base(serviceId), {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    update(serviceId: string, packageId: string, payload: PackagePayload): Promise<ServicePackage> {
      return client.request(one(serviceId, packageId), {
        method: "PUT",
        body: JSON.stringify(payload),
      });
    },
    remove(serviceId: string, packageId: string): Promise<void> {
      return client.request(one(serviceId, packageId), { method: "DELETE" });
    },
    /** `ids` = every ACTIVE package of the service, in the desired order. */
    reorder(serviceId: string, ids: string[]): Promise<{ items: ServicePackage[] }> {
      return client.request(`${base(serviceId)}/reorder`, {
        method: "POST",
        body: JSON.stringify({ ids }),
      });
    },
  };
}
