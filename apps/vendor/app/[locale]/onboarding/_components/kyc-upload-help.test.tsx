// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { KycUploadHelp } from "./kyc-upload-help";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) =>
    values ? `${key}:${JSON.stringify(values)}` : key,
}));

describe("KycUploadHelp", () => {
  it("renders help sections", () => {
    render(<KycUploadHelp />);
    expect(screen.getByTestId("kyc-upload-help")).toBeInTheDocument();
    expect(screen.getByText("onboarding.kyc.help.heading")).toBeInTheDocument();
    expect(screen.getByText("onboarding.kyc.help.docs.nrc.title")).toBeInTheDocument();
  });
});
