// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./doc-capture", () => ({
  DocCapture: ({ label, onCapture }: { label: string; onCapture: (file: File) => void }) => (
    <div>
      <p>{label}</p>
      <button
        type="button"
        onClick={() => onCapture(new File(["x"], "id.jpg", { type: "image/jpeg" }))}
      >
        Use this photo
      </button>
    </div>
  ),
}));

vi.mock("./kyc-upload-help", () => ({
  KycUploadHelp: () => null,
}));

vi.mock("./image-quality-hints", () => ({
  ImageQualityHints: () => null,
}));

afterEach(() => cleanup());

import { KycDocsStep } from "./kyc-docs-step";

const labels = {
  heading: "ID",
  intro: "Photos",
  nrcLabel: "NRC",
  nrcHelp: "NRC help",
  selfieLabel: "Selfie",
  selfieHelp: "Selfie help",
  legalNameLabel: "Name",
  legalNamePlaceholder: "",
  legalNameHelp: "",
  momoLabel: "MoMo",
  momoPlaceholder: "",
  momoHelp: "",
  continue: "Continue",
  uploading: "Uploading",
  capture: "Capture",
  retake: "Retake",
  usePhoto: "Use",
  uploadInstead: "Upload",
  cameraUnavailable: "No camera",
  cameraError: "Camera error",
  invalidFileType: "Bad type",
  fileTooLarge: "Too big",
  imageEncodeFailed: "Encode",
  imageBlurry: "Blurry",
  uploadFailed: "Upload failed",
  retryPhoto: "Try again",
  uploaded: "Saved",
  nrcDone: "NRC saved",
  selfieDone: "Selfie saved",
  required: "Required",
  invalidPhone: "Bad phone",
  quality: {
    heading: "Tips",
    light: "Light",
    steady: "Steady",
    frame: "Frame",
    face: "Face",
  },
};

describe("KycDocsStep upload retry", () => {
  it("lets the seller retake after Use this photo when upload fails", async () => {
    const onUpload = vi.fn().mockRejectedValue(new Error("network"));
    const onNrcCleared = vi.fn();

    render(
      <KycDocsStep
        momoPhone="0977123456"
        legalName="Chanda Mwansa"
        nrcPath={null}
        selfiePath={null}
        onMomoPhoneChange={() => {}}
        onLegalNameChange={() => {}}
        onNrcUploaded={() => {}}
        onSelfieUploaded={() => {}}
        onNrcCleared={onNrcCleared}
        onContinue={() => {}}
        onUpload={onUpload}
        labels={labels}
      />,
    );

    fireEvent.click(screen.getAllByRole("button", { name: "Use this photo" })[0]!);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(labels.uploadFailed);
    });
    expect(onNrcCleared).toHaveBeenCalledOnce();
    expect(onUpload).toHaveBeenCalledOnce();

    fireEvent.click(screen.getByRole("button", { name: labels.retryPhoto }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Use this photo" }).length).toBeGreaterThan(0);
  });

  it("keeps the typed name and Mobile Money number when an upload fails", async () => {
    const onUpload = vi.fn().mockRejectedValue(new Error("network"));
    const onMomoPhoneChange = vi.fn();
    const onLegalNameChange = vi.fn();

    render(
      <KycDocsStep
        momoPhone="0977123456"
        legalName="Chanda Mwansa"
        nrcPath={null}
        selfiePath={null}
        onMomoPhoneChange={onMomoPhoneChange}
        onLegalNameChange={onLegalNameChange}
        onNrcUploaded={() => {}}
        onSelfieUploaded={() => {}}
        onNrcCleared={() => {}}
        onContinue={() => {}}
        onUpload={onUpload}
        labels={labels}
      />,
    );

    fireEvent.click(screen.getAllByRole("button", { name: "Use this photo" })[0]!);
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());

    expect(screen.getByDisplayValue("Chanda Mwansa")).toBeInTheDocument();
    expect(screen.getByDisplayValue("0977123456")).toBeInTheDocument();
    expect(onLegalNameChange).not.toHaveBeenCalled();
    expect(onMomoPhoneChange).not.toHaveBeenCalled();
  });
});
