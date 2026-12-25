/**
 * Offline-first cache + pending check-in queue for the organiser scanner.
 *
 * Design: the noisy, hard-to-unit-test bit (IndexedDB) is isolated behind a
 * tiny `OfflineScanBackend` interface with two implementations -- a real
 * IndexedDB-backed one for the browser, and an in-memory one for tests/SSR.
 * All the actual logic (window-sig parity check, +/-1 skew tolerance,
 * first-scan-wins reconcile) lives in plain, backend-agnostic functions so it
 * can be exercised directly in vitest without a DOM IndexedDB polyfill.
 *
 * The window-sig math here must stay byte-for-byte compatible with
 * `services/api/app/routers/ticket_verify.py` (current_window / window_sig /
 * +/-1 tolerance) -- this module never computes a sig itself, it only
 * compares a scanned sig against the ones the server already derived and
 * shipped down via `/events/{id}/instances/{id}/scan-sync`.
 */

import { ApiError } from "@vergeo/config";

// ---------------------------------------------------------------------------
// Wire types (mirror services/api/app/routers/ticket_scan_sync.py + ticket_verify.py)
// ---------------------------------------------------------------------------

export type ScanSyncTicket = {
  ticket_id: string;
  holder_name?: string | null;
  ticket_type_name?: string;
  id_check_required?: boolean;
  window_sigs: string[];
  pin_hash_present: boolean;
};

export type ScanSyncResponse = {
  event_id: string;
  instance_id: string;
  starts_at: string;
  event_title?: string;
  window_seconds: number;
  horizon_start_window: number;
  horizon_end_window: number;
  tickets: ScanSyncTicket[];
};

export type BatchOutcome = "checked_in" | "duplicate" | "rejected" | "already_checked_in";

export type BatchScanResult = {
  ticket_id: string;
  scanned_at: string;
  outcome: BatchOutcome;
  from_status?: string | null;
  checked_in_at?: string | null;
  error_code?: string | null;
  holder_name?: string | null;
  ticket_type_name?: string | null;
  event_title?: string | null;
  id_check_required?: boolean;
};

export type BatchSubmitScan = {
  ticket_id: string;
  code: string;
  scanned_at: string;
};

// ---------------------------------------------------------------------------
// Local (device) types
// ---------------------------------------------------------------------------

export type SyncedTicketCacheEntry = {
  windowSigs: string[];
  horizonStartWindow: number;
  pinHashPresent: boolean;
};

export type SyncedTicketCache = Map<string, SyncedTicketCacheEntry>;

export type ParsedScanCode = {
  ticketId: string;
  window: number;
  sig: string;
};

export type OfflineValidationOutcome =
  "valid" | "unknown_ticket" | "stale_window" | "not_synced" | "invalid_sig" | "already_scanned";

export type OfflineValidation = { outcome: OfflineValidationOutcome };

export type PendingScanStatus = "pending" | "synced" | "conflict" | "rejected";

export type PendingScan = {
  id: string;
  ticketId: string;
  window: number;
  sig: string;
  code: string;
  scannedAt: string;
  status: PendingScanStatus;
  errorCode?: string;
  /** The date this scan was made for; it is always submitted against that date. */
  eventId?: string;
  instanceId?: string;
  /**
   * An online check-in was sent but no answer arrived, so the server may already
   * hold this very check-in.
   */
  uncertain?: boolean;
  /** When this scan was sent, for a send whose answer may have been lost. */
  sentAt?: string[];
};

export type ScanSession = { eventId: string; instanceId: string };

export type ScanContextInstance = {
  id: string;
  starts_at: string;
  ends_at: string | null;
};

/** Mirrors `ScanContextResponse` in services/api/app/routers/ticket_scan_sync.py. */
export type ScanContext = {
  event_id: string;
  event_title: string;
  instances: ScanContextInstance[];
};

export type StoredSync = { payload: ScanSyncResponse; syncedAt: string };

/** The server refuses scans older than this, so nothing older is worth keeping. */
const SETTLED_SCAN_TTL_MS = 48 * 60 * 60 * 1000;
/** Well under the server's 500-scan limit, so one weak-signal request stays small. */
export const SUBMIT_CHUNK_SIZE = 100;
/** How close the server's check-in time must be for it to be this device's own. */
const OWN_CHECK_IN_TOLERANCE_MS = 90 * 1000;

const MAX_SENDS_KEPT = 20;

// Matches ticket_verify._WINDOW_TOLERANCE (+/-1 window == +/-60s at 60s windows).
const WINDOW_TOLERANCE = 1;

// ---------------------------------------------------------------------------
// Pure functions -- unit-testable without any storage backend
// ---------------------------------------------------------------------------

export function buildSyncedTicketCache(payload: ScanSyncResponse): SyncedTicketCache {
  const cache: SyncedTicketCache = new Map();
  for (const ticket of payload.tickets) {
    cache.set(ticket.ticket_id, {
      windowSigs: ticket.window_sigs,
      horizonStartWindow: payload.horizon_start_window,
      pinHashPresent: ticket.pin_hash_present,
    });
  }
  return cache;
}

/** Parses `${ticketId}:${window}:${sig}` -- the exact shape build_qr_code emits. */
export function parseScanCode(raw: string): ParsedScanCode | null {
  const cleaned = raw.trim();
  const parts = cleaned.split(":");
  if (parts.length !== 3) {
    return null;
  }
  const ticketId = parts[0];
  const windowRaw = parts[1];
  const sig = parts[2];
  if (!ticketId || !windowRaw || !sig) {
    return null;
  }
  if (!/^-?\d+$/.test(windowRaw)) {
    return null;
  }
  const window = Number.parseInt(windowRaw, 10);
  return { ticketId, window, sig };
}

export function currentWindow(nowMs: number = Date.now()): number {
  return Math.floor(nowMs / 1000 / 60);
}

/**
 * Validates a scanned {ticketId, window, sig} against the synced cache.
 *
 * Two checks, mirroring the server exactly:
 *  1. Freshness: the code's embedded window must be within +/-1 window of
 *     this device's own clock (tolerates up to ~60s of device clock skew).
 *  2. Authenticity: the sig must match the cached sig for that exact window
 *     (the cached sig was itself HMAC'd server-side from the real qr_secret,
 *     so a match here is equivalent to the server's assert_window_sig check).
 */
export function validateOfflineScan(
  cache: SyncedTicketCache,
  scan: ParsedScanCode,
  nowMs: number = Date.now(),
): OfflineValidation {
  const deviceNowWindow = currentWindow(nowMs);
  if (Math.abs(scan.window - deviceNowWindow) > WINDOW_TOLERANCE) {
    return { outcome: "stale_window" };
  }

  const entry = cache.get(scan.ticketId);
  if (!entry) {
    return { outcome: "unknown_ticket" };
  }

  const index = scan.window - entry.horizonStartWindow;
  if (index < 0 || index >= entry.windowSigs.length) {
    return { outcome: "not_synced" };
  }

  if (entry.windowSigs[index] !== scan.sig) {
    return { outcome: "invalid_sig" };
  }

  return { outcome: "valid" };
}

function isOwnEarlierCheckIn(pending: PendingScan, result: BatchScanResult): boolean {
  if (result.outcome !== "already_checked_in" || !result.checked_in_at) {
    return false;
  }
  const checkedInAt = new Date(result.checked_in_at).getTime();
  const sends = [...(pending.uncertain ? [pending.scannedAt] : []), ...(pending.sentAt ?? [])];
  return sends.some(
    (sent) => Math.abs(checkedInAt - new Date(sent).getTime()) <= OWN_CHECK_IN_TOLERANCE_MS,
  );
}

/**
 * Applies server reconcile results back onto the (index-aligned) pending
 * subset that was submitted. `verify_batch_scans` preserves request order in
 * its response, so zipping by index is safe and avoids needing a secondary
 * key. First-scan-wins: only one queued scan per ticket can land
 * outcome "checked_in"; any other queued scan of the same ticket becomes a
 * "conflict" (duplicate), regardless of which device queued it first.
 */
export function reconcilePendingWithResults(
  submitted: PendingScan[],
  results: BatchScanResult[],
): PendingScan[] {
  return submitted.map((pending, index) => {
    const result = results[index];
    if (!result) {
      return pending;
    }
    if (result.outcome === "checked_in" || isOwnEarlierCheckIn(pending, result)) {
      return { ...pending, status: "synced" as const, errorCode: undefined };
    }
    if (result.outcome === "already_checked_in" || result.outcome === "duplicate") {
      return {
        ...pending,
        status: "conflict" as const,
        errorCode: result.error_code ?? undefined,
      };
    }
    return {
      ...pending,
      status: "rejected" as const,
      errorCode: result.error_code ?? undefined,
    };
  });
}

function makeLocalId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

// ---------------------------------------------------------------------------
// Storage backend abstraction
// ---------------------------------------------------------------------------

export interface OfflineScanBackend {
  loadSync(session: ScanSession): Promise<StoredSync | null>;
  saveSync(session: ScanSession, sync: StoredSync): Promise<void>;
  loadContext(eventId: string): Promise<ScanContext | null>;
  saveContext(eventId: string, context: ScanContext): Promise<void>;
  loadQueue(): Promise<PendingScan[]>;
  saveQueue(queue: PendingScan[]): Promise<void>;
}

function syncKey(session: ScanSession): string {
  return `sync:${session.eventId}:${session.instanceId}`;
}

/** In-memory backend -- used by tests and as a safe SSR/no-IndexedDB fallback. */
export function createMemoryBackend(): OfflineScanBackend {
  const syncs = new Map<string, StoredSync>();
  const contexts = new Map<string, ScanContext>();
  let queue: PendingScan[] = [];
  return {
    async loadSync(session) {
      return syncs.get(syncKey(session)) ?? null;
    },
    async saveSync(session, sync) {
      syncs.set(syncKey(session), sync);
    },
    async loadContext(eventId) {
      return contexts.get(eventId) ?? null;
    },
    async saveContext(eventId, context) {
      contexts.set(eventId, context);
    },
    async loadQueue() {
      return queue;
    },
    async saveQueue(next) {
      queue = next;
    },
  };
}

const DB_NAME = "vergeo5-vendor-scan-sync";
const DB_VERSION = 1;
const STORE_SYNC = "sync";
const STORE_QUEUE = "queue";
const QUEUE_KEY = "latest";

function hasIndexedDb(): boolean {
  return typeof indexedDB !== "undefined";
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE_SYNC)) {
        db.createObjectStore(STORE_SYNC);
      }
      if (!db.objectStoreNames.contains(STORE_QUEUE)) {
        db.createObjectStore(STORE_QUEUE);
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function idbGet<T>(storeName: string, key: string): Promise<T | undefined> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, "readonly");
    const request = tx.objectStore(storeName).get(key);
    request.onsuccess = () => resolve(request.result as T | undefined);
    request.onerror = () => reject(request.error);
  });
}

async function idbPut(storeName: string, key: string, value: unknown): Promise<void> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, "readwrite");
    tx.objectStore(storeName).put(value, key);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

/** Real IndexedDB-backed persistence -- survives reload/app-restart while offline. */
export function createIndexedDbBackend(): OfflineScanBackend {
  async function load<T>(storeName: string, key: string): Promise<T | null> {
    return hasIndexedDb() ? ((await idbGet<T>(storeName, key)) ?? null) : null;
  }
  async function save(storeName: string, key: string, value: unknown): Promise<void> {
    if (hasIndexedDb()) {
      await idbPut(storeName, key, value);
    }
  }
  return {
    loadSync: (session) => load<StoredSync>(STORE_SYNC, syncKey(session)),
    saveSync: (session, sync) => save(STORE_SYNC, syncKey(session), sync),
    loadContext: (eventId) => load<ScanContext>(STORE_SYNC, `context:${eventId}`),
    saveContext: (eventId, context) => save(STORE_SYNC, `context:${eventId}`, context),
    loadQueue: async () => (await load<PendingScan[]>(STORE_QUEUE, QUEUE_KEY)) ?? [],
    saveQueue: (queue) => save(STORE_QUEUE, QUEUE_KEY, queue),
  };
}

// ---------------------------------------------------------------------------
// High-level store -- wires backend + pure functions + an in-memory read cache
// ---------------------------------------------------------------------------

export type EnqueueResult =
  { accepted: true; scan: PendingScan } | { accepted: false; outcome: OfflineValidationOutcome };

export type ReconcileSummary = {
  synced: number;
  conflict: number;
  rejected: number;
};

export class OfflineScanStore {
  private readonly backend: OfflineScanBackend;
  private session: ScanSession | null = null;
  private sync: StoredSync | null = null;
  private cache: SyncedTicketCache = new Map();
  private queue: PendingScan[] = [];
  private hydrated = false;
  private reconciling = false;

  constructor(backend: OfflineScanBackend = createIndexedDbBackend()) {
    this.backend = backend;
  }

  /** Loads the queue. Settled scans too old to matter are dropped here. */
  async hydrate(nowMs: number = Date.now()): Promise<void> {
    const queue = await this.backend.loadQueue();
    this.queue = queue.filter(
      (item) =>
        item.status === "pending" ||
        nowMs - new Date(item.scannedAt).getTime() < SETTLED_SCAN_TTL_MS,
    );
    this.hydrated = true;
  }

  /** Switches to one event date and loads what was last synced for it. */
  async selectSession(session: ScanSession): Promise<void> {
    this.session = session;
    this.setSync(null);
    const stored = await this.backend.loadSync(session);
    // A slower load must not overwrite a newer choice or a fresher download.
    if (this.session === session && !this.sync) {
      this.setSync(stored);
    }
  }

  private setSync(sync: StoredSync | null): void {
    this.sync = sync;
    this.cache = sync ? buildSyncedTicketCache(sync.payload) : new Map();
  }

  private requireSession(): ScanSession {
    if (!this.hydrated || !this.session) {
      throw new Error("OfflineScanStore needs hydrate() and selectSession() before use");
    }
    return this.session;
  }

  private inSession(item: PendingScan): boolean {
    return (
      this.session !== null &&
      item.eventId === this.session.eventId &&
      item.instanceId === this.session.instanceId
    );
  }

  get lastSync(): ScanSyncResponse | null {
    return this.sync?.payload ?? null;
  }

  get lastSyncedAt(): string | null {
    return this.sync?.syncedAt ?? null;
  }

  loadContext(eventId: string): Promise<ScanContext | null> {
    return this.backend.loadContext(eventId);
  }

  saveContext(eventId: string, context: ScanContext): Promise<void> {
    return this.backend.saveContext(eventId, context);
  }

  ticketContext(ticketId: string): {
    holderName: string | null;
    ticketTypeName: string | null;
    eventTitle: string | null;
    idCheckRequired: boolean;
  } | null {
    const payload = this.lastSync;
    const ticket = payload?.tickets.find((row) => row.ticket_id === ticketId);
    if (!ticket && !payload?.event_title) {
      return null;
    }
    return {
      holderName: ticket?.holder_name ?? null,
      ticketTypeName: ticket?.ticket_type_name ?? null,
      eventTitle: payload?.event_title ?? null,
      idCheckRequired: Boolean(ticket?.id_check_required),
    };
  }

  get queueSnapshot(): PendingScan[] {
    return this.queue.slice();
  }

  /** Everything still to send, whichever date it was scanned for. */
  get pendingCount(): number {
    return this.queue.filter((item) => item.status === "pending").length;
  }

  /** Check-ins this device made for the selected date. */
  get syncedCount(): number {
    return this.queue.filter((item) => item.status === "synced" && this.inSession(item)).length;
  }

  async syncFromServer(payload: ScanSyncResponse, nowMs: number = Date.now()): Promise<void> {
    const session = {
      eventId: payload.event_id,
      instanceId: payload.instance_id,
    };
    const sync = { payload, syncedAt: new Date(nowMs).toISOString() };
    // The date may have been changed while this was downloading.
    if (
      this.session?.eventId === session.eventId &&
      this.session.instanceId === session.instanceId
    ) {
      this.setSync(sync);
    }
    await this.backend.saveSync(session, sync);
  }

  /** Whether this device already let the ticket in (or saw that it was in). */
  private alreadyScanned(ticketId: string): boolean {
    return this.queue.some(
      (item) => item.ticketId === ticketId && item.status !== "rejected" && this.inSession(item),
    );
  }

  /** Validates a raw scanned code against the cached horizon without queueing it. */
  validate(
    raw: string,
    nowMs: number = Date.now(),
  ): { parsed: ParsedScanCode | null; validation: OfflineValidation } {
    const parsed = parseScanCode(raw);
    if (!parsed) {
      return { parsed: null, validation: { outcome: "unknown_ticket" } };
    }
    const validation = validateOfflineScan(this.cache, parsed, nowMs);
    if (validation.outcome === "valid" && this.alreadyScanned(parsed.ticketId)) {
      return { parsed, validation: { outcome: "already_scanned" } };
    }
    return { parsed, validation };
  }

  /** Validates and, if valid, appends a pending check-in to the persisted queue. */
  async enqueueScan(
    raw: string,
    nowMs: number = Date.now(),
    options: { uncertain?: boolean } = {},
  ): Promise<EnqueueResult> {
    const session = this.requireSession();
    const { parsed, validation } = this.validate(raw, nowMs);
    if (!parsed || validation.outcome !== "valid") {
      return { accepted: false, outcome: validation.outcome };
    }

    const scan: PendingScan = {
      ...session,
      id: makeLocalId(),
      ticketId: parsed.ticketId,
      window: parsed.window,
      sig: parsed.sig,
      code: raw.trim(),
      scannedAt: new Date(nowMs).toISOString(),
      status: "pending",
      ...(options.uncertain ? { uncertain: true } : {}),
    };
    this.queue = [...this.queue, scan];
    await this.backend.saveQueue(this.queue);
    return { accepted: true, scan };
  }

  /**
   * Remembers a verdict the server gave online, so the same ticket is caught
   * here if the connection drops before it is shown again.
   */
  async recordServerVerdict(
    ticketId: string,
    status: "synced" | "conflict",
    nowMs: number = Date.now(),
  ): Promise<void> {
    const session = this.requireSession();
    if (status === "conflict" && this.alreadyScanned(ticketId)) {
      return;
    }
    this.queue = [
      ...this.queue,
      {
        ...session,
        id: makeLocalId(),
        ticketId,
        window: currentWindow(nowMs),
        sig: "",
        code: "",
        scannedAt: new Date(nowMs).toISOString(),
        status,
      },
    ];
    await this.backend.saveQueue(this.queue);
  }

  /**
   * Submits every pending scan (via the injected `submit`, which callers wire to
   * POST /tickets/verify/batch) against the date it was scanned for, in small
   * chunks, and merges each answer back as it arrives. A chunk that fails stays
   * pending and never holds up the others. This store never re-derives a
   * check-in decision itself once online.
   */
  async reconcile(
    submit: (session: ScanSession, scans: BatchSubmitScan[]) => Promise<BatchScanResult[]>,
  ): Promise<ReconcileSummary> {
    const current = this.requireSession();
    const summary: ReconcileSummary = { synced: 0, conflict: 0, rejected: 0 };
    if (this.reconciling) {
      return summary;
    }
    this.reconciling = true;
    try {
      const groups = new Map<string, { session: ScanSession; items: PendingScan[] }>();
      for (const item of this.queue) {
        if (item.status !== "pending") continue;
        const session = {
          eventId: item.eventId ?? current.eventId,
          instanceId: item.instanceId ?? current.instanceId,
        };
        const key = syncKey(session);
        const group = groups.get(key) ?? { session, items: [] };
        group.items.push(item);
        groups.set(key, group);
      }

      for (const { session, items } of groups.values()) {
        for (let start = 0; start < items.length; start += SUBMIT_CHUNK_SIZE) {
          const chunk = items.slice(start, start + SUBMIT_CHUNK_SIZE);
          let results: BatchScanResult[];
          const sentAt = new Date().toISOString();
          try {
            results = await submit(
              session,
              chunk.map((item) => ({
                ticket_id: item.ticketId,
                code: item.code,
                scanned_at: item.scannedAt,
              })),
            );
          } catch (error) {
            if (error instanceof ApiError && (error.status === 401 || error.status === 429)) {
              break; // Refused before any ticket was looked at.
            }
            // The server may have checked these in before the answer was lost.
            const lost = new Set(chunk.map((item) => item.id));
            this.queue = this.queue.map((item) =>
              lost.has(item.id)
                ? { ...item, sentAt: [...(item.sentAt ?? []), sentAt].slice(-MAX_SENDS_KEPT) }
                : item,
            );
            await this.backend.saveQueue(this.queue);
            break;
          }
          const reconciled = reconcilePendingWithResults(chunk, results);
          const byId = new Map(reconciled.map((item) => [item.id, item]));
          this.queue = this.queue.map((item) => byId.get(item.id) ?? item);
          await this.backend.saveQueue(this.queue);
          for (const item of reconciled) {
            if (item.status !== "pending") summary[item.status] += 1;
          }
        }
      }
      return summary;
    } finally {
      this.reconciling = false;
    }
  }
}
