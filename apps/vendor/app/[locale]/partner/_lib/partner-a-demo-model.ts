/** In-demo parcel lifecycle (Partner A). */
export type PartnerParcelStep =
  | "packed"
  | "collected"
  | "received_lusaka"
  | "on_the_way"
  | "ready_for_customer"
  | "collected_by_customer";

export type PartnerOfficeId = "lusaka_hub" | "coppervale" | "mangrove_bay";

export type PartnerParcelSize = "S" | "M" | "L";

export type PartnerProblemKind = "damaged" | "missing" | "wrong_office" | "refused";

export type PartnerDemoParcel = {
  id: string;
  number: string;
  size: PartnerParcelSize;
  /** Where the buyer collects (demo town label). */
  destinationOffice: PartnerOfficeId;
  step: PartnerParcelStep;
  /** ISO timestamp — past means late until terminal step. */
  dueAt: string;
  /** Set while `on_the_way`. */
  tripOffice: PartnerOfficeId | null;
  problem: PartnerProblemKind | null;
  handoverLocked: boolean;
  wrongCodeAttempts: number;
};

export const PARTNER_A_HANDOVER_DEMO_CODE = "847291";

export const PARTNER_HANDOVER_MAX_ATTEMPTS = 5;

export const PARTNER_OFFICE_LABEL: Record<PartnerOfficeId, string> = {
  lusaka_hub: "Lusaka hub",
  coppervale: "Coppervale",
  mangrove_bay: "Mangrove Bay",
};

export const PARTNER_STEP_ORDER: PartnerParcelStep[] = [
  "packed",
  "collected",
  "received_lusaka",
  "on_the_way",
  "ready_for_customer",
  "collected_by_customer",
];

const TERMINAL: Set<PartnerParcelStep> = new Set(["collected_by_customer"]);

export function isPartnerParcelLate(parcel: PartnerDemoParcel, nowMs = Date.now()): boolean {
  if (TERMINAL.has(parcel.step) || parcel.problem !== null) {
    return false;
  }
  const due = Date.parse(parcel.dueAt);
  return Number.isFinite(due) && due < nowMs;
}

/** Next expected action label key suffix under `vendor.partnerA.steps`. */
export function partnerNextStepKey(parcel: PartnerDemoParcel): string {
  switch (parcel.step) {
    case "packed":
      return "packed";
    case "collected":
      return "receiveAtHub";
    case "received_lusaka":
      return "sendTrip";
    case "on_the_way":
      return "receiveAtTown";
    case "ready_for_customer":
      return "handover";
    case "collected_by_customer":
      return "done";
    default:
      return "packed";
  }
}

export type PartnerListMode = "limited" | "full";

/**
 * Before arrival at a regional office, staff only see number, size and town.
 */
export function partnerParcelListMode(
  parcel: PartnerDemoParcel,
  viewingOffice: PartnerOfficeId,
): PartnerListMode {
  if (
    parcel.step === "on_the_way" &&
    parcel.tripOffice === viewingOffice &&
    viewingOffice !== "lusaka_hub"
  ) {
    return "limited";
  }
  return "full";
}

export function parcelRelevantAtOffice(
  parcel: PartnerDemoParcel,
  office: PartnerOfficeId,
): boolean {
  if (parcel.problem) {
    return office === "lusaka_hub";
  }
  switch (office) {
    case "lusaka_hub":
      return (
        parcel.step === "collected" ||
        parcel.step === "received_lusaka" ||
        (parcel.step === "on_the_way" && parcel.tripOffice !== null)
      );
    default:
      return (
        (parcel.step === "on_the_way" && parcel.tripOffice === office) ||
        (parcel.step === "ready_for_customer" && parcel.destinationOffice === office) ||
        (parcel.step === "collected_by_customer" && parcel.destinationOffice === office)
      );
  }
}

export function sortPartnerParcels(
  parcels: PartnerDemoParcel[],
  nowMs = Date.now(),
): PartnerDemoParcel[] {
  return [...parcels].sort((a, b) => {
    const lateA = isPartnerParcelLate(a, nowMs) ? 1 : 0;
    const lateB = isPartnerParcelLate(b, nowMs) ? 1 : 0;
    if (lateB !== lateA) {
      return lateB - lateA;
    }
    const stepA = PARTNER_STEP_ORDER.indexOf(a.step);
    const stepB = PARTNER_STEP_ORDER.indexOf(b.step);
    if (stepA !== stepB) {
      return stepA - stepB;
    }
    return a.number.localeCompare(b.number);
  });
}

export function canReceiveParcel(parcel: PartnerDemoParcel, office: PartnerOfficeId): boolean {
  if (parcel.problem) {
    return false;
  }
  if (office === "lusaka_hub") {
    return parcel.step === "collected";
  }
  return parcel.step === "on_the_way" && parcel.tripOffice === office;
}

export function receiveParcel(
  parcel: PartnerDemoParcel,
  office: PartnerOfficeId,
): PartnerDemoParcel | null {
  if (!canReceiveParcel(parcel, office)) {
    return null;
  }
  if (office === "lusaka_hub") {
    return { ...parcel, step: "received_lusaka" };
  }
  return { ...parcel, step: "ready_for_customer", tripOffice: null };
}

export function canSendOnTrip(parcel: PartnerDemoParcel): boolean {
  return parcel.step === "received_lusaka" && parcel.problem === null;
}

export function sendParcelOnTrip(
  parcel: PartnerDemoParcel,
  tripOffice: PartnerOfficeId,
): PartnerDemoParcel | null {
  if (
    tripOffice === "lusaka_hub" ||
    !canSendOnTrip(parcel) ||
    parcel.destinationOffice !== tripOffice
  ) {
    return null;
  }
  return {
    ...parcel,
    step: "on_the_way",
    tripOffice,
  };
}

export function canHandOver(parcel: PartnerDemoParcel, office: PartnerOfficeId): boolean {
  return (
    !parcel.handoverLocked &&
    parcel.problem === null &&
    parcel.step === "ready_for_customer" &&
    parcel.destinationOffice === office
  );
}

export function applyHandoverCode(
  parcel: PartnerDemoParcel,
  code: string,
  office: PartnerOfficeId,
):
  | { ok: true; parcel: PartnerDemoParcel }
  | { ok: false; parcel: PartnerDemoParcel; locked: boolean } {
  if (!canHandOver(parcel, office)) {
    return { ok: false, parcel, locked: parcel.handoverLocked };
  }
  const normalized = code.replace(/\s/g, "");
  if (normalized === PARTNER_A_HANDOVER_DEMO_CODE) {
    return {
      ok: true,
      parcel: {
        ...parcel,
        step: "collected_by_customer",
        wrongCodeAttempts: 0,
      },
    };
  }
  const attempts = parcel.wrongCodeAttempts + 1;
  const locked = attempts >= PARTNER_HANDOVER_MAX_ATTEMPTS;
  return {
    ok: false,
    parcel: { ...parcel, wrongCodeAttempts: attempts, handoverLocked: locked },
    locked,
  };
}

export function applyProblem(
  parcel: PartnerDemoParcel,
  kind: PartnerProblemKind,
): PartnerDemoParcel {
  return { ...parcel, problem: kind };
}

export function createInitialPartnerParcels(): PartnerDemoParcel[] {
  const future = new Date(Date.now() + 86_400_000).toISOString();
  const past = new Date(Date.now() - 86_400_000).toISOString();
  return [
    {
      id: "p1",
      number: "PA-DEMO-101",
      size: "M",
      destinationOffice: "coppervale",
      step: "collected",
      dueAt: past,
      tripOffice: null,
      problem: null,
      handoverLocked: false,
      wrongCodeAttempts: 0,
    },
    {
      id: "p2",
      number: "PA-DEMO-102",
      size: "S",
      destinationOffice: "mangrove_bay",
      step: "collected",
      dueAt: future,
      tripOffice: null,
      problem: null,
      handoverLocked: false,
      wrongCodeAttempts: 0,
    },
    {
      id: "p3",
      number: "PA-DEMO-201",
      size: "L",
      destinationOffice: "coppervale",
      step: "received_lusaka",
      dueAt: past,
      tripOffice: null,
      problem: null,
      handoverLocked: false,
      wrongCodeAttempts: 0,
    },
    {
      id: "p4",
      number: "PA-DEMO-202",
      size: "M",
      destinationOffice: "mangrove_bay",
      step: "received_lusaka",
      dueAt: future,
      tripOffice: null,
      problem: null,
      handoverLocked: false,
      wrongCodeAttempts: 0,
    },
    {
      id: "p5",
      number: "PA-DEMO-301",
      size: "S",
      destinationOffice: "coppervale",
      step: "on_the_way",
      dueAt: past,
      tripOffice: "coppervale",
      problem: null,
      handoverLocked: false,
      wrongCodeAttempts: 0,
    },
    {
      id: "p6",
      number: "PA-DEMO-401",
      size: "M",
      destinationOffice: "mangrove_bay",
      step: "ready_for_customer",
      dueAt: future,
      tripOffice: null,
      problem: null,
      handoverLocked: false,
      wrongCodeAttempts: 0,
    },
    {
      id: "p7",
      number: "PA-DEMO-501",
      size: "L",
      destinationOffice: "coppervale",
      step: "packed",
      dueAt: future,
      tripOffice: null,
      problem: null,
      handoverLocked: false,
      wrongCodeAttempts: 0,
    },
    {
      id: "p8",
      number: "PA-DEMO-601",
      size: "S",
      destinationOffice: "mangrove_bay",
      step: "collected_by_customer",
      dueAt: past,
      tripOffice: null,
      problem: null,
      handoverLocked: false,
      wrongCodeAttempts: 0,
    },
  ];
}

export type PartnerManagerTotals = {
  late: number;
  byStep: Record<PartnerParcelStep, number>;
};

export function partnerManagerTotals(
  parcels: PartnerDemoParcel[],
  nowMs = Date.now(),
): PartnerManagerTotals {
  const byStep = Object.fromEntries(PARTNER_STEP_ORDER.map((s) => [s, 0])) as Record<
    PartnerParcelStep,
    number
  >;
  let late = 0;
  for (const p of parcels) {
    byStep[p.step] += 1;
    if (isPartnerParcelLate(p, nowMs)) {
      late += 1;
    }
  }
  return { late, byStep };
}
