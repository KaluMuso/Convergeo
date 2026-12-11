"use client";

import { Modal } from "@vergeo/ui/src/modal";
import { useTranslations } from "next-intl";

type ConfirmApplyModalProps = {
  open: boolean;
  draftCount: number;
  vendorName: string;
  pending: boolean;
  onCancel: () => void;
  onConfirm: () => void;
};

export function ConfirmApplyModal({
  open,
  draftCount,
  vendorName,
  pending,
  onCancel,
  onConfirm,
}: ConfirmApplyModalProps) {
  const t = useTranslations("admin.vendorListingPack.confirm");

  return (
    <Modal
      open={open}
      onClose={pending ? () => undefined : onCancel}
      title={t("title")}
      closeOnEscape={!pending}
      closeOnScrimClick={!pending}
      panelStyle={{ width: "min(100% - 2rem, 28rem)" }}
      data-testid="vendor-pack-confirm-modal"
    >
      <div className="space-y-2 text-sm text-text-2">
        <p>{t("body", { vendor: vendorName, count: draftCount })}</p>
        <p className="font-medium text-text">{t("draftOnly")}</p>
        <p>{t("noNotify")}</p>
      </div>
      <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:justify-end">
        <button
          type="button"
          className="min-h-11 rounded-md border border-border bg-surface px-4 text-sm font-medium text-text"
          disabled={pending}
          onClick={onCancel}
        >
          {t("cancel")}
        </button>
        <button
          type="button"
          className="min-h-11 rounded-md bg-primary px-4 text-sm font-semibold text-primary-fg"
          disabled={pending || draftCount === 0}
          data-testid="vendor-pack-confirm-apply"
          onClick={onConfirm}
        >
          {pending ? t("applying") : t("confirm")}
        </button>
      </div>
    </Modal>
  );
}
