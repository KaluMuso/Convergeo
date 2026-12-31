"use client";

import { useTranslations } from "next-intl";

import { FormField, Input } from "../../listings/new/_lib/ui";

import type { VendorProfile } from "../_lib/profile-client";

const DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

type DayKey = (typeof DAY_KEYS)[number];

type HoursEditorProps = {
  hours: VendorProfile["hours"];
  disabled: boolean;
  onChange: (hours: VendorProfile["hours"]) => void;
};

function defaultDay(): { open: string; close: string; closed: boolean } {
  return { open: "08:00", close: "17:00", closed: false };
}

export function HoursEditor({ hours, disabled, onChange }: HoursEditorProps) {
  const t = useTranslations("vendor");

  const updateDay = (
    day: DayKey,
    patch: Partial<{ open: string; close: string; closed: boolean }>,
  ) => {
    const current = hours[day] ?? defaultDay();
    onChange({
      ...hours,
      [day]: {
        ...current,
        ...patch,
      },
    });
  };

  return (
    <fieldset className="space-y-3" disabled={disabled}>
      <legend className="text-sm font-medium text-text">{t("profile.fields.hoursLabel")}</legend>
      <p className="text-sm text-text-2">{t("profile.fields.hoursHelp")}</p>
      <div className="space-y-3">
        {DAY_KEYS.map((day) => {
          const dayHours = hours[day] ?? defaultDay();
          const isClosed = dayHours.closed === true;
          const dayLabel = t(`profile.hours.days.${day}`);
          return (
            <div key={day} className="rounded-lg border border-border p-3">
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="text-sm font-medium text-text">{dayLabel}</span>
                <label className="flex min-h-11 items-center gap-2 text-sm text-text-2">
                  <input
                    type="checkbox"
                    checked={isClosed}
                    onChange={(event) => updateDay(day, { closed: event.target.checked })}
                  />
                  {t("profile.hours.closed")}
                </label>
              </div>
              {!isClosed ? (
                <div className="grid grid-cols-2 gap-3">
                  <FormField label={t("profile.hours.openForDay", { day: dayLabel })}>
                    <Input
                      type="time"
                      value={dayHours.open ?? "08:00"}
                      aria-label={t("profile.hours.openForDay", { day: dayLabel })}
                      onChange={(event) => updateDay(day, { open: event.target.value })}
                    />
                  </FormField>
                  <FormField label={t("profile.hours.closeForDay", { day: dayLabel })}>
                    <Input
                      type="time"
                      value={dayHours.close ?? "17:00"}
                      aria-label={t("profile.hours.closeForDay", { day: dayLabel })}
                      onChange={(event) => updateDay(day, { close: event.target.value })}
                    />
                  </FormField>
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
    </fieldset>
  );
}
