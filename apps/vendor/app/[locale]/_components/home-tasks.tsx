"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

import type { HomeTask, HomeTaskTone } from "../_lib/home-tasks";

const TONE_CLASSES: Record<HomeTaskTone, string> = {
  danger: "border-danger bg-danger/10",
  warning: "border-warning/40 bg-warning/10",
  info: "border-info/40 bg-info/10",
  neutral: "border-border bg-surface",
};

type HomeTaskListProps = {
  locale: string;
  tasks: HomeTask[];
  incomplete?: boolean;
  bookingsClosed?: boolean;
};

/** Numbered "do this next" list — most urgent first, each one a single tap. */
export function HomeTaskList({ locale, tasks, incomplete, bookingsClosed }: HomeTaskListProps) {
  const t = useTranslations("vendor");

  const notice = bookingsClosed ? (
    <p className="rounded-xl bg-bg-2 p-3 text-sm text-text-2">{t("onboarding.bookingsClosed")}</p>
  ) : null;

  if (tasks.length === 0) {
    if (notice) return notice;
    return (
      <section
        className="card-lift rounded-xl border border-border bg-surface p-4 text-center shadow-1"
        data-testid="vendor-home-tasks-complete"
      >
        <p className="text-sm font-medium text-text">
          {t(incomplete ? "home.tasks.incomplete" : "home.tasks.progressComplete")}
        </p>
      </section>
    );
  }
  return (
    <section
      className="flex min-w-0 flex-col gap-3 break-words"
      aria-labelledby="vendor-home-tasks-heading"
      data-testid="vendor-home-tasks"
    >
      <div className="space-y-1 px-1">
        <h2 id="vendor-home-tasks-heading" className="font-display text-h2 text-display-ink">
          {t("home.tasks.heading")}
        </h2>
        <p className="text-sm text-text-2">{t("home.tasks.intro")}</p>
      </div>
      {notice}
      <ol className="flex flex-col gap-2">
        {tasks.map((task, index) => {
          const title = t(`home.tasks.items.${task.key}.title`, {
            count: task.count ?? 0,
          });
          const body = t(`home.tasks.items.${task.key}.body`, {
            count: task.count ?? 0,
          });
          return (
            <li key={task.key}>
              <Link
                href={`/${locale}${task.href}`}
                className={`card-lift press-scale flex min-h-14 items-start gap-3 rounded-xl border p-3 focus-visible:outline-none focus-visible:shadow-focusRing ${TONE_CLASSES[task.tone]}`}
                data-testid="vendor-home-task"
                data-task={task.key}
              >
                <span
                  aria-hidden="true"
                  className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary font-mono text-xs font-semibold text-[var(--primary-btn-fg)]"
                >
                  {index + 1}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold text-text">{title}</span>
                  <span className="mt-0.5 block text-sm text-text-2">{body}</span>
                </span>
                <span aria-hidden="true" className="mt-0.5 text-lg leading-none text-text-3">
                  ›
                </span>
              </Link>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
