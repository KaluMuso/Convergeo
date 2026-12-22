import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PhotoDraftPanel, type PhotoDraftClient, type PhotoDraftLabels } from "./photo-draft-panel";

vi.mock("../../_components/image-manager", () => ({
  downscaleImageFile: vi.fn(async (f: File) => f),
  uploadToCloudinaryWithProgress: vi.fn(async () => ({
    public_id: "listings/v/abc",
  })),
}));

const labels: PhotoDraftLabels = {
  button: "Fill details from a photo",
  disclosure: "Your photo is sent to an AI service only when you tap this button.",
  working: "Working",
  failed: "Failed",
  proposalHeading: "Suggested details",
  categoryHint: "Looks like: {category}",
  use: "Use these details",
  dismiss: "Not now",
  descriptionButton: "Suggest a description",
  descriptionHeading: "Suggested description",
  descriptionUse: "Use this description",
};

function makeClient(
  features: Record<string, boolean>,
  overrides: Record<string, unknown> = {},
): PhotoDraftClient {
  return {
    aiMediaFeatures: vi.fn(async () => features),
    signListingUpload: vi.fn(async () => ({ size: 1 })),
    photoDraft: vi.fn(async () => ({
      suggestion_id: "s1",
      name: "Blue bottle",
      category: "Home",
      brand: "Acme",
      spec: { Capacity: "20L" },
      variant_groups: [],
    })),
    suggestDescription: vi.fn(),
    decideSuggestion: vi.fn(async () => ({})),
    ...overrides,
  } as unknown as PhotoDraftClient;
}

afterEach(cleanup);

describe("PhotoDraftPanel", () => {
  it("renders nothing while the flag is off", async () => {
    const client = makeClient({ ai_photo_listing: false });
    const { container } = render(
      <PhotoDraftPanel
        client={client}
        labels={labels}
        currentName=""
        onApply={vi.fn()}
        onApplyDescription={vi.fn()}
      />,
    );
    await waitFor(() => expect(client.aiMediaFeatures).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("never calls the AI before the shop picks a photo, and applies only on accept", async () => {
    const client = makeClient({ ai_photo_listing: true });
    const onApply = vi.fn();
    render(
      <PhotoDraftPanel
        client={client}
        labels={labels}
        currentName=""
        onApply={onApply}
        onApplyDescription={vi.fn()}
      />,
    );
    await screen.findByText(labels.disclosure);
    expect(client.photoDraft).not.toHaveBeenCalled();
    const input = screen.getByTestId("photo-draft-input");
    fireEvent.change(input, {
      target: { files: [new File(["x"], "p.jpg", { type: "image/jpeg" })] },
    });
    await screen.findByText("Suggested details");
    expect(onApply).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Use these details"));
    expect(onApply).toHaveBeenCalledWith({
      name: "Blue bottle",
      brand: "Acme",
      details: [{ name: "Capacity", value: "20L" }],
    });
    expect(client.decideSuggestion).toHaveBeenCalledWith("s1", "accepted");
  });

  it("shows a plain message when the AI call fails and applies nothing", async () => {
    const client = makeClient(
      { ai_photo_listing: true },
      { photoDraft: vi.fn(async () => Promise.reject(new Error("429"))) },
    );
    const onApply = vi.fn();
    render(
      <PhotoDraftPanel
        client={client}
        labels={labels}
        currentName=""
        onApply={onApply}
        onApplyDescription={vi.fn()}
      />,
    );
    await screen.findByText(labels.disclosure);
    fireEvent.change(screen.getByTestId("photo-draft-input"), {
      target: { files: [new File(["x"], "p.jpg", { type: "image/jpeg" })] },
    });
    await screen.findByRole("alert");
    expect(onApply).not.toHaveBeenCalled();
  });
});
