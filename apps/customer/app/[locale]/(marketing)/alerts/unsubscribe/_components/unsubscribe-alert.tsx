"use client";

import { Button } from "@vergeo/ui/src/button";
import { useEffect, useState } from "react";

import { getApiBaseUrl } from "../../../../../../lib/api-base-url";

export type UnsubscribeAlertLabels = {
  heading: string;
  body: string;
  button: string;
  working: string;
  doneHeading: string;
  doneBody: string;
  invalidHeading: string;
  invalidBody: string;
  failed: string;
};

type Status = "ready" | "working" | "failed" | "done" | "invalid";

/**
 * One-button unsubscribe, shared by item alerts and offer emails (`endpoint` is the API path).
 * `token` is null when the link has no usable token. Nothing changes until the button is pressed.
 */
export function UnsubscribeAlert({
  token: linkToken,
  labels,
  endpoint = "/alerts/unsubscribe",
}: {
  token: string | null;
  endpoint?: "/alerts/unsubscribe" | "/marketing-email/unsubscribe";
  labels: UnsubscribeAlertLabels;
}) {
  const [token] = useState(linkToken);
  const [status, setStatus] = useState<Status>(token ? "ready" : "invalid");

  // Take the personal token out of the address bar, to keep it out of analytics and error
  // reports (best effort: it records the page address). `null` state lets Next sync.
  useEffect(() => {
    if (window.location.search) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);

  async function turnOff() {
    setStatus("working");
    try {
      const response = await fetch(
        `${getApiBaseUrl().replace(/\/$/, "")}${endpoint}?token=${encodeURIComponent(token ?? "")}`,
        { method: "POST", headers: { Accept: "application/json" } },
      );
      setStatus(response.ok ? "done" : response.status === 404 ? "invalid" : "failed");
    } catch {
      setStatus("failed");
    }
  }

  if (status === "done" || status === "invalid") {
    return (
      <div role="status" className="space-y-3">
        <h1 className="font-display text-h1 text-display-ink">
          {status === "done" ? labels.doneHeading : labels.invalidHeading}
        </h1>
        <p className="text-body text-text-2">
          {status === "done" ? labels.doneBody : labels.invalidBody}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <h1 className="font-display text-h1 text-display-ink">{labels.heading}</h1>
      <p className="text-body text-text-2">{labels.body}</p>
      {status === "failed" ? (
        <p
          role="alert"
          className="rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-text"
        >
          {labels.failed}
        </p>
      ) : null}
      <Button
        size="lg"
        className="w-full sm:w-auto"
        loading={status === "working"}
        loadingLabel={labels.working}
        onClick={() => void turnOff()}
      >
        {labels.button}
      </Button>
    </div>
  );
}
