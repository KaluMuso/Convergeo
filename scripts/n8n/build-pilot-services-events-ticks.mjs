/**
 * Generates the four pilot services/events money ticks in infra/n8n/ (Batch Q8).
 * Run: node scripts/n8n/build-pilot-services-events-ticks.mjs
 */
import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const outDir = join(__dirname, "../../infra/n8n");

const DRY_RUN_ENV = "N8N_PILOT_TICKS_DRY_RUN";
// Its own switch, so turning on the other ticks never arms the one that can release money.
const AUTO_CONFIRM_DRY_RUN_ENV = "N8N_SERVICE_AUTO_CONFIRM_DRY_RUN";
const ERROR_WORKFLOW = "REPLACE_WITH_MONEY_ERROR_WORKFLOW_ID";

const INTEGER_GUARD = `function validInt(v, key) {
  if (!Number.isSafeInteger(v) || v < 0) throw new Error('tick invalid counter: ' + key);
}`;

const HTTP_PARSE = `const item = $input.first();
if (!item || !item.json) throw new Error('tick returned no HTTP item');
const res = item.json;
const status = res.statusCode;
if (status !== 200) throw new Error('tick HTTP status ' + status);
let body = res.body;
if (body === null || body === undefined) throw new Error('tick missing body');
if (typeof body === 'string') {
  try { body = JSON.parse(body); } catch (e) { throw new Error('tick body is not JSON'); }
}
if (!body || typeof body !== 'object' || Array.isArray(body)) {
  throw new Error('tick body must be a JSON object');
}
${INTEGER_GUARD}`;

function dryRunCode(zeroKeys) {
  const zeros = zeroKeys.map((k) => `${k}: 0`).join(", ");
  return `return [{ json: { dry_run: true, ${zeros} } }];`;
}

function assertCode(counterKeys, extra = "") {
  const validations = counterKeys.map((k) => `validInt(body.${k}, '${k}');`).join("\n");
  const pick = counterKeys.map((k) => `${k}: body.${k}`).join(", ");
  return `${HTTP_PARSE}
${validations}
${extra}
return [{ json: { dry_run: false, ${pick} } }];`;
}

function httpOptions(timeoutMs) {
  return {
    timeout: timeoutMs,
    response: {
      response: {
        fullResponse: true,
        responseFormat: "json",
      },
    },
  };
}

function buildWorkflow(spec) {
  const nodes = [
    {
      parameters: {
        rule: {
          interval: spec.schedule,
        },
      },
      id: "schedule-trigger",
      name: spec.scheduleName,
      type: "n8n-nodes-base.scheduleTrigger",
      typeVersion: 1.2,
      position: [260, 300],
    },
    {
      parameters: {
        conditions: {
          options: {
            caseSensitive: true,
            leftValue: "",
            typeValidation: "strict",
          },
          conditions: [
            {
              id: "dry-run-on",
              leftValue: `={{ $env.${spec.dryRunEnv ?? DRY_RUN_ENV} === 'false' ? 'false' : 'true' }}`,
              rightValue: "true",
              operator: {
                type: "string",
                operation: "equals",
              },
            },
          ],
          combinator: "and",
        },
        options: {},
      },
      id: "if-dry-run",
      name: "Dry Run Enabled?",
      type: "n8n-nodes-base.if",
      typeVersion: 2.2,
      position: [520, 300],
    },
    {
      parameters: {
        mode: "runOnceForAllItems",
        language: "javaScript",
        jsCode: spec.dryRunJs,
      },
      id: "dry-run-outcome",
      name: "Emit Dry Run Outcome",
      type: "n8n-nodes-base.code",
      typeVersion: 2,
      position: [780, 180],
    },
    {
      parameters: {
        method: "POST",
        url: `={{$env.API_URL}}${spec.path}`,
        authentication: "genericCredentialType",
        genericAuthType: "httpHeaderAuth",
        sendHeaders: true,
        headerParameters: {
          parameters: [
            {
              name: "X-Internal-Token",
              value: `={{$env.${spec.tokenEnv}}}`,
            },
          ],
        },
        ...(spec.requestBody
          ? { sendBody: true, specifyBody: "json", jsonBody: JSON.stringify(spec.requestBody) }
          : {}),
        options: httpOptions(spec.timeoutMs),
      },
      id: "http-tick",
      name: spec.httpNodeName,
      type: "n8n-nodes-base.httpRequest",
      typeVersion: 4.2,
      position: [780, 420],
      ...(spec.singleAttempt
        ? { retryOnFail: false }
        : { retryOnFail: true, maxTries: 3, waitBetweenTries: 5000 }),
      credentials: {
        httpHeaderAuth: {
          id: "REPLACE_WITH_CREDENTIAL_ID",
          name: spec.credentialName,
        },
      },
    },
    {
      parameters: {
        mode: "runOnceForAllItems",
        language: "javaScript",
        jsCode: spec.assertJs,
      },
      id: "assert-tick-outcome",
      name: "Assert HTTP 200 And Body",
      type: "n8n-nodes-base.code",
      typeVersion: 2,
      position: [1040, 420],
    },
  ];

  const connections = {
    [spec.scheduleName]: {
      main: [[{ node: "Dry Run Enabled?", type: "main", index: 0 }]],
    },
    "Dry Run Enabled?": {
      main: [
        [{ node: "Emit Dry Run Outcome", type: "main", index: 0 }],
        [{ node: spec.httpNodeName, type: "main", index: 0 }],
      ],
    },
    [spec.httpNodeName]: {
      main: [[{ node: "Assert HTTP 200 And Body", type: "main", index: 0 }]],
    },
  };

  return {
    name: spec.workflowName,
    nodes,
    connections,
    active: false,
    settings: {
      executionOrder: "v1",
      executionTimeout: spec.executionTimeoutSec,
      errorWorkflow: ERROR_WORKFLOW,
    },
    versionId: spec.versionId,
    meta: {
      templateCredsSetupCompleted: false,
      description: spec.metaDescription,
    },
    tags: spec.tags,
  };
}

const RELEASE_COUNTERS = [
  "scanned",
  "released",
  "held",
  "already_released",
  "not_eligible",
  "blocked_cancelled",
];

const REFUND_COUNTERS = [
  "scanned",
  "executed",
  "awaiting_payout",
  "needs_destination",
  "manual_review",
  "completed",
  "retried",
  "dead",
  "skipped",
];

const RFQ_COUNTERS = ["scanned", "expired", "skipped"];

const SERVICE_COUNTERS = ["scanned", "confirmed", "skipped"];

const SPECS = [
  {
    file: "event-release.json",
    workflowName: "Event Escrow Release Tick",
    versionId: "batch-q8-event-release",
    scheduleName: "Every Hour",
    schedule: [{ field: "hours", hoursInterval: 1 }],
    path: "/internal/event-release/tick",
    tokenEnv: "INTERNAL_EVENT_RELEASE_TOKEN",
    credentialName: "Vergeo5 Internal Event Release",
    httpNodeName: "Release Due Event Escrow Phases",
    requestBody: { limit: 200 },
    timeoutMs: 120000,
    executionTimeoutSec: 420,
    dryRunJs: dryRunCode(RELEASE_COUNTERS),
    assertJs: assertCode(
      RELEASE_COUNTERS,
      `if (body.next_cursor) throw new Error('Event release left orders unread after ' + body.scanned + ' item(s)');`,
    ),
    metaDescription:
      "Pilot events tick (inactive). POST /internal/event-release/tick with transport retry, HTTP 200/body assertion, execution timeout, settings.errorWorkflow -> money-workflow-error-alert (bind REPLACE_WITH_MONEY_ERROR_WORKFLOW_ID on import). Set N8N_PILOT_TICKS_DRY_RUN=true to skip the API call. Activate only per docs/ops/n8n-pilot-services-events-activation.md.",
    tags: [
      { name: "M10", createdAt: "2026-12-19T00:00:00.000Z", updatedAt: "2026-12-19T00:00:00.000Z" },
      {
        name: "Batch-Q8",
        createdAt: "2026-12-19T00:00:00.000Z",
        updatedAt: "2026-12-19T00:00:00.000Z",
      },
    ],
  },
  {
    file: "event-refund-jobs.json",
    workflowName: "Event Cancellation Refund Jobs Tick",
    versionId: "batch-q8-event-refund-jobs",
    scheduleName: "Every Five Minutes",
    schedule: [{ field: "minutes", minutesInterval: 5 }],
    path: "/internal/event-refund-jobs/tick",
    tokenEnv: "INTERNAL_EVENT_REFUND_JOBS_TOKEN",
    credentialName: "Vergeo5 Internal Event Refund Jobs",
    httpNodeName: "Sweep Cancellation Refund Jobs",
    // A retry only sweeps what is still queued, so it would report zero dead jobs.
    singleAttempt: true,
    timeoutMs: 120000,
    executionTimeoutSec: 300,
    dryRunJs: dryRunCode(REFUND_COUNTERS),
    assertJs: assertCode(
      REFUND_COUNTERS,
      `if (body.dead > 0) throw new Error('Event refund jobs dead-lettered ' + body.dead + ' item(s)');
if (body.manual_review > 0) throw new Error('Event refund jobs need manual review for ' + body.manual_review + ' item(s)');
if (body.needs_destination > 0) throw new Error('Event refund jobs need a payout destination for ' + body.needs_destination + ' item(s)');`,
    ),
    metaDescription:
      "Pilot events cancellation refunds (inactive). Fails the run when dead, manual_review or needs_destination counters are non-zero so the money error handler pages ops. One attempt per run (the schedule is the retry); bind settings.errorWorkflow to money-workflow-error-alert on import. N8N_PILOT_TICKS_DRY_RUN skips the HTTP call.",
    tags: [
      { name: "M10", createdAt: "2026-12-19T00:00:00.000Z", updatedAt: "2026-12-19T00:00:00.000Z" },
      {
        name: "Batch-Q8",
        createdAt: "2026-12-19T00:00:00.000Z",
        updatedAt: "2026-12-19T00:00:00.000Z",
      },
    ],
  },
  {
    file: "rfq-job-expiry.json",
    workflowName: "RFQ Job Expiry Tick",
    versionId: "batch-q8-rfq-job-expiry",
    scheduleName: "Every Six Hours",
    schedule: [{ field: "hours", hoursInterval: 6 }],
    path: "/internal/jobs/expire-tick",
    tokenEnv: "INTERNAL_JOB_JOBS_TOKEN",
    credentialName: "Vergeo5 Internal Job Jobs",
    httpNodeName: "Expire Stale Open RFQ Jobs",
    timeoutMs: 60000,
    executionTimeoutSec: 240,
    dryRunJs: dryRunCode(RFQ_COUNTERS),
    assertJs: assertCode(RFQ_COUNTERS),
    metaDescription:
      "Pilot services RFQ expiry (inactive). Auto-closes open jobs with no accepted quote after the API window. Transport retry, HTTP assertion, errorWorkflow -> money-workflow-error-alert, N8N_PILOT_TICKS_DRY_RUN for wiring tests without writes.",
    tags: [
      { name: "M11", createdAt: "2026-12-19T00:00:00.000Z", updatedAt: "2026-12-19T00:00:00.000Z" },
      {
        name: "Batch-Q8",
        createdAt: "2026-12-19T00:00:00.000Z",
        updatedAt: "2026-12-19T00:00:00.000Z",
      },
    ],
  },
  {
    file: "service-auto-confirm.json",
    workflowName: "Service Job Auto-Confirm Tick",
    versionId: "batch-q8-service-auto-confirm",
    scheduleName: "Every Hour",
    schedule: [{ field: "hours", hoursInterval: 1 }],
    path: "/internal/job-completion/auto-confirm",
    tokenEnv: "INTERNAL_JOB_COMPLETION_TOKEN",
    credentialName: "Vergeo5 Internal Job Completion",
    httpNodeName: "Auto-Confirm Due Service Jobs",
    timeoutMs: 120000,
    executionTimeoutSec: 420,
    dryRunJs: dryRunCode(SERVICE_COUNTERS),
    assertJs: assertCode(SERVICE_COUNTERS),
    dryRunEnv: AUTO_CONFIRM_DRY_RUN_ENV,
    metaDescription:
      "KEEP INACTIVE in the pilot (founder decision, 25 Dec 2026: nothing is released automatically when the customer stays quiet). Services auto-confirm after provider-complete window. May trigger escrow release — bind settings.errorWorkflow to money-workflow-error-alert before activation. Unless N8N_SERVICE_AUTO_CONFIRM_DRY_RUN=false it skips the POST for schedule wiring checks.",
    tags: [
      { name: "M11", createdAt: "2026-12-19T00:00:00.000Z", updatedAt: "2026-12-19T00:00:00.000Z" },
      {
        name: "Batch-Q8",
        createdAt: "2026-12-19T00:00:00.000Z",
        updatedAt: "2026-12-19T00:00:00.000Z",
      },
    ],
  },
];

for (const spec of SPECS) {
  const workflow = buildWorkflow(spec);
  const path = join(outDir, spec.file);
  writeFileSync(path, `${JSON.stringify(workflow, null, 2)}\n`, "utf8");
  console.log(`wrote ${path}`);
}
