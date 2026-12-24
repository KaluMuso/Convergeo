type Translate = (key: string, values?: Record<string, string | number>) => string;

// These labels are filled in later by the client. next-intl needs every ICU
// argument, so each one is passed back as its own placeholder.
export function countdownLabels(t: Translate) {
  return {
    ended: t("detail.countdown.ended"),
    today: t("detail.countdown.today", { time: "{time}" }),
    tomorrow: t("detail.countdown.tomorrow"),
    days: t("detail.countdown.days", { count: "{count}" }),
  };
}

export function addForDateLabel(t: Translate) {
  return t("detail.calendar.addForDate", { date: "{date}" });
}
