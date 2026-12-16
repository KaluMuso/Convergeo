// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../../packages/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: ({ publicId }: { publicId: string }) => (
    <span data-testid="preview">{publicId}</span>
  ),
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

import { IllustrationPanel, type IllustrationClient } from "./illustration-panel";

const PROPOSAL = {
  suggestion_id: "11111111-1111-4111-8111-111111111111",
  public_id: "listings/v1/illustration/ai_1_0",
  label_key: "aiMedia.illustrationLabel",
  review_required: true,
};

function makeClient(
  features: Record<string, boolean>,
  overrides: Partial<IllustrationClient> = {},
): IllustrationClient {
  return {
    aiMediaFeatures: vi.fn(async () => features),
    illustrate: vi.fn(async () => PROPOSAL),
    acceptIllustration: vi.fn(async () => ({
      listing_id: "L1",
      image_id: "img-2",
      public_id: PROPOSAL.public_id,
      position: 2,
    })),
    decideSuggestion: vi.fn(async () => ({})),
    ...overrides,
  };
}

function setup(client: IllustrationClient, canAdd = true) {
  const onAccepted = vi.fn();
  render(
    <IllustrationPanel client={client} listingId="L1" canAdd={canAdd} onAccepted={onAccepted} />,
  );
  return onAccepted;
}

afterEach(cleanup);

describe("IllustrationPanel", () => {
  it("renders nothing while the flag is off, and never calls the model", async () => {
    const client = makeClient({ ai_illustration: false });
    setup(client);
    await waitFor(() => expect(client.aiMediaFeatures).toHaveBeenCalled());
    expect(screen.queryByTestId("illustration-panel")).not.toBeInTheDocument();
    expect(client.illustrate).not.toHaveBeenCalled();
  });

  it("shows the disclosure and calls the model only after the shop taps the button", async () => {
    const client = makeClient({ ai_illustration: true });
    setup(client);
    await screen.findByTestId("illustration-panel");
    expect(screen.getByText("listings.images.illustration.disclosure")).toBeInTheDocument();
    expect(client.illustrate).not.toHaveBeenCalled();

    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Blue water bottle" },
    });
    fireEvent.click(screen.getByTestId("illustration-generate"));
    await screen.findByTestId("illustration-proposal");
    expect(client.illustrate).toHaveBeenCalledWith("L1", "Blue water bottle");
    expect(screen.getByTestId("illustration-label")).toHaveTextContent(
      "listings.images.illustration.label",
    );
    // Nothing joins the gallery until the shop accepts.
    expect(client.acceptIllustration).not.toHaveBeenCalled();
  });

  it("adds the image only on accept, then reports the new gallery row", async () => {
    const client = makeClient({ ai_illustration: true });
    const onAccepted = setup(client);
    await screen.findByTestId("illustration-panel");
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Blue water bottle" },
    });
    fireEvent.click(screen.getByTestId("illustration-generate"));
    fireEvent.click(await screen.findByTestId("illustration-accept"));
    await waitFor(() => expect(onAccepted).toHaveBeenCalled());
    expect(client.acceptIllustration).toHaveBeenCalledWith(PROPOSAL.suggestion_id);
    expect(onAccepted.mock.calls[0]?.[0]).toMatchObject({
      image_id: "img-2",
      position: 2,
    });
    expect(screen.queryByTestId("illustration-proposal")).not.toBeInTheDocument();
  });

  it("records a rejection and keeps the gallery unchanged", async () => {
    const client = makeClient({ ai_illustration: true });
    const onAccepted = setup(client);
    await screen.findByTestId("illustration-panel");
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Blue water bottle" },
    });
    fireEvent.click(screen.getByTestId("illustration-generate"));
    fireEvent.click(await screen.findByTestId("illustration-reject"));
    expect(client.decideSuggestion).toHaveBeenCalledWith(PROPOSAL.suggestion_id, "rejected");
    expect(onAccepted).not.toHaveBeenCalled();
    expect(screen.queryByTestId("illustration-proposal")).not.toBeInTheDocument();
  });

  it("shows a plain message when the daily limit is reached", async () => {
    const client = makeClient(
      { ai_illustration: true },
      {
        illustrate: vi.fn(async () => {
          throw new ApiError("ai_media.vendor_daily_cap", "x", { status: 429 });
        }),
      },
    );
    setup(client);
    await screen.findByTestId("illustration-panel");
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Blue water bottle" },
    });
    fireEvent.click(screen.getByTestId("illustration-generate"));
    expect(await screen.findByTestId("illustration-error")).toHaveTextContent(
      "listings.images.illustration.dailyCap",
    );
  });

  it("falls back to a generic message on an unknown failure", async () => {
    const client = makeClient(
      { ai_illustration: true },
      {
        illustrate: vi.fn(async () => {
          throw new Error("boom");
        }),
      },
    );
    setup(client);
    await screen.findByTestId("illustration-panel");
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Blue water bottle" },
    });
    fireEvent.click(screen.getByTestId("illustration-generate"));
    expect(await screen.findByTestId("illustration-error")).toHaveTextContent(
      "listings.images.illustration.failed",
    );
  });

  it("disables the button when there is no real first photo or the gallery is full", async () => {
    const client = makeClient({ ai_illustration: true });
    setup(client, false);
    await screen.findByTestId("illustration-panel");
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Blue water bottle" },
    });
    expect(screen.getByTestId("illustration-generate")).toBeDisabled();
  });
});
