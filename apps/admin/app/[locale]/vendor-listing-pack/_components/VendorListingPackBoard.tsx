"use client";

import { glassClass } from "@vergeo/ui/src/glass";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { classifyAdminRequestError } from "../../_components/admin-request";
import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";
import { LoadingBlock } from "../../_components/StateBlocks";

import { ConfirmApplyModal } from "./ConfirmApplyModal";
import {
  applyVendorListingPack,
  cloudinaryFolderPrefixHint,
  isLiveListingBlocked,
  isPackVendorSelectable,
  loadPendingKycPackVendors,
  previewVendorListingPack,
  searchPackVendors,
  type PackVendorOption,
  type VendorPackResponse,
} from "./pack-api";
import { buildVendorDraftsHref } from "./pack-vendor-link";
import { buildPackTemplateCsv, parsePackCsvText } from "./parse-pack-csv";

type VendorListingPackBoardProps = {
  locale: string;
};

export function VendorListingPackBoard({ locale }: VendorListingPackBoardProps) {
  const t = useTranslations("admin.vendorListingPack");
  const prefix = cloudinaryFolderPrefixHint();

  const [vendorQuery, setVendorQuery] = useState("");
  const [vendorOptions, setVendorOptions] = useState<PackVendorOption[]>([]);
  const [vendorLoading, setVendorLoading] = useState(true);
  const [vendorLoadError, setVendorLoadError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const [selectedVendor, setSelectedVendor] = useState<PackVendorOption | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [parsedRows, setParsedRows] = useState<Record<string, string>[] | null>(null);
  const [parseErrorKey, setParseErrorKey] = useState<string | null>(null);

  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState<VendorPackResponse | null>(null);
  const [applyResult, setApplyResult] = useState<VendorPackResponse | null>(null);
  const [flowError, setFlowError] = useState<string | null>(null);

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [applying, setApplying] = useState(false);
  const applyLocked = useRef(false);

  const [templateBusy, setTemplateBusy] = useState(false);

  const loadVendors = useCallback(
    async (query: string) => {
      setVendorLoading(true);
      setVendorLoadError(null);
      try {
        const [pending, catalog] = await Promise.all([
          loadPendingKycPackVendors(),
          searchPackVendors(query),
        ]);
        const merged = new Map<string, PackVendorOption>();
        for (const row of [...pending, ...catalog]) {
          merged.set(row.vendor_id, row);
        }
        setVendorOptions(
          [...merged.values()].sort((a, b) => a.display_name.localeCompare(b.display_name)),
        );
      } catch (error) {
        const failure = resolveQueueLoadFailure(error);
        setPermissionDenied(failure.permissionDenied);
        setVendorLoadError(t("errors.loadVendors"));
      } finally {
        setVendorLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    const handle = window.setTimeout(() => {
      void loadVendors(vendorQuery);
    }, 250);
    return () => window.clearTimeout(handle);
  }, [loadVendors, vendorQuery]);

  const resetPreviewState = useCallback(() => {
    setPreview(null);
    setApplyResult(null);
    setFlowError(null);
    setParseErrorKey(null);
    setParsedRows(null);
  }, []);

  const onFileChange = useCallback(
    (event: React.ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0] ?? null;
      setSelectedFile(file);
      resetPreviewState();
    },
    [resetPreviewState],
  );

  const onDownloadTemplate = useCallback(() => {
    setTemplateBusy(true);
    setFlowError(null);
    try {
      const csv = buildPackTemplateCsv();
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      try {
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = "vergeo5-vendor-listing-pack-template.csv";
        anchor.click();
      } finally {
        URL.revokeObjectURL(url);
      }
    } catch {
      setFlowError(t("errors.template"));
    } finally {
      setTemplateBusy(false);
    }
  }, [t]);

  const readyRowCount = useMemo(() => preview?.rows.filter((row) => row.ok).length ?? 0, [preview]);

  const onPreview = useCallback(async () => {
    if (!selectedVendor || !selectedFile) {
      return;
    }
    setPreviewing(true);
    setFlowError(null);
    setApplyResult(null);
    try {
      const text = await selectedFile.text();
      const parsed = parsePackCsvText(text);
      if (!parsed.ok) {
        setParseErrorKey(parsed.errorKey);
        setParsedRows(null);
        setPreview(null);
        return;
      }
      setParseErrorKey(null);
      setParsedRows(parsed.rows);
      setPreview(await previewVendorListingPack(selectedVendor.vendor_id, parsed.rows));
    } catch (error) {
      const classified = classifyAdminRequestError(error);
      if (classified.kind === "permission") {
        setPermissionDenied(true);
        setFlowError(t("errors.permission"));
      } else {
        setFlowError(t("errors.preview"));
      }
    } finally {
      setPreviewing(false);
    }
  }, [selectedFile, selectedVendor, t]);

  const onApply = useCallback(async () => {
    if (!selectedVendor || !parsedRows || applyLocked.current) {
      return;
    }
    applyLocked.current = true;
    setApplying(true);
    setFlowError(null);
    try {
      const response = await applyVendorListingPack(selectedVendor.vendor_id, parsedRows);
      setApplyResult(response);
      setPreview(null);
      setConfirmOpen(false);
    } catch (error) {
      const classified = classifyAdminRequestError(error);
      setFlowError(classified.kind === "permission" ? t("errors.permission") : t("errors.apply"));
    } finally {
      setApplying(false);
      applyLocked.current = false;
    }
  }, [parsedRows, selectedVendor, t]);

  const draftsHref =
    selectedVendor && applyResult ? buildVendorDraftsHref(locale, selectedVendor.slug) : null;

  return (
    <div className="space-y-4">
      <section
        className={`${glassClass("card")} space-y-3 rounded-lg border border-border p-4`}
        data-testid="vendor-pack-intro"
      >
        <p className="text-sm text-text-2">{t("intro")}</p>
        <p className="text-sm font-medium text-text">{t("safetyNote")}</p>
      </section>

      <section className="space-y-3 rounded-lg border border-border bg-surface p-4">
        <h2 className="text-sm font-semibold text-text">{t("vendor.heading")}</h2>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-text-2">{t("vendor.searchLabel")}</span>
          <input
            type="search"
            className="min-h-11 rounded-md border border-border bg-bg px-3 text-text"
            value={vendorQuery}
            onChange={(event) => setVendorQuery(event.target.value)}
            placeholder={t("vendor.searchPlaceholder")}
            data-testid="vendor-pack-search"
          />
        </label>
        {vendorLoading ? (
          <LoadingBlock label={t("vendor.loading")} />
        ) : vendorLoadError ? (
          <AdminLoadFailure
            permissionDenied={permissionDenied}
            message={vendorLoadError}
            retryLabel={t("retry")}
            onRetry={() => void loadVendors(vendorQuery)}
          />
        ) : (
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-text-2">{t("vendor.selectLabel")}</span>
            <select
              className="min-h-11 rounded-md border border-border bg-bg px-3 text-text"
              value={selectedVendor?.vendor_id ?? ""}
              data-testid="vendor-pack-select"
              onChange={(event) => {
                const vendor = vendorOptions.find((row) => row.vendor_id === event.target.value);
                setSelectedVendor(vendor ?? null);
                resetPreviewState();
              }}
            >
              <option value="">{t("vendor.selectPlaceholder")}</option>
              {vendorOptions.map((vendor) => {
                const selectable = isPackVendorSelectable(vendor.vendor_status);
                return (
                  <option key={vendor.vendor_id} value={vendor.vendor_id} disabled={!selectable}>
                    {selectable
                      ? t("vendor.option", {
                          name: vendor.display_name,
                          status: vendor.vendor_status,
                        })
                      : t("vendor.optionBlocked", {
                          name: vendor.display_name,
                          status: vendor.vendor_status,
                        })}
                  </option>
                );
              })}
            </select>
          </label>
        )}
      </section>

      <section className="space-y-3 rounded-lg border border-border bg-surface p-4">
        <h2 className="text-sm font-semibold text-text">{t("csv.heading")}</h2>
        <p className="text-sm text-text-2">{t("csv.templateHelp")}</p>
        <p className="text-sm text-text-2">{t("csv.photoHelp", { prefix })}</p>
        <button
          type="button"
          className="min-h-11 rounded-md border border-border bg-bg px-4 text-sm font-medium text-text"
          disabled={templateBusy}
          data-testid="vendor-pack-template"
          onClick={onDownloadTemplate}
        >
          {templateBusy ? t("csv.templateDownloading") : t("csv.templateDownload")}
        </button>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-text-2">{t("csv.fileLabel")}</span>
          <input
            type="file"
            accept=".csv,text/csv"
            className="min-h-11 rounded-md border border-border bg-bg px-3 py-2 text-text"
            disabled={!selectedVendor}
            data-testid="vendor-pack-file"
            onChange={onFileChange}
          />
        </label>
        {selectedFile ? (
          <p className="text-sm text-text-2">{t("csv.selected", { name: selectedFile.name })}</p>
        ) : null}
        {parseErrorKey ? (
          <p className="text-sm text-danger" role="alert" data-testid="vendor-pack-parse-error">
            {t(`errors.parse.${parseErrorKey}`)}
          </p>
        ) : null}
        <button
          type="button"
          className="min-h-11 rounded-md bg-primary px-4 text-sm font-semibold text-primary-fg"
          disabled={!selectedVendor || !selectedFile || previewing}
          data-testid="vendor-pack-preview"
          onClick={() => void onPreview()}
        >
          {previewing ? t("preview.running") : t("preview.button")}
        </button>
        {flowError ? (
          <p className="text-sm text-danger" role="alert" data-testid="vendor-pack-flow-error">
            {flowError}
          </p>
        ) : null}
      </section>

      {preview ? (
        <section className="space-y-3" data-testid="vendor-pack-preview-panel">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p
              className="text-sm font-medium text-text"
              role="status"
              data-testid="vendor-pack-preview-summary"
            >
              {t("preview.summary", {
                ok: preview.ok,
                total: preview.total,
              })}
            </p>
            <button
              type="button"
              className="min-h-11 rounded-md bg-primary px-4 text-sm font-semibold text-primary-fg"
              disabled={readyRowCount === 0 || applying}
              data-testid="vendor-pack-open-confirm"
              onClick={() => setConfirmOpen(true)}
            >
              {t("apply.openConfirm")}
            </button>
          </div>
          <PreviewTable preview={preview} parsedRows={parsedRows} t={t} prefix={prefix} />
        </section>
      ) : null}

      {applyResult ? (
        <section className="space-y-3" data-testid="vendor-pack-result-panel">
          <p
            className="text-sm font-medium text-text"
            role="status"
            data-testid="vendor-pack-result-summary"
          >
            {t("result.summary", {
              ok: applyResult.ok,
              rejected: applyResult.rejected,
            })}
          </p>
          {draftsHref ? (
            <a
              href={draftsHref}
              className="text-sm font-medium text-primary underline"
              target="_blank"
              rel="noreferrer"
              data-testid="vendor-pack-drafts-link"
            >
              {t("result.draftsLink")}
            </a>
          ) : (
            <p className="text-sm text-text-2">{t("result.draftsUnavailable")}</p>
          )}
          <PreviewTable
            preview={applyResult}
            parsedRows={parsedRows}
            t={t}
            prefix={prefix}
            showPhotosAttached
          />
        </section>
      ) : null}

      <ConfirmApplyModal
        open={confirmOpen}
        draftCount={readyRowCount}
        vendorName={selectedVendor?.display_name ?? ""}
        pending={applying}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => void onApply()}
      />
    </div>
  );
}

function PreviewTable({
  preview,
  parsedRows,
  t,
  prefix,
  showPhotosAttached = false,
}: {
  preview: VendorPackResponse;
  parsedRows: Record<string, string>[] | null;
  t: ReturnType<typeof useTranslations<"admin.vendorListingPack">>;
  prefix: string;
  showPhotosAttached?: boolean;
}) {
  return (
    <div className="overflow-x-auto rounded-lg border border-border bg-surface">
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="bg-bg">
          <tr>
            <th className="px-3 py-2 font-semibold text-text">{t("table.row")}</th>
            <th className="px-3 py-2 font-semibold text-text">{t("table.sku")}</th>
            <th className="px-3 py-2 font-semibold text-text">{t("table.status")}</th>
            <th className="px-3 py-2 font-semibold text-text">{t("table.photos")}</th>
            <th className="px-3 py-2 font-semibold text-text">{t("table.details")}</th>
          </tr>
        </thead>
        <tbody>
          {preview.rows.map((row) => {
            const liveBlocked = isLiveListingBlocked(row.errors);
            return (
              <tr key={row.row} className="border-t border-border align-top">
                <td className="px-3 py-2 font-mono text-text">{row.row}</td>
                <td className="px-3 py-2 text-text">{row.sku ?? "—"}</td>
                <td className="px-3 py-2">
                  {row.ok ? (
                    <span className="text-success">{t("table.ok")}</span>
                  ) : liveBlocked ? (
                    <span className="font-medium text-danger">{t("table.blockedLive")}</span>
                  ) : (
                    <span className="text-danger">{t("table.error")}</span>
                  )}
                </td>
                <td className="px-3 py-2 text-xs text-text-2">
                  <span className="font-mono break-all">
                    {parsedRows?.[row.row - 1]?.photo_public_ids?.trim() || t("table.noPhotos")}
                  </span>
                  <span className="mt-1 block text-text-2">
                    {t("table.photoPrefix", { prefix })}
                  </span>
                  {showPhotosAttached && row.ok ? (
                    <span className="mt-1 block">
                      {t("table.photosAttached", { count: row.photos_attached ?? 0 })}
                    </span>
                  ) : null}
                </td>
                <td className="px-3 py-2 text-text-2">
                  {row.errors.length > 0 ? row.errors.join("; ") : t("table.readyDraft")}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
