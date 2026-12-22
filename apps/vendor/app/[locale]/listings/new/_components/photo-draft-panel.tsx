"use client";

import { useEffect, useRef, useState } from "react";

import {
  downscaleImageFile,
  uploadToCloudinaryWithProgress,
} from "../../_components/image-manager";
import { Button } from "../_lib/ui";

import type { DetailEntry } from "./canonical-details";
import type { createAiMediaClient, PhotoDraft } from "../_lib/ai-media-client";

export type PhotoDraftClient = ReturnType<typeof createAiMediaClient>;

export type PhotoDraftLabels = {
  button: string;
  disclosure: string;
  working: string;
  failed: string;
  proposalHeading: string;
  /** Message with a `{category}` placeholder. */
  categoryHint: string;
  use: string;
  dismiss: string;
  descriptionButton: string;
  descriptionHeading: string;
  descriptionUse: string;
};

type Props = {
  client: PhotoDraftClient;
  labels: PhotoDraftLabels;
  currentName: string;
  onApply: (draft: { name: string; brand: string; details: DetailEntry[] }) => void;
  onApplyDescription: (description: string) => void;
};

/**
 * Photo -> draft listing. Rendered only when the server says `ai_photo_listing` is on
 * (flag default OFF). The photo is uploaded and sent to the AI model only after the
 * shop taps the button; nothing is applied until the shop taps "use".
 */
export function PhotoDraftPanel({
  client,
  labels,
  currentName,
  onApply,
  onApplyDescription,
}: Props) {
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [draft, setDraft] = useState<PhotoDraft | null>(null);
  const [descDraft, setDescDraft] = useState<{
    id: string | null;
    text: string;
  } | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let cancelled = false;
    void client.aiMediaFeatures().then((features) => {
      if (!cancelled) setEnabled(features.ai_photo_listing === true);
    });
    return () => {
      cancelled = true;
    };
  }, [client]);

  if (!enabled) return null;

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setFailed(false);
    setDraft(null);
    try {
      const prepared = await downscaleImageFile(file);
      const signed = await client.signListingUpload(prepared.size);
      const uploaded = await uploadToCloudinaryWithProgress(prepared, signed, () => undefined);
      setDraft(await client.photoDraft(uploaded.public_id));
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  const decide = (id: string | null, decision: "accepted" | "rejected") => {
    if (id) void client.decideSuggestion(id, decision).catch(() => undefined);
  };

  const apply = () => {
    if (!draft) return;
    onApply({
      name: draft.name,
      brand: draft.brand,
      details: Object.entries(draft.spec).map(([name, value]) => ({
        name,
        value,
      })),
    });
    decide(draft.suggestion_id, "accepted");
    setDraft(null);
  };

  const askDescription = async () => {
    setBusy(true);
    setFailed(false);
    try {
      const result = await client.suggestDescription(currentName.trim(), null);
      setDescDraft({ id: result.suggestion_id, text: result.description });
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="space-y-3 rounded-xl border border-border bg-surface p-3">
      <input
        ref={input}
        type="file"
        accept="image/*"
        capture="environment"
        className="sr-only"
        data-testid="photo-draft-input"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = ""; // allow picking the same photo again after a failure
          void pick(file);
        }}
      />
      <Button
        type="button"
        variant="secondary"
        loading={busy}
        loadingLabel={labels.working}
        onClick={() => input.current?.click()}
      >
        {labels.button}
      </Button>
      <p className="text-xs text-text-2">{labels.disclosure}</p>
      {failed ? (
        <p role="alert" className="text-sm text-danger">
          {labels.failed}
        </p>
      ) : null}
      {draft ? (
        <div className="space-y-2 text-sm">
          <h3 className="font-semibold text-text">{labels.proposalHeading}</h3>
          <p className="text-text">
            {draft.name}
            {draft.brand ? ` · ${draft.brand}` : ""}
          </p>
          {draft.category ? (
            <p className="text-text-2">
              {labels.categoryHint.replace("{category}", draft.category)}
            </p>
          ) : null}
          <ul className="list-disc pl-5 text-text-2">
            {Object.entries(draft.spec).map(([name, value]) => (
              <li key={name}>
                {name}: {value}
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <Button type="button" size="sm" loadingLabel={labels.working} onClick={apply}>
              {labels.use}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              loadingLabel={labels.working}
              onClick={() => {
                decide(draft.suggestion_id, "rejected");
                setDraft(null);
              }}
            >
              {labels.dismiss}
            </Button>
          </div>
        </div>
      ) : null}
      {!draft && currentName.trim().length >= 2 && !descDraft ? (
        <Button
          type="button"
          size="sm"
          variant="secondary"
          disabled={busy}
          loadingLabel={labels.working}
          onClick={() => void askDescription()}
        >
          {labels.descriptionButton}
        </Button>
      ) : null}
      {descDraft ? (
        <div className="space-y-2 text-sm">
          <h3 className="font-semibold text-text">{labels.descriptionHeading}</h3>
          <p className="whitespace-pre-line text-text-2">{descDraft.text}</p>
          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              loadingLabel={labels.working}
              onClick={() => {
                onApplyDescription(descDraft.text);
                decide(descDraft.id, "accepted");
                setDescDraft(null);
              }}
            >
              {labels.descriptionUse}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              loadingLabel={labels.working}
              onClick={() => {
                decide(descDraft.id, "rejected");
                setDescDraft(null);
              }}
            >
              {labels.dismiss}
            </Button>
          </div>
        </div>
      ) : null}
    </section>
  );
}
