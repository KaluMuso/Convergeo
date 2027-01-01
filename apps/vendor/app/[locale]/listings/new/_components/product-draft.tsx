"use client";

import { EMPTY_ELECTRONICS_SPEC } from "@vergeo/config";
import { useTranslations } from "next-intl";
import { createContext, useContext, useEffect, useRef, useState } from "react";

import { Button } from "../_lib/ui";

import { DEFAULT_LISTING_FIELDS } from "./listing-fields";

import type { ListingMode } from "../_lib/types";
import type { Dispatch, ReactNode, SetStateAction } from "react";

const WEEK = 7 * 24 * 60 * 60 * 1000;
const PREFIX = "vendor:add-product:v1:";

// Only product inputs belong here. Never serialize a session, application,
// search result, photo proposal or API response.
const inputs = {
  query: "",
  productId: "",
  attachFields: DEFAULT_LISTING_FIELDS,
  productName: "",
  description: "",
  brand: "",
  categoryId: "",
  details: [{ name: "", value: "" }],
  electronicsSpec: EMPTY_ELECTRONICS_SPEC,
  fields: DEFAULT_LISTING_FIELDS,
  title: "",
  quickDescription: "",
  quickCategoryId: "",
  quickFields: DEFAULT_LISTING_FIELDS,
  wantsOptions: false,
};
type Draft = Partial<typeof inputs> & { tab: ListingMode };

export function draftKey(account?: string, shop?: string) {
  return account && shop ? PREFIX + JSON.stringify([account, shop]) : null;
}

export function clearDraft(key: string | null) {
  try {
    if (key) window.localStorage.removeItem(key);
  } catch {
    // Storage may be disabled even after a successful read.
  }
}

function matches(value: unknown, sample: unknown): boolean {
  if (Array.isArray(sample)) {
    return Array.isArray(value) && value.every((item) => matches(item, sample[0]));
  }
  if (sample && typeof sample === "object") {
    return (
      !!value &&
      typeof value === "object" &&
      Object.keys(value).length === Object.keys(sample).length &&
      Object.entries(sample).every(([name, field]) =>
        matches((value as Record<string, unknown>)[name], field),
      )
    );
  }
  return typeof value === typeof sample;
}

function validDraft(value: unknown): value is Draft {
  if (!value || typeof value !== "object" || !("tab" in value)) return false;
  if (value.tab !== "attach" && value.tab !== "quick_list" && value.tab !== "new_canonical")
    return false;
  return Object.entries(value).every(
    ([name, field]) =>
      name === "tab" ||
      (Object.hasOwn(inputs, name) && matches(field, inputs[name as keyof typeof inputs])),
  );
}

function readDraft(key: string | null): Draft | null {
  if (!key) return null;
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return null;
    const { savedAt, draft } = JSON.parse(raw);
    const age = Date.now() - savedAt;
    if (Number.isSafeInteger(savedAt) && age >= 0 && age < WEEK && validDraft(draft)) return draft;
  } catch {
    // A damaged entry or blocked browser storage must not block creation.
  }
  clearDraft(key);
  return null;
}

const DraftContext = createContext<{
  draft: Draft;
  update: Dispatch<SetStateAction<Draft>>;
  clear: () => void;
} | null>(null);

export function useProductDraft() {
  const context = useContext(DraftContext);
  if (!context) throw new Error("Missing product draft provider");
  return context;
}

// Forms also render independently without a provider.
export function useDraftField<K extends keyof typeof inputs>(
  name: K,
  initial: (typeof inputs)[K],
): [(typeof inputs)[K], Dispatch<SetStateAction<(typeof inputs)[K]>>] {
  const value = (draft: Partial<typeof inputs>) => draft[name] ?? initial;
  const context = useContext(DraftContext);
  const local = useState(initial);
  if (!context) return local;
  return [
    value(context.draft),
    (change) => {
      context.update((prev) => {
        const current = value(prev);
        const next = typeof change === "function" ? change(current) : change;
        return Object.is(current, next) ? prev : { ...prev, [name]: next };
      });
    },
  ];
}

export function ProductDraftProvider({
  storageKey,
  children,
}: {
  storageKey: string | null;
  children: ReactNode;
}) {
  const t = useTranslations("vendor.listings.localDraft");
  const [pending, setPending] = useState(() => readDraft(storageKey));
  const [draft, update] = useState<Draft>({ tab: "attach" });
  const previous = useRef(draft);
  const cleared = useRef(false);
  function clear() {
    cleared.current = true;
    clearDraft(storageKey);
  }

  useEffect(() => {
    if (!storageKey || cleared.current || previous.current === draft) return;
    previous.current = draft;
    if (!validDraft(draft)) return;
    const hasInput = Object.entries(draft).some(([key, value]) => key !== "tab" && Boolean(value));
    if (!hasInput) {
      clearDraft(storageKey);
      return;
    }
    try {
      window.localStorage.setItem(storageKey, JSON.stringify({ savedAt: Date.now(), draft }));
    } catch {
      // Keep editing in memory when storage is full or blocked.
    }
  }, [draft, storageKey]);

  if (pending) {
    return (
      <section className="flex flex-col gap-3">
        <h1 className="font-display text-h3 text-display-ink">{t("prompt")}</h1>
        <Button
          loadingLabel={t("continue")}
          type="button"
          onClick={() => {
            const saved = readDraft(storageKey);
            if (saved) {
              previous.current = saved;
              update(saved);
            }
            setPending(null);
          }}
        >
          {t("continue")}
        </Button>
        <Button
          type="button"
          loadingLabel={t("restart")}
          variant="secondary"
          onClick={() => {
            clearDraft(storageKey);
            setPending(null);
          }}
        >
          {t("restart")}
        </Button>
      </section>
    );
  }
  return <DraftContext.Provider value={{ draft, update, clear }}>{children}</DraftContext.Provider>;
}
