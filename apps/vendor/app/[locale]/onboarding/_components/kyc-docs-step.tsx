"use client";

import { useEffect, useId, useRef, useState } from "react";

import { isValidZmMobile, normalizeZmPhone } from "../_lib/kyc-client";
import { Button, FormField, Input, Spinner } from "../_lib/ui";
import { useStepHeadingFocus } from "../_lib/use-step-heading-focus";

import { ContinueGate } from "./continue-gate";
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
    uploaded: string;
    nrcDone: string;
    selfieDone: string;
    required: string;
    invalidPhone: string;
    continueGateLead: string;
    continueGateNrc: string;
    continueGateSelfie: string;
    continueGateLegalName: string;
    continueGateMomo: string;
    quality: {
      heading: string;
      light: string;
      steady: string;
      frame: string;
      face: string;
    };
  };
  stepEnterKey: string | number;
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
  onContinue,
  onUpload,
  labels,
  stepEnterKey,
}: KycDocsStepProps) {
  const headingRef = useStepHeadingFocus(stepEnterKey);
  const continueGateId = useId();
  const legalNameFieldId = useId();
  const selfieCaptureButtonId = useId();
  const nrcLegendId = useId();
  const selfieLegendId = useId();
  const uploadAlertId = useId();
  const continueButtonId = useId();

  const pendingFocusAfterUploadRef = useRef<KycDocType | null>(null);
  const pendingFocusAfterUploadErrorRef = useRef<KycDocType | null>(null);

  const [uploading, setUploading] = useState<KycDocType | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [touched, setTouched] = useState({ legalName: false, momo: false });
  const [attemptedContinue, setAttemptedContinue] = useState(false);

  const needsNrc = !rejectedDocs || rejectedDocs.includes("nrc");
  const needsSelfie = !rejectedDocs || rejectedDocs.includes("selfie");

  const nrcMissing = needsNrc && !nrcPath;
  const selfieMissing = needsSelfie && !selfiePath;
  const legalNameMissing = legalName.trim().length < 2;
  const momoEmpty = !momoPhone.trim();
  const momoInvalid = !momoEmpty && !isValidZmMobile(normalizeZmPhone(momoPhone));

  const phoneError =
    (attemptedContinue || touched.momo) && momoEmpty
      ? labels.required
      : (attemptedContinue || touched.momo) && momoInvalid
        ? labels.invalidPhone
        : undefined;

  const legalNameError =
    (attemptedContinue || touched.legalName) && legalNameMissing ? labels.required : undefined;

  const canContinue =
    !nrcMissing &&
    !selfieMissing &&
    !legalNameMissing &&
    !momoEmpty &&
    !momoInvalid &&
    uploading === null;

  const gateReasons: string[] = [];
  if (nrcMissing) {
    gateReasons.push(labels.continueGateNrc);
  }
  if (selfieMissing) {
    gateReasons.push(labels.continueGateSelfie);
  }
  if (legalNameMissing) {
    gateReasons.push(labels.continueGateLegalName);
  }
  if (momoEmpty || momoInvalid) {
    gateReasons.push(labels.continueGateMomo);
  }

  const gateVisible =
    !canContinue &&
    (attemptedContinue || touched.legalName || touched.momo) &&
    gateReasons.length > 0;

  const focusCaptureControl = (captureButtonId: string | undefined, legendId: string) => {
    const button = captureButtonId ? document.getElementById(captureButtonId) : null;
    if (button instanceof HTMLButtonElement && !button.disabled) {
      button.focus({ preventScroll: true });
      return;
    }
    document.getElementById(legendId)?.focus({ preventScroll: true });
  };

  const focusAfterUpload = (docType: KycDocType) => {
    if (docType === "nrc" && needsSelfie && !selfiePath) {
      focusCaptureControl(selfieCaptureButtonId, selfieLegendId);
      return;
    }
    if (docType === "selfie" && !selfieMissing && !legalNameMissing && !momoEmpty && !momoInvalid) {
      const continueBtn = document.getElementById(continueButtonId);
      if (continueBtn instanceof HTMLButtonElement && !continueBtn.disabled) {
        continueBtn.focus({ preventScroll: true });
        return;
      }
    }
    document.getElementById(legalNameFieldId)?.focus({ preventScroll: true });
  };

  const focusAfterUploadError = (docType: KycDocType) => {
    const alert = document.getElementById(uploadAlertId);
    if (alert) {
      alert.focus({ preventScroll: true });
      return;
    }
    if (docType === "nrc") {
      focusCaptureControl(undefined, nrcLegendId);
      return;
    }
    focusCaptureControl(selfieCaptureButtonId, selfieLegendId);
  };

  useEffect(() => {
    if (uploading !== null) {
      return;
    }

    const successDoc = pendingFocusAfterUploadRef.current;
    if (successDoc) {
      if (successDoc === "nrc" && nrcMissing) {
        return;
      }
      if (successDoc === "selfie" && selfieMissing) {
        return;
      }
      pendingFocusAfterUploadRef.current = null;
      focusAfterUpload(successDoc);
      return;
    }

    const errorDoc = pendingFocusAfterUploadErrorRef.current;
    if (errorDoc) {
      pendingFocusAfterUploadErrorRef.current = null;
      focusAfterUploadError(errorDoc);
    }
  }, [
    uploading,
    nrcMissing,
    selfieMissing,
    needsSelfie,
    selfiePath,
    legalNameMissing,
    momoEmpty,
    momoInvalid,
  ]);

  const handleUpload = async (docType: KycDocType, file: File) => {
    setUploadError(null);
    pendingFocusAfterUploadRef.current = null;
    pendingFocusAfterUploadErrorRef.current = null;
    setUploading(docType);
    try {
      const path = await onUpload(docType, file);
      if (docType === "nrc") {
        onNrcUploaded(path);
      } else {
        onSelfieUploaded(path);
      }
      pendingFocusAfterUploadRef.current = docType;
    } catch {
      setUploadError(labels.uploadFailed);
      pendingFocusAfterUploadErrorRef.current = docType;
    } finally {
      setUploading(null);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    setAttemptedContinue(true);
    setTouched({ legalName: true, momo: true });
    if (!canContinue) {
      return;
    }
    onContinue();
  };

  return (
    <form className="flex flex-col gap-4" onSubmit={handleSubmit}>
      <header className="space-y-1">
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="font-display text-h3 text-display-ink outline-none focus-visible:shadow-focusRing"
        >
          {labels.heading}
        </h1>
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
          <fieldset className="m-0 flex flex-col gap-3 border-0 p-0">
            <legend
              id={nrcLegendId}
              tabIndex={-1}
              className="font-medium text-text outline-none focus-visible:shadow-focusRing"
            >
              {labels.nrcLabel}
            </legend>
            <p className="text-sm text-text-2">{labels.nrcHelp}</p>
            <DocCapture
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
          </fieldset>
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
          <fieldset className="m-0 flex flex-col gap-3 border-0 p-0">
            <legend
              id={selfieLegendId}
              tabIndex={-1}
              className="font-medium text-text outline-none focus-visible:shadow-focusRing"
            >
              {labels.selfieLabel}
            </legend>
            <p className="text-sm text-text-2">{labels.selfieHelp}</p>
            <DocCapture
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
              primaryCaptureButtonId={selfieCaptureButtonId}
              onCapture={(file) => void handleUpload("selfie", file)}
            />
          </fieldset>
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
          id={legalNameFieldId}
          type="text"
          autoComplete="name"
          value={legalName}
          onChange={(event: ChangeEvent<HTMLInputElement>) => onLegalNameChange(event.target.value)}
          onBlur={() => setTouched((prev) => ({ ...prev, legalName: true }))}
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
          onBlur={() => setTouched((prev) => ({ ...prev, momo: true }))}
          placeholder={labels.momoPlaceholder}
          error={Boolean(phoneError)}
        />
      </FormField>

      {uploadError ? (
        <p
          id={uploadAlertId}
          role="alert"
          tabIndex={-1}
          className="text-sm text-danger outline-none focus-visible:shadow-focusRing"
        >
          {uploadError}
        </p>
      ) : null}

      <ContinueGate
        id={continueGateId}
        lead={labels.continueGateLead}
        reasons={gateReasons}
        visible={gateVisible}
      />

      <Button
        id={continueButtonId}
        type="submit"
        className="w-full"
        loading={uploading !== null}
        loadingLabel={labels.uploading}
        disabled={uploading !== null}
        aria-describedby={gateVisible ? continueGateId : undefined}
      >
        {labels.continue}
      </Button>
    </form>
  );
}
