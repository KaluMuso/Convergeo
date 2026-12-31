import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BUSINESS_ARCHETYPES } from "../_lib/types";

import { BusinessBasicsStep } from "./business-basics-step";
import { KycDocsStep } from "./kyc-docs-step";

const businessLabels = {
  heading: "Your shop",
  intro: "Intro",
  nameLabel: "Business name",
  namePlaceholder: "Name",
  categoryLabel: "Category",
  categoryPlaceholder: "Pick category",
  categories: {
    electronics: "Electronics",
    home: "Home",
    fashion_beauty: "Fashion",
    services: "Services",
    groceries: "Groceries",
    other: "Other",
  },
  archetypeLabel: "Archetype",
  archetypePlaceholder: "Pick archetype",
  archetypes: Object.fromEntries(BUSINESS_ARCHETYPES.map((k) => [k, `label-${k}`])) as Record<
    (typeof BUSINESS_ARCHETYPES)[number],
    string
  >,
  continue: "Continue",
  saving: "Saving",
  required: "Please fill this in",
  continueGateLead: "Complete these to continue:",
  continueGateBusinessName: "Add your business or shop name",
  continueGateArchetype: "Choose what kind of business you are",
  continueGateCategory: "Choose what you mostly sell",
};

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

vi.mock("./doc-capture", () => ({
  DocCapture: ({
    primaryCaptureButtonId,
    onCapture,
  }: {
    primaryCaptureButtonId?: string;
    onCapture: (file: File) => void;
  }) => (
    <button
      type="button"
      id={primaryCaptureButtonId}
      onClick={() => onCapture(new File(["x"], "doc.jpg", { type: "image/jpeg" }))}
    >
      Take photo
    </button>
  ),
}));

vi.mock("./kyc-upload-help", () => ({ KycUploadHelp: () => null }));
vi.mock("./image-quality-hints", () => ({ ImageQualityHints: () => null }));

describe("onboarding step accessibility", () => {
  afterEach(cleanup);

  it("shows required copy only after Continue is tried on business basics", () => {
    render(
      <BusinessBasicsStep
        stepEnterKey={0}
        businessName=""
        businessCategory=""
        businessArchetype=""
        onBusinessNameChange={() => undefined}
        onBusinessCategoryChange={() => undefined}
        onBusinessArchetypeChange={() => undefined}
        onContinue={() => undefined}
        labels={businessLabels}
      />,
    );

    expect(screen.queryByText("Please fill this in")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getAllByText("Please fill this in").length).toBeGreaterThan(0);
    expect(screen.getByTestId("onboarding-continue-gate")).toBeTruthy();
  });

  it("focuses the step heading when the business step mounts", () => {
    render(
      <BusinessBasicsStep
        stepEnterKey={1}
        businessName="Shop"
        businessCategory="electronics"
        businessArchetype="market_trader"
        onBusinessNameChange={() => undefined}
        onBusinessCategoryChange={() => undefined}
        onBusinessArchetypeChange={() => undefined}
        onContinue={() => undefined}
        labels={businessLabels}
      />,
    );

    expect(document.activeElement).toBe(
      screen.getByRole("heading", { level: 1, name: "Your shop" }),
    );
  });

  it("groups each document and announces failed uploads on the KYC step", async () => {
    const onUpload = vi.fn().mockRejectedValue(new Error("network"));

    render(
      <KycDocsStep
        stepEnterKey={0}
        momoPhone=""
        legalName=""
        nrcPath={null}
        selfiePath={null}
        onMomoPhoneChange={() => undefined}
        onLegalNameChange={() => undefined}
        onNrcUploaded={() => undefined}
        onSelfieUploaded={() => undefined}
        onContinue={() => undefined}
        onUpload={onUpload}
        labels={kycLabels}
      />,
    );

    expect(screen.getByRole("group", { name: "NRC photo" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Face photo" })).toBeTruthy();

    fireEvent.click(screen.getAllByRole("button", { name: "Take photo" })[0]!);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Upload failed"));
  });

  it("does not show MoMo required text until the field is touched or Continue is tried", () => {
    render(
      <KycDocsStep
        stepEnterKey={0}
        momoPhone=""
        legalName="Chanda Mwansa"
        nrcPath="kyc/nrc.jpg"
        selfiePath="kyc/selfie.jpg"
        onMomoPhoneChange={() => undefined}
        onLegalNameChange={() => undefined}
        onNrcUploaded={() => undefined}
        onSelfieUploaded={() => undefined}
        onContinue={() => undefined}
        onUpload={vi.fn()}
        labels={kycLabels}
      />,
    );

    expect(screen.queryByText("Please fill this in")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByText("Please fill this in")).toBeTruthy();
  });
});
