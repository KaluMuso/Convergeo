"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError } from "@vergeo/config";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Select, Spinner } from "../../../../listings/new/_lib/ui";
// Reused, unmodified, from the order-pickup scanner feature.
import { useOnline } from "../../../../scan/_lib/use-online";
import { isServerVerdict, verifyErrorKind } from "../_lib/manual-verify-errors";
import {
  createIndexedDbBackend,
  OfflineScanStore,
  parseScanCode,
  type OfflineValidationOutcome,
  type ScanContextInstance,
} from "../_lib/offline-store";
import { createScanSyncClient } from "../_lib/scan-sync-client";
import { useOwnPageLoad } from "../_lib/use-own-page-load";

import { CameraScanner } from "./camera-scanner";
import { ManualCheckIn } from "./manual-check-in";
import { OfflineBanner } from "./offline-banner";
import { RecentScans, type RecentScanItem, type RecentScanStatus } from "./recent-scans";
import { ScanCount } from "./scan-count";
import {
  ScanResultFlash,
  type ScanResultKind,
  type ScanResultState,
  type ScanTicketContext,
} from "./scan-result-flash";

type ScannerViewProps = {
  eventId: string;
};

/** Camera QR scanning, or the manual ticket-id + PIN fallback. */
export type ScanMode = "camera" | "manual";

/** On a weak signal, stop waiting and fall back to the offline check. */
const VERIFY_TIMEOUT_MS = 6_000;
const RETRY_PENDING_MS = 30_000;

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  let timer: ReturnType<typeof setTimeout>;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error("verify timed out")), ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

function formatSessionDate(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Africa/Lusaka",
  }).format(new Date(iso));
}

function pickDefaultInstance(instances: ScanContextInstance[]): ScanContextInstance | null {
  if (instances.length === 0) {
    return null;
  }
  const now = Date.now();
  const upcoming = instances
    .filter((instance) => {
      const start = new Date(instance.starts_at).getTime();
      const end = instance.ends_at ? new Date(instance.ends_at).getTime() : start;
      return Math.max(end, start + 12 * 60 * 60 * 1000) >= now;
    })
    .sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime());
  return upcoming[0] ?? instances[0] ?? null;
}

function outcomeToResultKind(outcome: OfflineValidationOutcome): ScanResultKind {
  switch (outcome) {
    case "unknown_ticket":
      return "unknown_ticket";
    case "stale_window":
      return "stale_window";
    case "not_synced":
      return "not_synced";
    case "invalid_sig":
      return "invalid_sig";
    case "already_scanned":
      return "conflict";
    default:
      return "invalid_format";
  }
}

export function ScannerView({ eventId }: ScannerViewProps) {
  const t = useTranslations("vendor");
  const locale = useLocale();
  const { session, loading: sessionLoading } = useSession();
  const online = useOnline();
  useOwnPageLoad();
  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);

  const scanSyncClient = useMemo(() => createScanSyncClient(getToken), [getToken]);
  const store = useMemo(() => new OfflineScanStore(createIndexedDbBackend()), []);

  const [instances, setInstances] = useState<ScanContextInstance[]>([]);
  // The organiser-scoped event UUID as the API knows it. `eventId` is only a
  // route parameter; every verify call must carry the canonical id the event
  // detail response returned, never the raw URL segment.
  const [canonicalEventId, setCanonicalEventId] = useState<string | null>(null);
  const [instanceId, setInstanceId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadingEvent, setLoadingEvent] = useState(true);
  const [storeReady, setStoreReady] = useState(false);

  const [syncing, setSyncing] = useState(false);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [syncedTicketCount, setSyncedTicketCount] = useState<number | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);

  const [cameraDenied, setCameraDenied] = useState(false);
  const [scanMode, setScanMode] = useState<ScanMode>("camera");
  const [manualBusy, setManualBusy] = useState(false);
  const [resultState, setResultState] = useState<ScanResultState>({
    kind: "idle",
  });
  const [overrideBusy, setOverrideBusy] = useState(false);
  const [checkedInCount, setCheckedInCount] = useState(0);
  const [pendingCount, setPendingCount] = useState(0);
  const [recent, setRecent] = useState<RecentScanItem[]>([]);
  const busyRef = useRef(false);
  // The camera path has always held a synchronous lock; the manual path only
  // had `manualBusy` state, which is stale for every event delivered before
  // React re-renders. Two submits in one tick (Enter racing the click) both
  // read `false` and both POST /tickets/verify.
  const manualBusyRef = useRef(false);

  // Each event date has its own synced list and count; queued scans keep the
  // date they were made for, so switching here never sends them elsewhere.
  useEffect(() => {
    if (!canonicalEventId || !instanceId) {
      return;
    }
    let cancelled = false;
    setStoreReady(false);
    void store
      .hydrate()
      .then(() => store.selectSession({ eventId: canonicalEventId, instanceId }))
      .then(() => {
        if (cancelled) return;
        setStoreReady(true);
        setPendingCount(store.pendingCount);
        setCheckedInCount(store.syncedCount);
        setSyncedTicketCount(store.lastSync?.tickets.length ?? null);
        setLastSyncedAt(store.lastSyncedAt);
      });
    return () => {
      cancelled = true;
    };
  }, [canonicalEventId, instanceId, store]);

  useEffect(() => {
    if (sessionLoading || !session) {
      return;
    }
    let cancelled = false;
    setLoadingEvent(true);
    setLoadError(null);
    void (async () => {
      let context;
      try {
        context = await withTimeout(scanSyncClient.getScanContext(eventId), VERIFY_TIMEOUT_MS);
        void store.saveContext(eventId, context).catch(() => undefined);
      } catch (error) {
        // No signal at the gate: open with what was saved on the last visit. A
        // refusal from the server is not "no signal" and is never bypassed.
        context = isServerVerdict(error)
          ? null
          : await store.loadContext(eventId).catch(() => null);
      }
      if (cancelled) return;
      if (context) {
        const { event_id, instances: loaded } = context;
        setCanonicalEventId(event_id);
        setInstances(loaded);
        setInstanceId((current) => current ?? pickDefaultInstance(loaded)?.id ?? null);
      } else {
        setLoadError(t("scan.eventCheckIn.errors.loadEventFailed"));
      }
      setLoadingEvent(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [eventId, scanSyncClient, session, sessionLoading, store, t]);

  const runSync = useCallback(async () => {
    if (!canonicalEventId || !instanceId || !online) {
      return;
    }
    setSyncing(true);
    setSyncError(null);
    try {
      const payload = await scanSyncClient.getScanSync(canonicalEventId, instanceId);
      await store.syncFromServer(payload);
      setSyncedTicketCount(payload.tickets.length);
      setLastSyncedAt(new Date().toISOString());
    } catch (error) {
      const tooEarly = error instanceof ApiError && error.code === "scan_sync_too_early";
      setSyncError(t(`scan.eventCheckIn.sync.${tooEarly ? "tooEarly" : "error"}`));
    } finally {
      setSyncing(false);
    }
  }, [canonicalEventId, instanceId, online, scanSyncClient, store, t]);

  // Only auto-sync once per instance selection -- subsequent syncs are
  // manual (button) to avoid burning mobile data mid check-in. `runSync`
  // is intentionally omitted from the deps array for that reason.
  useEffect(() => {
    if (storeReady && instanceId && online) {
      void runSync();
    }
  }, [storeReady, instanceId]);

  const attemptReconcile = useCallback(async () => {
    if (!online || !storeReady || store.pendingCount === 0) {
      return;
    }
    try {
      const summary = await store.reconcile((target, scans) =>
        scanSyncClient.verifyBatch(target.eventId, target.instanceId, scans),
      );
      if (summary.synced > 0 || summary.conflict > 0 || summary.rejected > 0) {
        setCheckedInCount(store.syncedCount);
        setPendingCount(store.pendingCount);
        setRecent((current) =>
          current.map((item) => {
            const match = store.queueSnapshot.find(
              (q) => q.ticketId === item.ticketId && q.scannedAt === item.scannedAt,
            );
            if (!match) return item;
            const status: RecentScanStatus =
              match.status === "synced"
                ? "checked_in"
                : match.status === "conflict"
                  ? "conflict"
                  : match.status === "rejected"
                    ? "rejected"
                    : "pending";
            return { ...item, status };
          }),
        );
      }
    } catch {
      // Reconcile failures just leave items pending; they retry next time
      // the device is online (e.g. next successful scan or manual sync).
    }
  }, [online, scanSyncClient, store, storeReady]);

  // Sends queued scans when the signal returns, and keeps trying while any are
  // left: a phone can report "online" long before requests get through.
  useEffect(() => {
    if (!online || !storeReady || pendingCount === 0) {
      return;
    }
    void attemptReconcile();
    const timer = setInterval(() => void attemptReconcile(), RETRY_PENDING_MS);
    return () => clearInterval(timer);
  }, [attemptReconcile, online, pendingCount, storeReady]);

  const addRecent = useCallback((item: RecentScanItem) => {
    setRecent((current) => [item, ...current].slice(0, 12));
  }, []);

  /**
   * While online the server decides, and nothing green shows before it answers:
   * a ticket already used at another gate looks perfectly valid on this phone.
   * Only when no answer arrives does the phone fall back to its synced list.
   */
  const verifyScan = useCallback(
    async (raw: string) => {
      const parsed = parseScanCode(raw);
      if (!parsed) {
        setResultState({ kind: "invalid_format", ticketId: null });
        return;
      }
      if (!canonicalEventId || !instanceId) {
        return;
      }
      const { ticketId } = parsed;
      const localContext: ScanTicketContext | undefined =
        store.ticketContext(ticketId) ?? undefined;

      if (online) {
        try {
          const response = await withTimeout(
            scanSyncClient.verifyCode({
              ticket_id: ticketId,
              event_id: canonicalEventId,
              instance_id: instanceId,
              code: raw.trim(),
            }),
            VERIFY_TIMEOUT_MS,
          );
          await store.recordServerVerdict(ticketId, "synced").catch(() => undefined);
          setCheckedInCount(store.syncedCount);
          addRecent({
            ticketId,
            scannedAt: response.checked_in_at,
            status: "checked_in",
          });
          setResultState({
            kind: "valid",
            ticketId,
            context: {
              holderName: response.holder_name ?? null,
              ticketTypeName: response.ticket_type_name || null,
              eventTitle: response.event_title || null,
              idCheckRequired: Boolean(response.id_check_required),
            },
          });
          return;
        } catch (error) {
          if (isServerVerdict(error)) {
            const kind = verifyErrorKind(error.code);
            if (kind === "conflict") {
              await store.recordServerVerdict(ticketId, "conflict").catch(() => undefined);
            }
            addRecent({
              ticketId,
              scannedAt: new Date().toISOString(),
              status: kind === "conflict" ? "conflict" : "rejected",
            });
            setResultState({ kind, ticketId, context: localContext });
            return;
          }
        }
      }

      const enqueued = await store.enqueueScan(raw, Date.now(), {
        uncertain: online,
      });
      if (!enqueued.accepted) {
        setResultState({
          kind: outcomeToResultKind(enqueued.outcome),
          ticketId,
          context: localContext,
        });
        return;
      }
      setPendingCount(store.pendingCount);
      addRecent({
        ticketId,
        scannedAt: enqueued.scan.scannedAt,
        status: "pending",
      });
      setResultState({ kind: "queued", ticketId, context: localContext });
    },
    [addRecent, canonicalEventId, instanceId, online, scanSyncClient, store],
  );

  // The camera restarts whenever its callback changes, so hand it one that
  // never does and read the latest logic through a ref.
  const verifyScanRef = useRef(verifyScan);
  verifyScanRef.current = verifyScan;
  const [verifying, setVerifying] = useState(false);
  const handleCodeDetected = useCallback((raw: string) => {
    if (busyRef.current) {
      return;
    }
    busyRef.current = true;
    setVerifying(true);
    void verifyScanRef.current(raw).finally(() => {
      busyRef.current = false;
      setVerifying(false);
    });
  }, []);

  // Camera unavailable or refused: the organiser is not left with a dead
  // screen -- the manual PIN fallback opens automatically.
  const handleCameraDenied = useCallback(() => {
    setCameraDenied(true);
    setScanMode("manual");
  }, []);
  const dismissResult = useCallback(() => setResultState({ kind: "idle" }), []);

  /**
   * Manual fallback: verify one ticket by PIN against `POST /tickets/verify`.
   *
   * There is no offline path here by design. The device holds
   * `pin_hash_present` but never the hash, so only the server can judge a PIN,
   * and only the server may move `issued -> checked_in`. Every branch below
   * renders a verdict the API actually returned.
   */
  const handleManualSubmit = useCallback(
    (ticketId: string, pin: string) => {
      if (manualBusy || manualBusyRef.current) {
        return;
      }
      if (!online) {
        setResultState({ kind: "manual_offline", ticketId });
        return;
      }
      if (!canonicalEventId) {
        setResultState({ kind: "rejected", ticketId });
        return;
      }
      manualBusyRef.current = true;
      setManualBusy(true);
      // A verdict belongs to exactly one guest. The form stays mounted under
      // the flash so staff move straight on, which means the previous guest's
      // green "checked in" would otherwise stay on screen for the whole of the
      // next guest's request — and be read as theirs. Clear it as the new
      // verification starts; the submit button's own loading state carries the
      // pending affordance.
      setResultState({ kind: "idle" });
      void (async () => {
        try {
          const response = await scanSyncClient.verifyManualPin({
            ticket_id: ticketId,
            event_id: canonicalEventId,
            instance_id: instanceId,
            pin,
          });
          setResultState({
            kind: "valid",
            ticketId: response.ticket_id,
            context: {
              holderName: response.holder_name ?? null,
              ticketTypeName: response.ticket_type_name || null,
              eventTitle: response.event_title || null,
              idCheckRequired: Boolean(response.id_check_required),
            },
          });
          await store.recordServerVerdict(response.ticket_id, "synced").catch(() => undefined);
          setCheckedInCount(store.syncedCount);
          addRecent({
            ticketId: response.ticket_id,
            scannedAt: response.checked_in_at,
            status: "checked_in",
          });
        } catch (error) {
          setResultState({
            kind: isServerVerdict(error) ? verifyErrorKind(error.code) : "manual_offline",
            ticketId,
          });
        } finally {
          // Released on success AND failure: the next guest, or this guest
          // retrying after a wrong PIN, must not be locked out.
          manualBusyRef.current = false;
          setManualBusy(false);
        }
      })();
    },
    [addRecent, canonicalEventId, instanceId, manualBusy, online, scanSyncClient, store],
  );

  const handleOverride = useCallback(
    async (reason: string) => {
      if (
        resultState.kind === "idle" ||
        !resultState.ticketId ||
        !canonicalEventId ||
        !instanceId
      ) {
        return;
      }
      setOverrideBusy(true);
      try {
        await scanSyncClient.overrideCheckIn({
          ticket_id: resultState.ticketId,
          event_id: canonicalEventId,
          instance_id: instanceId,
          reason,
        });
        setResultState({
          kind: "valid",
          ticketId: resultState.ticketId,
          context: resultState.context,
        });
        await store.recordServerVerdict(resultState.ticketId, "synced").catch(() => undefined);
        setCheckedInCount(store.syncedCount);
      } catch {
        setSyncError(t("scan.eventCheckIn.override.failed"));
      } finally {
        setOverrideBusy(false);
      }
    },
    [canonicalEventId, instanceId, resultState, scanSyncClient, store, t],
  );

  if (sessionLoading) {
    return (
      <div
        style={{
          display: "flex",
          justifyContent: "center",
          padding: "var(--sp-8)",
        }}
      >
        <Spinner label={t("scan.eventCheckIn.title")} />
      </div>
    );
  }

  if (!session) {
    return (
      <p style={{ color: "var(--text-2)", fontSize: "var(--fs-small)" }}>
        {t("scan.eventCheckIn.errors.unauthorized")}
      </p>
    );
  }

  if (loadingEvent) {
    return (
      <div
        style={{
          display: "flex",
          justifyContent: "center",
          padding: "var(--sp-8)",
        }}
      >
        <Spinner label={t("scan.eventCheckIn.title")} />
      </div>
    );
  }

  if (loadError) {
    return (
      <p role="alert" style={{ color: "var(--danger)", fontSize: "var(--fs-small)" }}>
        {loadError}
      </p>
    );
  }

  if (instances.length === 0) {
    return (
      <p style={{ color: "var(--text-2)", fontSize: "var(--fs-small)" }}>
        {t("scan.eventCheckIn.errors.noInstances")}
      </p>
    );
  }

  const showScanner = resultState.kind === "idle";
  // The manual fallback stays mounted under any result flash: door staff move
  // straight on to the next guest without a dismiss tap in between.
  const showManual = cameraDenied || scanMode === "manual";

  return (
    // `data-event-id` / `data-instance-id` publish the identity every verify
    // call will actually carry. `eventId` is only a route parameter; these are
    // the canonical ids resolved from the event detail response, so a test can
    // pin the instance it seeded rather than trusting whatever
    // pickDefaultInstance() happened to choose.
    <div
      data-testid="event-scan-root"
      data-event-id={canonicalEventId ?? ""}
      data-instance-id={instanceId ?? ""}
      style={{ display: "flex", flexDirection: "column", gap: "var(--sp-4)" }}
    >
      <header>
        <p
          style={{
            margin: 0,
            fontSize: "var(--fs-small)",
            color: "var(--text-3)",
            textTransform: "uppercase",
            letterSpacing: "0.04em",
          }}
        >
          {t("scan.eventCheckIn.eyebrow")}
        </p>
        <h1 style={{ margin: "var(--sp-1) 0", fontFamily: "var(--font-display)" }}>
          {t("scan.eventCheckIn.title")}
        </h1>
        <p
          style={{
            margin: 0,
            color: "var(--text-2)",
            fontSize: "var(--fs-small)",
          }}
        >
          {t("scan.eventCheckIn.intro")}
        </p>
      </header>

      {instances.length > 1 ? (
        <label
          style={{
            display: "flex",
            flexDirection: "column",
            gap: "var(--sp-1)",
          }}
        >
          <span style={{ fontSize: "var(--fs-small)", color: "var(--text-2)" }}>
            {t("scan.eventCheckIn.instanceLabel")}
          </span>
          <Select
            data-testid="event-scan-instance-select"
            value={instanceId ?? ""}
            disabled={verifying || manualBusy || overrideBusy}
            onChange={(event) => setInstanceId(event.target.value)}
          >
            {instances.map((instance) => (
              <option key={instance.id} value={instance.id}>
                {formatSessionDate(instance.starts_at, locale)}
              </option>
            ))}
          </Select>
        </label>
      ) : null}

      <ScanCount checkedInCount={checkedInCount} pendingCount={pendingCount} />

      {!online ? <OfflineBanner lastSyncedAt={lastSyncedAt} /> : null}

      {online ? (
        <button
          type="button"
          data-testid="event-scan-sync-button"
          onClick={() => void runSync()}
          disabled={syncing}
          style={{
            minHeight: "2.75rem",
            border: "1px solid var(--border)",
            borderRadius: "var(--r)",
            background: "var(--surface)",
            color: "var(--primary)",
            fontWeight: 600,
            cursor: syncing ? "default" : "pointer",
          }}
        >
          {syncing
            ? t("scan.eventCheckIn.sync.syncing")
            : syncedTicketCount !== null
              ? t("scan.eventCheckIn.sync.success", {
                  count: syncedTicketCount,
                })
              : t("scan.eventCheckIn.sync.button")}
        </button>
      ) : null}
      {syncError ? (
        <p
          role="alert"
          style={{
            margin: 0,
            color: "var(--danger)",
            fontSize: "var(--fs-small)",
          }}
        >
          {syncError}
        </p>
      ) : null}

      {resultState.kind !== "idle" ? (
        <ScanResultFlash
          state={resultState}
          onDismiss={dismissResult}
          onOverride={(reason) => {
            void handleOverride(reason);
          }}
          overrideBusy={overrideBusy}
        />
      ) : null}

      {showScanner && !showManual ? (
        <>
          <CameraScanner
            disabled={!storeReady}
            onCodeDetected={handleCodeDetected}
            onCameraDenied={handleCameraDenied}
          />
          {verifying ? (
            <p
              role="status"
              data-testid="event-scan-verifying"
              style={{ margin: 0, textAlign: "center", fontWeight: 600 }}
            >
              {t("scan.eventCheckIn.manual.submitting")}
            </p>
          ) : null}
          <button
            type="button"
            data-testid="event-scan-switch-manual"
            onClick={() => setScanMode("manual")}
            style={{
              minHeight: "2.75rem",
              border: "none",
              background: "transparent",
              color: "var(--primary)",
              fontWeight: 600,
              cursor: "pointer",
              textAlign: "left",
              padding: 0,
            }}
          >
            {t("scan.eventCheckIn.camera.useManual")}
          </button>
        </>
      ) : null}

      {showManual ? (
        <ManualCheckIn
          disabled={!canonicalEventId}
          isSubmitting={manualBusy}
          offline={!online}
          onSubmit={handleManualSubmit}
          onUseCamera={
            cameraDenied
              ? undefined
              : () => {
                  setScanMode("camera");
                }
          }
        />
      ) : null}

      {cameraDenied ? (
        <div
          data-testid="event-scan-camera-denied-notice"
          style={{
            borderRadius: "var(--r)",
            border: "1px dashed var(--border)",
            padding: "var(--sp-3)",
            fontSize: "var(--fs-small)",
            color: "var(--text-2)",
          }}
        >
          <p style={{ margin: 0 }}>
            <strong style={{ color: "var(--text)" }}>
              {t("scan.eventCheckIn.camera.denied")}.
            </strong>{" "}
            {t("scan.eventCheckIn.camera.deniedNote")}
          </p>
          <button
            type="button"
            data-testid="event-scan-camera-retry"
            onClick={() => {
              setCameraDenied(false);
              setScanMode("camera");
            }}
            style={{
              minHeight: "2.75rem",
              border: "none",
              background: "transparent",
              color: "var(--primary)",
              fontWeight: 600,
              cursor: "pointer",
              padding: 0,
            }}
          >
            {t("scan.eventCheckIn.camera.retry")}
          </button>
        </div>
      ) : null}

      <RecentScans items={recent} />
    </div>
  );
}

// Re-exported so tests can construct ApiError-driven failure scenarios without
// importing @vergeo/config directly in every test file.
export { ApiError };
