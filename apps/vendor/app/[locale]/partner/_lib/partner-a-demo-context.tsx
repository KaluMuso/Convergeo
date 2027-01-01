"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  type ReactNode,
} from "react";

import {
  applyHandoverCode,
  applyProblem,
  createInitialPartnerParcels,
  PARTNER_OFFICE_LABEL,
  receiveParcel,
  sendParcelOnTrip,
  type PartnerDemoParcel,
  type PartnerOfficeId,
  type PartnerProblemKind,
} from "./partner-a-demo-model";

type State = {
  office: PartnerOfficeId;
  parcels: PartnerDemoParcel[];
};

// Permissions-Policy belongs to the document. Carry only demo state across
// the full navigation to/from Receive, consuming it once in the same tab.
const TRANSFER_KEY = "partner-a-demo:transfer";

type Action =
  | { type: "restore"; state: State }
  | { type: "set_office"; office: PartnerOfficeId }
  | { type: "receive"; number: string }
  | { type: "send_trip"; ids: string[]; town: PartnerOfficeId }
  | { type: "handover"; number: string; code: string }
  | { type: "report"; number: string; kind: PartnerProblemKind }
  | { type: "reset_demo" };

function normalizeNumber(raw: string): string {
  return raw.trim().toUpperCase();
}

function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "restore":
      // Discard stale transfers if the sample set has changed.
      if (
        !Object.hasOwn(PARTNER_OFFICE_LABEL, action.state.office) ||
        action.state.parcels.length !== state.parcels.length ||
        !state.parcels.every(
          (parcel, index) => parcel.number === action.state.parcels[index]?.number,
        )
      ) {
        return state;
      }
      return action.state;
    case "set_office":
      return { ...state, office: action.office };
    case "receive": {
      const number = normalizeNumber(action.number);
      return {
        ...state,
        parcels: state.parcels.map((p) => {
          if (p.number !== number) {
            return p;
          }
          const next = receiveParcel(p, state.office);
          return next ?? p;
        }),
      };
    }
    case "send_trip": {
      const idSet = new Set(action.ids);
      return {
        ...state,
        parcels: state.parcels.map((p) => {
          if (!idSet.has(p.id)) {
            return p;
          }
          const next = sendParcelOnTrip(p, action.town);
          return next ?? p;
        }),
      };
    }
    case "handover": {
      const number = normalizeNumber(action.number);
      return {
        ...state,
        parcels: state.parcels.map((p) => {
          if (p.number !== number) {
            return p;
          }
          const result = applyHandoverCode(p, action.code, state.office);
          return result.parcel;
        }),
      };
    }
    case "report": {
      const number = normalizeNumber(action.number);
      return {
        ...state,
        parcels: state.parcels.map((p) => (p.number === number ? applyProblem(p, action.kind) : p)),
      };
    }
    case "reset_demo":
      return { office: state.office, parcels: createInitialPartnerParcels() };
    default:
      return state;
  }
}

type PartnerADemoContextValue = State & {
  setOffice: (office: PartnerOfficeId) => void;
  receiveByNumber: (number: string) => void;
  sendTrip: (ids: string[], town: PartnerOfficeId) => { sent: number; skipped: number };
  handOver: (number: string, code: string) => "ok" | "wrong" | "locked" | "invalid";
  reportProblem: (number: string, kind: PartnerProblemKind) => boolean;
  transferDemo: (href: string) => void;
  resetDemo: () => void;
};

const PartnerADemoContext = createContext<PartnerADemoContextValue | null>(null);

export function PartnerADemoProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, undefined, () => ({
    office: "lusaka_hub" as PartnerOfficeId,
    parcels: createInitialPartnerParcels(),
  }));

  useEffect(() => {
    try {
      const raw = sessionStorage.getItem(TRANSFER_KEY);
      if (!raw) return;
      sessionStorage.removeItem(TRANSFER_KEY);
      const { href, state } = JSON.parse(raw);
      if (href === window.location.pathname && Array.isArray(state?.parcels)) {
        dispatch({ type: "restore", state });
      }
    } catch {
      // Storage may be unavailable. Keep the initial sample data.
    }
  }, []);

  const receiveByNumber = useCallback((number: string) => {
    dispatch({ type: "receive", number });
  }, []);

  const sendTrip = useCallback(
    (ids: string[], town: PartnerOfficeId) => {
      const before = state.parcels;
      dispatch({ type: "send_trip", ids, town });
      let sent = 0;
      for (const id of ids) {
        const p = before.find((row) => row.id === id);
        if (p && sendParcelOnTrip(p, town)) {
          sent += 1;
        }
      }
      return { sent, skipped: ids.length - sent };
    },
    [state.parcels],
  );

  const handOver = useCallback(
    (number: string, code: string): "ok" | "wrong" | "locked" | "invalid" => {
      const parcel = state.parcels.find((p) => p.number === normalizeNumber(number));
      if (!parcel) {
        return "invalid";
      }
      const result = applyHandoverCode(parcel, code, state.office);
      dispatch({ type: "handover", number, code });
      if (result.ok) {
        return "ok";
      }
      return result.locked ? "locked" : "wrong";
    },
    [state.office, state.parcels],
  );

  const reportProblem = useCallback(
    (raw: string, kind: PartnerProblemKind) => {
      const number = normalizeNumber(raw);
      if (!state.parcels.some((parcel) => parcel.number === number)) {
        return false;
      }
      dispatch({ type: "report", number, kind });
      return true;
    },
    [state.parcels],
  );

  const value = useMemo<PartnerADemoContextValue>(
    () => ({
      ...state,
      setOffice: (office) => dispatch({ type: "set_office", office }),
      receiveByNumber,
      sendTrip,
      handOver,
      reportProblem,
      transferDemo: (href) => {
        try {
          sessionStorage.setItem(TRANSFER_KEY, JSON.stringify({ href, state }));
        } catch {
          // Navigation and manual entry still work without browser storage.
        }
      },
      resetDemo: () => dispatch({ type: "reset_demo" }),
    }),
    [state, receiveByNumber, sendTrip, handOver, reportProblem],
  );

  return <PartnerADemoContext.Provider value={value}>{children}</PartnerADemoContext.Provider>;
}

export function usePartnerADemo(): PartnerADemoContextValue {
  const ctx = useContext(PartnerADemoContext);
  if (!ctx) {
    throw new Error("usePartnerADemo must be used within PartnerADemoProvider");
  }
  return ctx;
}
