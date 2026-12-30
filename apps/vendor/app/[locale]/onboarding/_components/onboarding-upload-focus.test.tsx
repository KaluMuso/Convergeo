import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { KycDocsStep } from "./kyc-docs-step";

const kycLabels = {
  heading: "Check your ID",
  intro: "Intro",
  nrcLabel: "NRC photo",
  nrcHelp: "NRC help",
  selfieLabel: "Face photo",
  selfieHelp: "Selfie help",
  legalNameLabel: "Legal name",
  legalNamePlaceholder: "Name",
  legalNameHelp: "Must match MoMo",
  momoLabel: "MoMo",
  momoPlaceholder: "09…",
  momoHelp: "MTN or Airtel",
  continue: "Continue",
  uploading: "Uploading",
  capture: "Take photo",
  retake: "Retake",
  usePhoto: "Use photo",
  uploadInstead: "Upload instead",
  cameraUnavailable: "No camera",
  cameraError: "Camera error",
  invalidFileType: "Bad type",
  fileTooLarge: "Too large",
  imageEncodeFailed: "Encode failed",
  imageBlurry: "Blurry",
  uploadFailed: "Upload failed",
  uploaded: "Saved",
  nrcDone: "NRC saved",
  selfieDone: "Selfie saved",
  required: "Please fill this in",
  invalidPhone: "Invalid phone",
  continueGateLead: "Complete these to continue:",
  continueGateNrc: "Add your NRC photo",
  continueGateSelfie: "Add a photo of your face",
  continueGateLegalName: "Enter your full name",
  continueGateMomo: "Enter your MoMo number",
  quality: {
    heading: "Tips",
    light: "Light",
    steady: "Steady",
    frame: "Frame",
    face: "Face",
  },
};

vi.mock("./kyc-upload-help", () => ({ KycUploadHelp: () => null }));
vi.mock("./image-quality-hints", () => ({ ImageQualityHints: () => null }));

vi.mock("./doc-capture", () => ({
  DocCapture: ({
    primaryCaptureButtonId,
    disabled,
    onCapture,
  }: {
    primaryCaptureButtonId?: string;
    disabled?: boolean;
    onCapture: (file: File) => void;
  }) => (
    <button
      type="button"
      id={primaryCaptureButtonId}
      disabled={disabled}
      onClick={() => onCapture(new File(["x"], "doc.jpg", { type: "image/jpeg" }))}
    >
      Take photo
    </button>
  ),
}));

function KycDocsHarness({
  onUpload,
  initialNrcPath = null as string | null,
  initialSelfiePath = null as string | null,
  initialLegalName = "",
  initialMomo = "",
}: {
  onUpload: (docType: "nrc" | "selfie", file: File) => Promise<string>;
  initialNrcPath?: string | null;
  initialSelfiePath?: string | null;
  initialLegalName?: string;
  initialMomo?: string;
}) {
  const [nrcPath, setNrcPath] = useState(initialNrcPath);
  const [selfiePath, setSelfiePath] = useState(initialSelfiePath);
  const [legalName, setLegalName] = useState(initialLegalName);
  const [momoPhone, setMomoPhone] = useState(initialMomo);

  return (
    <KycDocsStep
      stepEnterKey={0}
      momoPhone={momoPhone}
      legalName={legalName}
      nrcPath={nrcPath}
      selfiePath={selfiePath}
      onMomoPhoneChange={setMomoPhone}
      onLegalNameChange={setLegalName}
      onNrcUploaded={setNrcPath}
      onSelfieUploaded={setSelfiePath}
      onContinue={() => undefined}
      onUpload={onUpload}
      labels={kycLabels}
    />
  );
}

function nrcTakePhotoButton(): HTMLElement {
  const group = screen.getByRole("group", { name: "NRC photo" });
  return within(group).getByRole("button", { name: "Take photo" });
}

function selfieTakePhotoButton(): HTMLElement {
  const group = screen.getByRole("group", { name: "Face photo" });
  return within(group).getByRole("button", { name: "Take photo" });
}

describe("KYC upload focus", () => {
  afterEach(cleanup);

  it("focuses the face photo control after NRC upload finishes while captures stay disabled", async () => {
    let resolveUpload: ((path: string) => void) | null = null;
    const onUpload = vi.fn(
      () =>
        new Promise<string>((resolve) => {
          resolveUpload = resolve;
        }),
    );

    render(<KycDocsHarness onUpload={onUpload} />);

    fireEvent.click(nrcTakePhotoButton());

    await waitFor(() => expect(onUpload).toHaveBeenCalledWith("nrc", expect.any(File)));
    expect(selfieTakePhotoButton()).toHaveProperty("disabled", true);

    resolveUpload!("kyc/demo/nrc.jpg");

    await waitFor(() => expect(selfieTakePhotoButton()).toHaveProperty("disabled", false));
    expect(document.activeElement).toBe(selfieTakePhotoButton());
    expect(document.activeElement).not.toBe(document.body);
  });

  it("focuses the upload alert after a failed upload and the face button after a retry", async () => {
    const onUpload = vi
      .fn()
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce("kyc/demo/nrc.jpg");

    render(<KycDocsHarness onUpload={onUpload} />);

    fireEvent.click(nrcTakePhotoButton());

    const alert = await screen.findByRole("alert");
    await waitFor(() => expect(document.activeElement).toBe(alert));
    expect(alert.textContent).toContain("Upload failed");

    fireEvent.click(nrcTakePhotoButton());

    await waitFor(() => expect(onUpload).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(selfieTakePhotoButton()).toHaveProperty("disabled", false));
    expect(document.activeElement).toBe(selfieTakePhotoButton());
  });

  it("focuses the legal name field after selfie upload when the name is still missing", async () => {
    const onUpload = vi.fn().mockResolvedValue("kyc/demo/selfie.jpg");

    render(
      <KycDocsHarness onUpload={onUpload} initialNrcPath="kyc/demo/nrc.jpg" initialLegalName="" />,
    );

    const legalNameInput = screen.getByLabelText("Legal name");
    expect(legalNameInput).not.toBe(document.activeElement);

    fireEvent.click(selfieTakePhotoButton());
    await waitFor(() => expect(onUpload).toHaveBeenCalledWith("selfie", expect.any(File)));
    await waitFor(() => expect(document.activeElement).toBe(legalNameInput));
    expect(document.activeElement).not.toBe(document.body);
  });

  it("focuses Continue only after the last photo upload completes when the form is already valid", async () => {
    const onUpload = vi.fn().mockResolvedValue("kyc/demo/selfie.jpg");

    render(
      <KycDocsHarness
        onUpload={onUpload}
        initialNrcPath="kyc/demo/nrc.jpg"
        initialLegalName="Chanda Mwansa"
        initialMomo="0977123456"
      />,
    );

    fireEvent.click(selfieTakePhotoButton());
    await waitFor(() => expect(onUpload).toHaveBeenCalledWith("selfie", expect.any(File)));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Continue" })),
    );
  });
});
