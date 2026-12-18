"use client";

import { ApiError } from "@vergeo/config";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { CloudinaryImage } from "../../../../../../packages/ui/src/media/cloudinary-image";

import type { createAiMediaClient, IllustrationAccepted } from "../new/_lib/ai-media-client";

export type IllustrationClient = Pick<
  ReturnType<typeof createAiMediaClient>,
  "aiMediaFeatures" | "illustrate" | "acceptIllustration" | "decideSuggestion"
>;

type Props = {
  client: IllustrationClient;
  listingId: string;
  /** False when the listing has no real first photo or the gallery is full. */
  canAdd: boolean;
  onAccepted: (accepted: IllustrationAccepted) => void;
};

const ERROR_KEYS: Record<string, "badName" | "needsRealPhoto" | "galleryFull" | "dailyCap"> = {
  "ai_media.bad_name": "badName",
  "ai_media.needs_real_photo": "needsRealPhoto",
  "ai_media.gallery_full": "galleryFull",
  "ai_media.vendor_daily_cap": "dailyCap",
};

/**
 * Illustration for a listing (extra image only). Rendered only when the server says
 * `ai_illustration` is on (flag default OFF). The model is called only after the shop
 * taps the button, and nothing joins the gallery until the shop taps "Add to my photos".
 */
export function IllustrationPanel({ client, listingId, canAdd, onAccepted }: Props) {
  const t = useTranslations("vendor");
  const [enabled, setEnabled] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [proposal, setProposal] = useState<{
    id: string | null;
    publicId: string;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    void client.aiMediaFeatures().then((features) => {
      if (!cancelled) setEnabled(features?.ai_illustration === true);
    });
    return () => {
      cancelled = true;
    };
  }, [client]);

  if (!enabled) return null;

  const fail = (caught: unknown) => {
    const key = caught instanceof ApiError ? ERROR_KEYS[caught.code] : undefined;
    setError(
      key ? t(`listings.images.illustration.${key}`) : t("listings.images.illustration.failed"),
    );
  };

  const generate = async () => {
    setBusy(true);
    setError(null);
    setProposal(null);
    try {
      const result = await client.illustrate(listingId, name.trim());
      setProposal({ id: result.suggestion_id, publicId: result.public_id });
    } catch (caught) {
      fail(caught);
    } finally {
      setBusy(false);
    }
  };

  const accept = async () => {
    if (!proposal?.id) return;
    setBusy(true);
    setError(null);
    try {
      const accepted = await client.acceptIllustration(proposal.id);
      setProposal(null);
      setName("");
      onAccepted(accepted);
    } catch (caught) {
      fail(caught);
    } finally {
      setBusy(false);
    }
  };

  const reject = () => {
    const id = proposal?.id;
    setProposal(null);
    if (id) void client.decideSuggestion(id, "rejected").catch(() => undefined);
  };

  return (
    <div
      data-testid="illustration-panel"
      style={{
        display: "grid",
        gap: "var(--sp-2)",
        border: "1px dashed var(--border)",
        borderRadius: "var(--r)",
        padding: "var(--sp-3)",
      }}
    >
      <p style={{ margin: 0 }}>{t("listings.images.illustration.disclosure")}</p>
      <label style={{ display: "grid", gap: "var(--sp-1)" }}>
        <span>{t("listings.images.illustration.nameLabel")}</span>
        <input
          type="text"
          value={name}
          maxLength={120}
          onChange={(event) => setName(event.target.value)}
          style={{ minHeight: "44px" }}
        />
      </label>
      <button
        type="button"
        data-testid="illustration-generate"
        disabled={busy || !canAdd || name.trim().length < 2}
        onClick={() => void generate()}
        style={{ minHeight: "44px" }}
      >
        {busy && !proposal
          ? t("listings.images.illustration.working")
          : t("listings.images.illustration.button")}
      </button>
      {error ? (
        <p role="alert" data-testid="illustration-error" className="text-sm text-danger">
          {error}
        </p>
      ) : null}
      {proposal ? (
        <div data-testid="illustration-proposal" style={{ display: "grid", gap: "var(--sp-2)" }}>
          <CloudinaryImage
            publicId={proposal.publicId}
            alt={t("listings.images.illustration.label")}
            width={240}
            ratio={1}
          />
          <p data-testid="illustration-label" style={{ margin: 0, fontWeight: 600 }}>
            {t("listings.images.illustration.label")}
          </p>
          <div style={{ display: "flex", gap: "var(--sp-2)", flexWrap: "wrap" }}>
            <button
              type="button"
              data-testid="illustration-accept"
              disabled={busy || !proposal.id}
              onClick={() => void accept()}
              style={{ minHeight: "44px" }}
            >
              {t("listings.images.illustration.accept")}
            </button>
            <button
              type="button"
              data-testid="illustration-reject"
              disabled={busy}
              onClick={reject}
              style={{ minHeight: "44px" }}
            >
              {t("listings.images.illustration.reject")}
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
