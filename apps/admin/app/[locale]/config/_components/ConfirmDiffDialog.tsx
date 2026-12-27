"use client";

import { Modal } from "@vergeo/ui/src/modal";
import { useTranslations } from "next-intl";
import { useState } from "react";

type ConfirmDiffDialogProps = {
  open: boolean;
  dangerous?: boolean;
  /** What is being changed (for example the switch name), shown above the old and new values. */
  subject?: string;
  fromLabel: string;
  toLabel: string;
  fromValue: string;
  toValue: string;
  error?: string | null;
  onCancel: () => void;
  onConfirm: () => Promise<void>;
};

export function ConfirmDiffDialog({
  open,
  dangerous = false,
  subject,
  fromLabel,
  toLabel,
  fromValue,
  toValue,
  error,
  onCancel,
  onConfirm,
}: ConfirmDiffDialogProps) {
  const t = useTranslations("admin.config");
  const [pending, setPending] = useState(false);

  return (
    <Modal
      open={open}
      onClose={pending ? () => undefined : onCancel}
      title={t("confirm.title")}
      closeOnEscape={!pending}
      closeOnScrimClick={!pending}
      panelStyle={{ width: "min(100% - 2rem, 28rem)" }}
      data-testid="confirm-diff-dialog"
    >
      <div className="space-y-2">
        {subject ? (
          <p
            className="break-all font-mono text-sm font-semibold text-text"
            data-testid="confirm-subject"
          >
            {subject}
          </p>
        ) : null}
        <p className="text-sm text-muted">{t("confirm.body")}</p>
        {dangerous ? (
          <p
            className="rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-sm font-medium text-danger"
            data-testid="confirm-dangerous-hint"
          >
            {t("confirm.dangerous")}
          </p>
        ) : null}

        <dl
          className={`mt-4 grid grid-cols-2 gap-3 rounded-md bg-bg p-3 text-sm${
            dangerous ? " ring-1 ring-danger/30" : ""
          }`}
        >
          <div>
            <dt className="text-xs uppercase tracking-wide text-muted">
              {fromLabel || t("confirm.from")}
            </dt>
            <dd className="mt-1 font-mono text-text">{fromValue}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide text-muted">
              {toLabel || t("confirm.to")}
            </dt>
            <dd className="mt-1 font-mono font-semibold text-primary">{toValue}</dd>
          </div>
        </dl>

        {error ? (
          <p role="alert" className="text-sm text-danger" data-testid="confirm-diff-error">
            {error}
          </p>
        ) : null}

        <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            className="inline-flex min-h-11 items-center justify-center rounded-md border border-border px-4 text-sm font-medium"
            onClick={onCancel}
            disabled={pending}
          >
            {t("common.cancel")}
          </button>
          <button
            type="button"
            data-testid="confirm-diff-submit"
            className={`inline-flex min-h-11 items-center justify-center rounded-md px-4 text-sm font-medium disabled:opacity-60 ${
              dangerous ? "bg-danger text-on-danger" : "bg-primary text-[var(--primary-btn-fg)]"
            }`}
            disabled={pending}
            onClick={async () => {
              setPending(true);
              try {
                await onConfirm();
              } finally {
                setPending(false);
              }
            }}
          >
            {t("common.confirm")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
