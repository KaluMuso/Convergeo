"use client";

import { useState } from "react";

import { isValidZmMobile, normalizeZmPhone } from "../_lib/kyc-client";
import { Button, FormField, Input, Spinner } from "../_lib/ui";

import { DocCapture } from "./doc-capture";
import { ImageQualityHints } from "./image-quality-hints";
import { KycUploadHelp } from "./kyc-upload-help";

import type { KycDocType } from "../_lib/types";
import type { ChangeEvent, FormEvent } from "react";

type KycDocsStepProps = {
  momoPhone: string;
  legalName: string;
  nrcPath: string | null;
  selfiePath: string | null;
  rejectedDocs?: KycDocType[] | null;
  onMomoPhoneChange: (value: string) => void;
  onLegalNameChange: (value: string) => void;
  onNrcUploaded: (path: string) => void;
  onSelfieUploaded: (path: string) => void;
  onNrcCleared?: () => void;
  onSelfieCleared?: () => void;
  onContinue: () => void;
  onUpload: (docType: KycDocType, file: File) => Promise<string>;
  labels: {
    heading: string;
    intro: string;
    nrcLabel: string;
    nrcHelp: string;
    selfieLabel: string;
    selfieHelp: string;
    legalNameLabel: string;
    legalNamePlaceholder: string;
    legalNameHelp: string;
    momoLabel: string;
    momoPlaceholder: string;
    momoHelp: string;
    continue: string;
    uploading: string;
    capture: string;
    retake: string;
    usePhoto: string;
    uploadInstead: string;
    cameraUnavailable: string;
    cameraError: string;
    invalidFileType: string;
    fileTooLarge: string;
    imageEncodeFailed: string;
    imageBlurry: string;
    uploadFailed: string;
    retryPhoto: string;
    uploaded: string;
    nrcDone: string;
    selfieDone: string;
    required: string;
    invalidPhone: string;
    quality: {
      heading: string;
      light: string;
      steady: string;
      frame: string;
      face: string;
    };
  };
};

export function KycDocsStep({
  momoPhone,
  legalName,
  nrcPath,
  selfiePath,
  rejectedDocs = null,
  onMomoPhoneChange,
  onLegalNameChange,
  onNrcUploaded,
  onSelfieUploaded,
  onNrcCleared,
  onSelfieCleared,
  onContinue,
  onUpload,
  labels,
}: KycDocsStepProps) {
  const [uploading, setUploading] = useState<KycDocType | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [nrcCaptureKey, setNrcCaptureKey] = useState(0);
  const [selfieCaptureKey, setSelfieCaptureKey] = useState(0);
  const [failedDocType, setFailedDocType] = useState<KycDocType | null>(null);

  const needsNrc = !rejectedDocs || rejectedDocs.includes("nrc");
  const needsSelfie = !rejectedDocs || rejectedDocs.includes("selfie");

  const phoneError = !momoPhone.trim()
    ? labels.required
    : !isValidZmMobile(normalizeZmPhone(momoPhone))
      ? labels.invalidPhone
      : undefined;

  const legalNameError = legalName.trim().length < 2 ? labels.required : undefined;

  const canContinue =
    (!needsNrc || Boolean(nrcPath)) &&
    (!needsSelfie || Boolean(selfiePath)) &&
    !phoneError &&
    !legalNameError &&
    !uploading;

  const resetCapture = (docType: KycDocType) => {
    if (docType === "nrc") {
      onNrcCleared?.();
      setNrcCaptureKey((value) => value + 1);
    } else {
      onSelfieCleared?.();
      setSelfieCaptureKey((value) => value + 1);
    }
  };

  const handleUpload = async (docType: KycDocType, file: File) => {
    setUploadError(null);
    setUploading(docType);
    try {
      const path = await onUpload(docType, file);
      if (docType === "nrc") {
        onNrcUploaded(path);
      } else {
        onSelfieUploaded(path);
      }
    } catch {
      setUploadError(labels.uploadFailed);
      setFailedDocType(docType);
      resetCapture(docType);
    } finally {
      setUploading(null);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!canContinue) {
      return;
    }
    onContinue();
  };

  return (
    <form className="flex flex-col gap-4" onSubmit={handleSubmit}>
      <header className="space-y-1">
        <h1 className="font-display text-h3 text-display-ink">{labels.heading}</h1>
        <p className="text-sm text-text-2">{labels.intro}</p>
      </header>

      <KycUploadHelp />
      <ImageQualityHints {...labels.quality} />

      {needsNrc ? (
        <div className="relative">
          {uploading === "nrc" ? (
            <div className="absolute inset-0 z-10 flex items-center justify-center rounded bg-surface/80">
              <Spinner label={labels.uploading} />
            </div>
          ) : null}
          <DocCapture
            key={nrcCaptureKey}
            label={labels.nrcLabel}
            helpText={labels.nrcHelp}
            captureLabel={labels.capture}
            retakeLabel={labels.retake}
            usePhotoLabel={labels.usePhoto}
            uploadInsteadLabel={labels.uploadInstead}
            cameraUnavailableLabel={labels.cameraUnavailable}
            cameraErrorLabel={labels.cameraError}
            invalidFileTypeLabel={labels.invalidFileType}
            fileTooLargeLabel={labels.fileTooLarge}
            imageEncodeFailedLabel={labels.imageEncodeFailed}
            imageBlurryLabel={labels.imageBlurry}
            facingMode="environment"
            disabled={uploading !== null}
            onCapture={(file) => void handleUpload("nrc", file)}
          />
          {nrcPath ? (
            <p className="mt-1 text-xs text-success" aria-live="polite">
              {labels.nrcDone}
            </p>
          ) : null}
        </div>
      ) : null}

      {needsSelfie ? (
        <div className="relative">
          {uploading === "selfie" ? (
            <div className="absolute inset-0 z-10 flex items-center justify-center rounded bg-surface/80">
              <Spinner label={labels.uploading} />
            </div>
          ) : null}
          <DocCapture
            key={selfieCaptureKey}
            label={labels.selfieLabel}
            helpText={labels.selfieHelp}
            captureLabel={labels.capture}
            retakeLabel={labels.retake}
            usePhotoLabel={labels.usePhoto}
            uploadInsteadLabel={labels.uploadInstead}
            cameraUnavailableLabel={labels.cameraUnavailable}
            cameraErrorLabel={labels.cameraError}
            invalidFileTypeLabel={labels.invalidFileType}
            fileTooLargeLabel={labels.fileTooLarge}
            imageEncodeFailedLabel={labels.imageEncodeFailed}
            imageBlurryLabel={labels.imageBlurry}
            facingMode="user"
            disabled={uploading !== null}
            onCapture={(file) => void handleUpload("selfie", file)}
          />
          {selfiePath ? (
            <p className="mt-1 text-xs text-success" aria-live="polite">
              {labels.selfieDone}
            </p>
          ) : null}
        </div>
      ) : null}

      <FormField
        label={labels.legalNameLabel}
        helpText={labels.legalNameHelp}
        errorMessage={legalNameError}
      >
        <Input
          type="text"
          autoComplete="name"
          value={legalName}
          onChange={(event: ChangeEvent<HTMLInputElement>) => onLegalNameChange(event.target.value)}
          placeholder={labels.legalNamePlaceholder}
          error={Boolean(legalNameError)}
        />
      </FormField>

      <FormField label={labels.momoLabel} helpText={labels.momoHelp} errorMessage={phoneError}>
        <Input
          type="tel"
          inputMode="tel"
          autoComplete="tel"
          value={momoPhone}
          onChange={(event: ChangeEvent<HTMLInputElement>) => onMomoPhoneChange(event.target.value)}
          placeholder={labels.momoPlaceholder}
          error={Boolean(phoneError)}
        />
      </FormField>

      {uploadError ? (
        <div className="flex flex-col gap-2 rounded bg-danger/10 px-3 py-2" role="alert">
          <p className="text-sm text-danger">{uploadError}</p>
          <button
            type="button"
            className="min-h-11 self-start text-sm font-medium text-primary underline"
            onClick={() => {
              if (!failedDocType || uploading) {
                return;
              }
              setUploadError(null);
              resetCapture(failedDocType);
              setFailedDocType(null);
            }}
          >
            {labels.retryPhoto}
          </button>
        </div>
      ) : null}

      <Button
        type="submit"
        className="w-full"
        loading={uploading !== null}
        loadingLabel={labels.uploading}
        disabled={!canContinue}
      >
        {labels.continue}
      </Button>
    </form>
  );
}
