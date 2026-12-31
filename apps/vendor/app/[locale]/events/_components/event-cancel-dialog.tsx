"use client";

import { Modal } from "@vergeo/ui/src/modal";
import { useCallback, useRef } from "react";

export type EventCancelDialogProps = {
  open: boolean;
  onClose: () => void;
  eventTitle: string;
  title: string;
  keepLabel: string;
  confirmLabel: string;
  cancellingLabel: string;
  error: string | null;
  pending: boolean;
  onConfirm: () => void | Promise<void>;
  "data-testid"?: string;
};

const actionRowStyle: React.CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  gap: "var(--sp-3)",
  justifyContent: "flex-end",
};

const buttonBase: React.CSSProperties = {
  minHeight: "2.75rem",
  minWidth: "2.75rem",
  padding: "var(--sp-2) var(--sp-5)",
  borderRadius: "var(--r)",
  fontSize: "var(--fs-body)",
  fontWeight: 600,
};

export function EventCancelDialog({
  open,
  onClose,
  eventTitle,
  title,
  keepLabel,
  confirmLabel,
  cancellingLabel,
  error,
  pending,
  onConfirm,
  "data-testid": dataTestId,
}: EventCancelDialogProps) {
  const confirmInFlight = useRef(false);

  const handleConfirm = useCallback(() => {
    if (confirmInFlight.current || pending) {
      return;
    }
    confirmInFlight.current = true;
    void Promise.resolve(onConfirm()).finally(() => {
      confirmInFlight.current = false;
    });
  }, [onConfirm, pending]);

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      closeOnEscape={!pending}
      closeOnScrimClick={!pending}
      data-testid={dataTestId}
    >
      <p
        className="text-base font-medium text-text"
        data-testid={dataTestId ? `${dataTestId}-event-title` : undefined}
      >
        {eventTitle}
      </p>
      {error ? (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      ) : null}
      <div style={{ ...actionRowStyle, marginTop: "var(--sp-6)" }}>
        <button
          type="button"
          onClick={onClose}
          disabled={pending}
          data-testid={dataTestId ? `${dataTestId}-keep` : "event-cancel-keep"}
          style={{
            ...buttonBase,
            border: "1px solid var(--border)",
            background: "transparent",
            color: "var(--text)",
            cursor: pending ? "wait" : "pointer",
          }}
        >
          {keepLabel}
        </button>
        <button
          type="button"
          onClick={handleConfirm}
          disabled={pending}
          data-testid={dataTestId ? `${dataTestId}-confirm` : "event-cancel-confirm"}
          style={{
            ...buttonBase,
            border: "none",
            background: "var(--danger)",
            color: "var(--on-danger)",
            cursor: pending ? "wait" : "pointer",
            opacity: pending ? 0.7 : 1,
          }}
        >
          {pending ? cancellingLabel : confirmLabel}
        </button>
      </div>
    </Modal>
  );
}
