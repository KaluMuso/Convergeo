"use client";

import type { ReactNode } from "react";

type AdminListToolbarProps = {
  searchLabel: string;
  searchPlaceholder: string;
  searchValue: string;
  onSearchChange: (value: string) => void;
  searchTestId?: string;
  statusLabel?: string;
  statusValue?: string;
  onStatusChange?: (value: string) => void;
  statusOptions?: readonly { value: string; label: string }[];
  dateFromLabel?: string;
  dateFromValue?: string;
  onDateFromChange?: (value: string) => void;
  dateToLabel?: string;
  dateToValue?: string;
  onDateToChange?: (value: string) => void;
  onSubmit: () => void;
  onReset?: () => void;
  submitLabel: string;
  resetLabel?: string;
  busy?: boolean;
  children?: ReactNode;
};

export function AdminListToolbar({
  searchLabel,
  searchPlaceholder,
  searchValue,
  onSearchChange,
  searchTestId = "admin-list-search",
  statusLabel,
  statusValue = "",
  onStatusChange,
  statusOptions,
  dateFromLabel,
  dateFromValue = "",
  onDateFromChange,
  dateToLabel,
  dateToValue = "",
  onDateToChange,
  onSubmit,
  onReset,
  submitLabel,
  resetLabel,
  busy = false,
  children,
}: AdminListToolbarProps) {
  const showStatus = statusOptions && statusOptions.length > 0 && onStatusChange;
  const showDates = dateFromLabel && onDateFromChange && dateToLabel && onDateToChange;

  return (
    <form
      className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
      data-testid="admin-list-toolbar"
    >
      <label className="space-y-1 text-sm sm:col-span-2 lg:col-span-2">
        <span className="text-muted">{searchLabel}</span>
        <input
          type="search"
          className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
          value={searchValue}
          placeholder={searchPlaceholder}
          onChange={(event) => onSearchChange(event.target.value)}
          data-testid={searchTestId}
        />
      </label>

      {showStatus ? (
        <label className="space-y-1 text-sm">
          <span className="text-muted">{statusLabel}</span>
          <select
            className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
            value={statusValue}
            onChange={(event) => onStatusChange(event.target.value)}
            data-testid="admin-list-status"
          >
            {statusOptions.map((option) => (
              <option key={option.value || "__any"} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      ) : null}

      {showDates ? (
        <>
          <label className="space-y-1 text-sm">
            <span className="text-muted">{dateFromLabel}</span>
            <input
              type="date"
              className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
              value={dateFromValue}
              onChange={(event) => onDateFromChange(event.target.value)}
              data-testid="admin-list-date-from"
            />
          </label>
          <label className="space-y-1 text-sm">
            <span className="text-muted">{dateToLabel}</span>
            <input
              type="date"
              className="min-h-11 w-full rounded-md border border-border bg-surface px-3"
              value={dateToValue}
              onChange={(event) => onDateToChange(event.target.value)}
              data-testid="admin-list-date-to"
            />
          </label>
        </>
      ) : null}

      {children}

      <div className="flex flex-wrap items-center gap-3 sm:col-span-2 lg:col-span-4">
        <button
          type="submit"
          className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-60"
          disabled={busy}
        >
          {submitLabel}
        </button>
        {onReset && resetLabel ? (
          <button
            type="button"
            className="min-h-11 text-sm font-medium text-primary underline disabled:opacity-60"
            disabled={busy}
            onClick={onReset}
          >
            {resetLabel}
          </button>
        ) : null}
      </div>
    </form>
  );
}
