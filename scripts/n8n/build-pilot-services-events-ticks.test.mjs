import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "../../infra/n8n/");

const BATCH_Q8 = [
  [
    "event-release.json",
    "/internal/event-release/tick",
    ["scanned", "released", "held", "already_released", "not_eligible", "blocked_cancelled"],
  ],
  [
    "event-refund-jobs.json",
    "/internal/event-refund-jobs/tick",
    [
      "scanned",
      "executed",
      "awaiting_payout",
      "needs_destination",
      "manual_review",
      "completed",
      "retried",
      "dead",
      "skipped",
    ],
  ],
  ["rfq-job-expiry.json", "/internal/jobs/expire-tick", ["scanned", "expired", "skipped"]],
  [
    "service-auto-confirm.json",
    "/internal/job-completion/auto-confirm",
    ["scanned", "confirmed", "skipped"],
  ],
];

function load(name) {
  return JSON.parse(readFileSync(join(root, name), "utf8"));
}

function nodeByName(workflow, name) {
  return workflow.nodes.find((n) => n.name === name);
}

function runCode(node, response) {
  const $input = { first: () => ({ json: response }), all: () => [{ json: response }] };
  return vm.runInNewContext(
    `(() => { ${node.parameters.jsCode} })()`,
    { $input },
    { timeout: 1000 },
  );
}

for (const [file, endpoint, counters] of BATCH_Q8) {
  test(`${file}: inactive money tick with retry, timeout, errorWorkflow, dry-run`, () => {
    const workflow = load(file);
    const http = workflow.nodes.find((n) => n.type === "n8n-nodes-base.httpRequest");
    assert.equal(workflow.active, false);
    assert.equal(workflow.settings.errorWorkflow, "REPLACE_WITH_MONEY_ERROR_WORKFLOW_ID");
    assert.ok(workflow.settings.executionTimeout >= 180);
    if (file === "event-refund-jobs.json") {
      assert.equal(http.retryOnFail, false);
    } else {
      assert.equal(http.retryOnFail, true);
      assert.equal(http.maxTries, 3);
      assert.equal(http.waitBetweenTries, 5000);
    }
    assert.ok(http.parameters.options.response?.response?.fullResponse);
    assert.ok(http.parameters.url.endsWith(endpoint));
    assert.equal(nodeByName(workflow, "Dry Run Enabled?")?.type, "n8n-nodes-base.if");
  });

  test(`${file}: dry-run branch emits zero counters`, () => {
    const dry = nodeByName(load(file), "Emit Dry Run Outcome");
    const out = runCode(dry, {})[0].json;
    assert.equal(out.dry_run, true);
    for (const key of counters) {
      assert.equal(out[key], 0);
    }
  });

  test(`${file}: assert node requires HTTP 200 and valid counters`, () => {
    const check = nodeByName(load(file), "Assert HTTP 200 And Body");
    const good = Object.fromEntries(counters.map((k) => [k, 0]));
    const parsed = runCode(check, { statusCode: 200, body: good })[0].json;
    assert.equal(parsed.dry_run, false);
    for (const key of counters) {
      assert.equal(parsed[key], 0);
    }
    assert.throws(() => runCode(check, { statusCode: 500, body: good }), /HTTP status 500/);
    assert.throws(
      () => runCode(check, { statusCode: 200, body: { ...good, scanned: -1 } }),
      /invalid counter/,
    );
  });
}

test("event-refund-jobs: surfaces dead-letter and manual review", () => {
  const check = nodeByName(load("event-refund-jobs.json"), "Assert HTTP 200 And Body");
  const body = {
    scanned: 1,
    executed: 0,
    awaiting_payout: 0,
    needs_destination: 0,
    manual_review: 1,
    completed: 0,
    retried: 0,
    dead: 0,
    skipped: 0,
  };
  assert.throws(() => runCode(check, { statusCode: 200, body }), /manual review/);
});
test("only an exact 'false' leaves dry-run", () => {
  for (const [file] of BATCH_Q8) {
    const expression = nodeByName(load(file), "Dry Run Enabled?").parameters.conditions
      .conditions[0].leftValue;
    const code = expression.replace(/^=\{\{|\}\}$/g, "");
    const own = file === "service-auto-confirm.json";
    const name = own ? "N8N_SERVICE_AUTO_CONFIRM_DRY_RUN" : "N8N_PILOT_TICKS_DRY_RUN";
    const run = (value) => vm.runInNewContext(code, { $env: { [name]: value } });
    assert.equal(run("false"), "false");
    for (const value of [undefined, "", "TRUE", "true", "1", "False"]) {
      assert.equal(run(value), "true");
    }
  }
});

test("service-auto-confirm: the other ticks' switch never arms it", () => {
  const workflow = load("service-auto-confirm.json");
  const code = nodeByName(
    workflow,
    "Dry Run Enabled?",
  ).parameters.conditions.conditions[0].leftValue.replace(/^=\{\{|\}\}$/g, "");
  const $env = { N8N_PILOT_TICKS_DRY_RUN: "false" };
  assert.equal(vm.runInNewContext(code, { $env }), "true");
  assert.equal(workflow.active, false);
  assert.match(workflow.meta.description, /^KEEP INACTIVE in the pilot/);
});

test("event-refund-jobs: a parked refund fails the run", () => {
  const check = nodeByName(load("event-refund-jobs.json"), "Assert HTTP 200 And Body");
  const body = Object.fromEntries(BATCH_Q8[1][2].map((key) => [key, 0]));
  assert.throws(
    () => runCode(check, { statusCode: 200, body: { ...body, needs_destination: 1 } }),
    /payout destination/,
  );
});

test("event-release: unread orders fail the run", () => {
  const workflow = load("event-release.json");
  const http = workflow.nodes.find((n) => n.type === "n8n-nodes-base.httpRequest");
  assert.deepEqual(JSON.parse(http.parameters.jsonBody), { limit: 200 });
  const check = nodeByName(workflow, "Assert HTTP 200 And Body");
  const body = Object.fromEntries(BATCH_Q8[0][2].map((key) => [key, 0]));
  assert.throws(
    () => runCode(check, { statusCode: 200, body: { ...body, next_cursor: "x" } }),
    /unread/,
  );
});

test("the execution timeout outlasts every attempt", () => {
  for (const [file] of BATCH_Q8) {
    const workflow = load(file);
    const http = workflow.nodes.find((n) => n.type === "n8n-nodes-base.httpRequest");
    const tries = http.retryOnFail ? http.maxTries : 1;
    const worstMs =
      tries * http.parameters.options.timeout + (tries - 1) * (http.waitBetweenTries ?? 0);
    assert.ok(workflow.settings.executionTimeout * 1000 > worstMs, file);
  }
});
