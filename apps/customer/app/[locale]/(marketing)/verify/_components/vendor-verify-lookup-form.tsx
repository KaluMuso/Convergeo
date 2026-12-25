"use client";

import { useRouter } from "next/navigation";
import { useRef } from "react";

type VendorVerifyLookupFormProps = {
  locale: string;
  initialSlug?: string;
  labels: {
    slugLabel: string;
    slugPlaceholder: string;
    slugHint: string;
    submit: string;
    requiredMarker: string;
  };
};

export function VendorVerifyLookupForm({
  locale,
  initialSlug = "",
  labels,
}: VendorVerifyLookupFormProps) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);

  return (
    <form
      className="space-y-3"
      action={`/${locale}/verify`}
      method="get"
      onSubmit={(event) => {
        event.preventDefault();
        const value = inputRef.current?.value.trim().toLowerCase() ?? "";
        const query = value ? `?slug=${encodeURIComponent(value)}` : "";
        router.push(`/${locale}/verify${query}`);
      }}
    >
      <div className="space-y-1.5">
        <label htmlFor="verify-shop-slug" className="block text-sm font-medium text-text">
          {labels.slugLabel}
          <span className="text-danger" aria-hidden>
            {labels.requiredMarker}
          </span>
        </label>
        <input
          ref={inputRef}
          id="verify-shop-slug"
          name="slug"
          type="search"
          inputMode="url"
          autoComplete="off"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          defaultValue={initialSlug}
          placeholder={labels.slugPlaceholder}
          className="w-full min-h-11 rounded-md border border-border bg-surface px-3 py-2 text-base text-text shadow-sm placeholder:text-text-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-bg"
          required
        />
        <p id="verify-slug-hint" className="text-sm text-text-2">
          {labels.slugHint}
        </p>
      </div>
      <button
        type="submit"
        className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-4 text-sm font-semibold text-[color:var(--primary-btn-fg)] shadow-sm transition-opacity motion-safe:duration-fast motion-safe:ease-std hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-bg sm:w-auto"
      >
        {labels.submit}
      </button>
    </form>
  );
}
