/* global structuredClone */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { test } from "node:test";
import { URL } from "node:url";

import {
  evaluateAssertions,
  runPerformance,
  representativeRun,
  validatePolicy,
  auditWithChrome,
  classifyChromeStderr,
  sourceIdentity,
  traceDiagnostics,
  INCOMPLETE_LOAD_WARNING,
  seedCheckoutCart,
  CHECKOUT_FIXTURE_LISTING_ID,
} from "./lighthouse-runner.mjs";

const config = JSON.parse(
  await readFile(new URL("../../lighthouserc.json", import.meta.url), "utf8"),
);
const puppeteerPackage = JSON.parse(
  await readFile(
    new URL(import.meta.resolve("puppeteer/package.json")),
    "utf8",
  ),
);
const makeReport = (url) => ({
  requestedUrl: url,
  finalUrl: url,
  lighthouseVersion: "fixture",
  categories: {
    performance: { score: 0.8 },
    accessibility: { score: 0.95 },
    seo: { score: 0.8 },
    "best-practices": { score: 0.9 },
  },
  audits: {
    "largest-contentful-paint": { numericValue: 3000 },
    "first-contentful-paint": { numericValue: 1000 },
    interactive: { numericValue: 1500 },
  },
});
const allReports = () =>
  config.ci.collect.url.flatMap((url) =>
    Array.from({ length: 3 }, () => makeReport(url)),
  );

test("trace diagnostics retain only allowlisted counts and relative frame timings", () => {
  const privateUrl =
    "https://private.example/path?token=PRIVATE_TRACE_SENTINEL";
  const traceEvents = [
    {
      name: "TracingStartedInBrowser",
      cat: "__metadata",
      ts: 100000,
      args: {
        data: {
          frames: [{ frame: "private-main", processId: 9, url: privateUrl }],
        },
      },
    },
    {
      name: "clock_sync",
      cat: "__metadata",
      ts: 101000,
      args: { sync_id: "PRIVATE_TRACE_SENTINEL" },
    },
    {
      name: "navigationStart",
      cat: "devtools.timeline",
      ts: 104000,
      args: { frame: "private-other", data: { documentLoaderURL: privateUrl } },
    },
    {
      name: "navigationStart",
      cat: "devtools.timeline",
      ts: 105000,
      args: { frame: "private-main", data: { documentLoaderURL: privateUrl } },
    },
    {
      name: "FrameCommittedInBrowser",
      cat: "loading",
      ts: 108000,
      args: { data: { frame: "private-main", url: privateUrl } },
    },
    {
      name: "ResourceSendRequest",
      cat: "devtools.timeline",
      ts: 109000,
      args: { data: { frame: "private-main", url: privateUrl } },
    },
  ];
  const summary = traceDiagnostics(traceEvents);
  assert.equal(summary.status, "available");
  assert.equal(summary.event_count, 6);
  assert.equal(summary.key_event_count, 6);
  assert.equal(summary.duration_ms, 9);
  assert.equal(summary.main_frame_source, "browser");
  assert.equal(summary.counts.navigation_start, 2);
  assert.equal(summary.counts.navigation_start_any_category, 2);
  assert.equal(summary.counts.acceptable_document_navigation, 2);
  assert.equal(summary.counts.main_frame_document_navigation, 1);
  assert.equal(summary.counts.main_frame_commit, 1);
  assert.equal(summary.first_offset_ms.clock_sync, 1);
  assert.equal(summary.first_offset_ms.navigation_start, 4);
  assert.equal(summary.first_offset_ms.main_frame_document_navigation, 5);
  assert.equal(summary.first_offset_ms.main_frame_commit, 8);
  assert.ok(!JSON.stringify(summary).includes("PRIVATE_"));
  assert.deepEqual(traceDiagnostics(undefined), { status: "unavailable" });
  const noNav = traceDiagnostics(
    traceEvents.filter((event) => event.name !== "navigationStart"),
  );
  assert.equal(noNav.counts.navigation_start, 0);
  assert.equal(noNav.counts.main_frame_document_navigation, 0);
  assert.equal(noNav.first_offset_ms.document_navigation, null);
  const wrongCategory = traceDiagnostics(
    traceEvents.map((event) =>
      event.name === "navigationStart" ? { ...event, cat: "unrelated" } : event,
    ),
  );
  assert.equal(wrongCategory.counts.navigation_start_any_category, 2);
  assert.equal(wrongCategory.counts.navigation_start, 0);
});

test("trace frame selection follows sorted first-event and first-root rules", () => {
  const events = [
    {
      name: "TracingStartedInBrowser",
      cat: "__metadata",
      ts: 200000,
      args: { data: { frames: [{ frame: "late-frame", processId: 2 }] } },
    },
    {
      name: "TracingStartedInBrowser",
      cat: "__metadata",
      ts: 100000,
      args: { data: { frames: [{ frame: "early-frame", processId: 1 }] } },
    },
    {
      name: "navigationStart",
      cat: "devtools.timeline",
      ts: 120000,
      args: {
        frame: "early-frame",
        data: { documentLoaderURL: "https://example.test/" },
      },
    },
  ];
  const sorted = traceDiagnostics(events);
  assert.equal(sorted.main_frame_source, "browser");
  assert.equal(sorted.counts.main_frame_document_navigation, 1);
  assert.equal(sorted.first_offset_ms.tracing_started_in_browser, 0);

  const incompleteFirstRoot = traceDiagnostics([
    {
      name: "TracingStartedInBrowser",
      cat: "__metadata",
      ts: 100000,
      args: {
        data: {
          frames: [
            { frame: "incomplete-root" },
            { frame: "later-root", processId: 2 },
          ],
        },
      },
    },
    {
      name: "TracingStartedInPage",
      cat: "__metadata",
      ts: 110000,
      pid: 3,
      args: { data: { page: "page-fallback" } },
    },
  ]);
  assert.equal(incompleteFirstRoot.main_frame_source, "page");
});

test("trace navigation fallback does not skip a mismatching first candidate", () => {
  const events = [
    {
      name: "ResourceSendRequest",
      cat: "devtools.timeline",
      ts: 100000,
      pid: 1,
      tid: 1,
      args: {},
    },
    {
      name: "navigationStart",
      cat: "devtools.timeline",
      ts: 110000,
      pid: 2,
      tid: 2,
      args: {
        frame: "unmatched-first",
        data: {
          isLoadingMainFrame: true,
          documentLoaderURL: "https://example.test/",
        },
      },
    },
    {
      name: "navigationStart",
      cat: "devtools.timeline",
      ts: 120000,
      pid: 1,
      tid: 1,
      args: {
        frame: "matched-second",
        data: {
          isLoadingMainFrame: true,
          documentLoaderURL: "https://example.test/",
        },
      },
    },
  ];
  const summary = traceDiagnostics(events);
  assert.equal(summary.main_frame_source, "unknown");
  assert.equal(summary.counts.navigation_start, 2);
  assert.equal(summary.counts.main_frame_navigation, 0);
});
// Read source identity from the real checkout, including in hosted CI. Only
// fixture output moves to a private temporary directory; runtime checks stay strict.
const fixtureConfig = (dir) => {
  const fixture = structuredClone(config);
  fixture.ci.upload.outputDir = join(dir, ".lighthouseci");
  return fixture;
};
const metric = (results, url, id) =>
  results.find(
    (r) =>
      r.url === url &&
      (r.auditProperty ? `categories:${r.auditProperty}` : r.auditId) === id,
  );

// Explicit expected policy: changing thresholds or aggregation requires a reviewed test change.
test("all six URL policies, mobile profile and three-run contract remain unchanged", () => {
  assert.equal(config.ci.collect.numberOfRuns, 3);
  assert.deepEqual(
    config.ci.collect.url.map((u) => new URL(u).pathname),
    [
      "/en",
      "/en/c/electronics",
      "/en/p/smartphone-x1",
      "/en/search",
      "/en/checkout",
      "/en/cart",
    ],
  );
  assert.deepEqual(config.ci.collect.settings, {
    formFactor: "mobile",
    screenEmulation: {
      mobile: true,
      width: 360,
      height: 740,
      deviceScaleFactor: 2,
      disabled: false,
    },
    throttling: {
      rttMs: 150,
      throughputKbps: 1600,
      requestLatencyMs: 150,
      downloadThroughputKbps: 1600,
      uploadThroughputKbps: 750,
      cpuSlowdownMultiplier: 4,
    },
    onlyCategories: ["performance", "accessibility", "seo", "best-practices"],
  });
  for (const url of config.ci.collect.url) {
    const checkout = url.endsWith("checkout"),
      search = url.endsWith("search") || url.endsWith("cart");
    const rows = config.ci.assert.assertMatrix.filter((r) =>
      new RegExp(r.matchingUrlPattern).test(url),
    );
    assert.equal(rows.length, 1);
    assert.deepEqual(rows[0].assertions, {
      "categories:accessibility": ["error", { minScore: 0.9 }],
      "categories:best-practices": ["error", { minScore: 0.85 }],
      "categories:seo": [
        checkout ? "warn" : "error",
        { minScore: checkout || search ? 0.4 : 0.75 },
      ],
      "categories:performance": [
        "error",
        { minScore: 0.5, aggregationMethod: "median" },
      ],
      "largest-contentful-paint": [
        "error",
        {
          maxNumericValue: checkout ? 7200 : 6500,
          aggregationMethod: "median",
        },
      ],
    });
  }
  assert.equal(evaluateAssertions(config, allReports()).length, 30);
});

for (const url of config.ci.collect.url) {
  test(`median and optimistic aggregation, equality boundaries: ${new URL(url).pathname}`, () => {
    const reports = allReports(),
      runs = reports.filter((r) => r.requestedUrl === url);
    const ceiling = url.endsWith("checkout") ? 7200 : 6500;
    runs.forEach((r, i) => {
      r.categories.performance.score = [0.1, 0.5, 0.9][i];
      r.audits["largest-contentful-paint"].numericValue = [
        1,
        ceiling,
        ceiling + 500,
      ][i];
      r.categories.accessibility.score = [0, 0, 0.9][i];
    });
    let results = evaluateAssertions(config, reports);
    assert.equal(metric(results, url, "categories:performance").actual, 0.5);
    assert.equal(
      metric(results, url, "largest-contentful-paint").actual,
      ceiling,
    );
    assert.equal(metric(results, url, "categories:accessibility").actual, 0.9);
    assert.ok(results.every((r) => r.passed));
    runs[1].categories.performance.score = 0.49;
    runs[1].audits["largest-contentful-paint"].numericValue = ceiling + 1;
    results = evaluateAssertions(config, reports);
    assert.equal(metric(results, url, "categories:performance").passed, false);
    assert.equal(
      metric(results, url, "largest-contentful-paint").passed,
      false,
    );
  });
}

test("missing/null audit values and pessimistic aggregation preserve LHCI behavior", () => {
  let reports = allReports();
  const url = reports[0].requestedUrl;
  delete reports[0].categories.accessibility;
  const missing = metric(
    evaluateAssertions(config, reports),
    url,
    "categories:accessibility",
  );
  assert.equal(missing.name, "auditRan");
  assert.equal(missing.passed, false);
  reports = allReports();
  reports[0].categories.performance.score = null;
  assert.equal(
    metric(evaluateAssertions(config, reports), url, "categories:performance")
      .actual,
    0.8,
  );
  const pessimistic = structuredClone(config);
  pessimistic.ci.assert.assertMatrix.forEach((r) => {
    r.assertions["categories:performance"][1].aggregationMethod = "pessimistic";
  });
  assert.equal(
    metric(
      evaluateAssertions(pessimistic, reports),
      url,
      "categories:performance",
    ).passed,
    false,
  );
  reports.slice(0, 3).forEach((r) => {
    r.categories.performance.score = null;
  });
  assert.equal(
    metric(evaluateAssertions(config, reports), url, "categories:performance")
      .passed,
    false,
  );
});

test("missing runs, unexpected reports, runtime errors and unmatched redirects fail closed", () => {
  assert.throws(
    () => evaluateAssertions(config, allReports().slice(1)),
    /Incomplete/,
  );
  assert.throws(
    () =>
      evaluateAssertions(config, [
        ...allReports(),
        makeReport("http://localhost:3000/other"),
      ]),
    /Unexpected/,
  );
  const bad = allReports();
  bad[0].runtimeError = { code: "FAILED_DOCUMENT_REQUEST" };
  assert.throws(() => evaluateAssertions(config, bad), /failed collection/);
  const redirect = allReports();
  redirect.slice(0, 3).forEach((r) => {
    r.finalUrl = "http://localhost:3000/login";
  });
  assert.throws(() => evaluateAssertions(config, redirect), /No assertions/);
});

test("unsupported policy cannot silently disable assertion coverage", () => {
  for (const mutate of [
    (c) => {
      c.ci.collect.numberOfRuns = 1;
    },
    (c) => {
      c.ci.assert.assertMatrix[0].assertions["categories:performance"][0] =
        "off";
    },
    (c) => {
      c.ci.assert.assertMatrix[0].assertions[
        "categories:performance"
      ][1].maxScore = 1;
    },
    (c) => {
      c.ci.assert.assertMatrix[0].assertions[
        "categories:performance"
      ][1].aggregationMethod = "made-up";
    },
    (c) => {
      c.ci.assert.assertMatrix.pop();
    },
    (c) => {
      c.ci.upload.target = "temporary-public-storage";
    },
  ]) {
    const changed = structuredClone(config);
    mutate(changed);
    assert.throws(() => validatePolicy(changed));
  }
});

test("representative report selection follows FCP/TTI proximity, not assertion aggregation", () => {
  const runs = [makeReport("u"), makeReport("u"), makeReport("u")];
  runs.forEach((r, i) => {
    r.audits["first-contentful-paint"].numericValue = [100, 200, 300][i];
    r.audits.interactive.numericValue = [500, 600, 700][i];
  });
  assert.equal(representativeRun(runs), runs[1]);
});

test("a complete report count with a load-timeout warning cannot qualify assertions", () => {
  const reports = allReports();
  reports[8].runWarnings = [INCOMPLETE_LOAD_WARNING];
  assert.throws(() => evaluateAssertions(config, reports), /failed collection/);
});

for (const scenario of [
  "pass",
  "warn",
  "notice",
  "incomplete-load",
  "threshold",
  "collection",
  "runtime",
  "missing-html",
]) {
  test(`orchestration / artifacts / failure exit: ${scenario}`, async () => {
    const dir = await mkdtemp(join(tmpdir(), "performance-contract-"));
    let calls = 0;
    try {
      const result = await runPerformance(fixtureConfig(dir), {
        audit: async (url, settings) => {
          calls++;
          assert.deepEqual(settings, config.ci.collect.settings);
          if (scenario === "collection")
            throw new Error("fixture Chrome failed");
          const lhr = makeReport(url);
          if (scenario === "warn" && url.endsWith("checkout"))
            lhr.categories.seo.score = 0;
          if (scenario === "threshold") lhr.categories.performance.score = 0.49;
          if (scenario === "runtime")
            lhr.runtimeError = { code: "FIXTURE_ERROR" };
          if (scenario === "notice")
            lhr.runWarnings = ["Informational fixture notice"];
          if (scenario === "incomplete-load")
            lhr.runWarnings = [INCOMPLETE_LOAD_WARNING];
          return {
            lhr,
            browserVersion: "155.0.8059.39",
            contentReadiness: {
              passed: true,
              reason: "explicit_synthetic_fixture",
            },
            report:
              scenario === "missing-html"
                ? undefined
                : "<!doctype html><title>fixture</title>",
          };
        },
      });
      const failure = !["pass", "warn", "notice"].includes(scenario);
      assert.equal(result.exitCode, failure ? 1 : 0);
      const output = join(dir, ".lighthouseci");
      const summary = JSON.parse(
        await readFile(join(output, "run-summary.json")),
      );
      const manifest = JSON.parse(
        await readFile(join(output, "manifest.json")),
      );
      const assertions = JSON.parse(
        await readFile(join(output, "assertion-results.json")),
      );
      assert.equal(summary.exitCode, result.exitCode);
      assert.equal(summary.puppeteerVersion, puppeteerPackage.version);
      assert.match(summary.nodeVersion, /^v\d+\./);
      if (["pass", "warn", "notice", "threshold"].includes(scenario)) {
        assert.deepEqual(summary.browserVersions, ["155.0.8059.39"]);
        assert.equal(calls, 18);
        assert.equal(manifest.length, 18);
        assert.equal(manifest.filter((r) => r.isRepresentativeRun).length, 6);
        assert.equal(new Set(manifest.map((r) => r.jsonPath)).size, 18);
        for (const row of manifest) {
          assert.ok(
            (await readFile(row.htmlPath, "utf8")).startsWith("<!doctype"),
          );
          assert.equal(
            JSON.parse(await readFile(row.jsonPath)).requestedUrl,
            row.url,
          );
        }
      } else {
        assert.equal(calls, 1);
        assert.ok(summary.errors.length);
      }
      if (scenario === "warn")
        assert.deepEqual(
          assertions.map((a) => a.level),
          ["warn"],
        );
      if (scenario === "threshold")
        assert.equal(assertions.filter((a) => a.level === "error").length, 6);
      if (scenario === "notice") {
        assert.equal(summary.warnings.length, 18);
        assert.deepEqual(summary.warnings[0], {
          url: config.ci.collect.url[0],
          run: 1,
          messages: ["Informational fixture notice"],
        });
      }
      if (scenario === "incomplete-load") {
        assert.equal(manifest.length, 1);
        assert.equal(manifest[0].url, config.ci.collect.url[0]);
        assert.deepEqual(summary.warnings, [
          {
            url: config.ci.collect.url[0],
            run: 1,
            messages: [INCOMPLETE_LOAD_WARNING],
          },
        ]);
        assert.deepEqual(
          JSON.parse(await readFile(manifest[0].jsonPath)).runWarnings,
          [INCOMPLETE_LOAD_WARNING],
        );
        assert.ok(
          (await readFile(manifest[0].htmlPath, "utf8")).startsWith(
            "<!doctype",
          ),
        );
        assert.match(summary.errors[0].message, /Incomplete collection/);
        assert.deepEqual(assertions, []);
      }
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  });
}

test("one NO_NAVSTART trace retry retains evidence and all valid budget samples", async () => {
  const dir = await mkdtemp(join(tmpdir(), "performance-trace-retry-"));
  const previous = process.env.CI_PERF_HARNESS;
  process.env.CI_PERF_HARNESS = "1";
  const contexts = [];
  let calls = 0;
  try {
    const result = await runPerformance(fixtureConfig(dir), {
      audit: async (url, _settings, _dependencies, context) => {
        calls++;
        contexts.push(context);
        const lhr = makeReport(url);
        if (calls === 1) {
          lhr.runtimeError = { code: "NO_NAVSTART" };
          lhr.categories.performance.score = null;
          for (const audit of Object.values(lhr.audits))
            audit.numericValue = null;
        }
        return {
          lhr,
          report: "<!doctype html><title>trace fixture</title>",
          contentReadiness:
            calls === 1
              ? undefined
              : { passed: true, reason: "explicit_synthetic_fixture" },
        };
      },
    });
    assert.equal(result.exitCode, 0);
    assert.equal(calls, 19);
    assert.equal(contexts[0].run, contexts[1].run);
    assert.notEqual(contexts[0].diagnosticsPath, contexts[1].diagnosticsPath);
    const output = join(dir, ".lighthouseci");
    const summary = JSON.parse(
      await readFile(join(output, "run-summary.json")),
    );
    const manifest = JSON.parse(await readFile(join(output, "manifest.json")));
    assert.deepEqual(summary.errors, []);
    assert.equal(summary.collectionRetries.length, 1);
    assert.equal(summary.collectionRetries[0].code, "NO_NAVSTART");
    assert.equal(
      JSON.parse(await readFile(summary.collectionRetries[0].jsonPath))
        .runtimeError.code,
      "NO_NAVSTART",
    );
    assert.match(
      await readFile(summary.collectionRetries[0].htmlPath, "utf8"),
      /trace fixture/,
    );
    assert.equal(manifest.length, 18);
    assert.equal(new Set(manifest.map((entry) => entry.jsonPath)).size, 18);
    assert.ok(manifest.every((entry) => entry.summary.performance !== null));
    assert.equal(
      JSON.parse(await readFile(join(output, "content-readiness.json"))).length,
      18,
    );
  } finally {
    if (previous === undefined) delete process.env.CI_PERF_HARNESS;
    else process.env.CI_PERF_HARNESS = previous;
    await rm(dir, { recursive: true, force: true });
  }
});

test("repeated NO_NAVSTART fails after two retries and retains every invalid report", async () => {
  const dir = await mkdtemp(join(tmpdir(), "performance-trace-exhaustion-"));
  let calls = 0;
  try {
    const result = await runPerformance(fixtureConfig(dir), {
      audit: async (url) => {
        calls++;
        const lhr = makeReport(url);
        lhr.runtimeError = { code: "NO_NAVSTART" };
        lhr.categories.performance.score = null;
        for (const audit of Object.values(lhr.audits))
          audit.numericValue = null;
        return { lhr, report: "<!doctype html><title>invalid trace</title>" };
      },
    });
    assert.equal(result.exitCode, 1);
    assert.equal(calls, 3);
    const output = join(dir, ".lighthouseci");
    const summary = JSON.parse(
      await readFile(join(output, "run-summary.json")),
    );
    const manifest = JSON.parse(await readFile(join(output, "manifest.json")));
    assert.equal(summary.collectionRetries.length, 2);
    assert.match(summary.errors[0].message, /NO_NAVSTART/);
    assert.equal(manifest.length, 1);
    assert.equal(
      JSON.parse(await readFile(manifest[0].jsonPath)).runtimeError.code,
      "NO_NAVSTART",
    );
    assert.equal(
      JSON.parse(await readFile(summary.collectionRetries[0].jsonPath))
        .runtimeError.code,
      "NO_NAVSTART",
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("a recovered trace still fails the original performance budget", async () => {
  const dir = await mkdtemp(join(tmpdir(), "performance-trace-budget-"));
  let calls = 0;
  try {
    const result = await runPerformance(fixtureConfig(dir), {
      audit: async (url) => {
        calls++;
        const lhr = makeReport(url);
        if (calls === 1) {
          lhr.runtimeError = { code: "NO_NAVSTART" };
          lhr.categories.performance.score = null;
          for (const audit of Object.values(lhr.audits))
            audit.numericValue = null;
        } else {
          lhr.categories.performance.score = 0.49;
        }
        return {
          lhr,
          report: "<!doctype html><title>budget fixture</title>",
          contentReadiness:
            calls === 1
              ? undefined
              : { passed: true, reason: "explicit_synthetic_fixture" },
        };
      },
    });
    assert.equal(result.exitCode, 1);
    assert.equal(calls, 19);
    const output = join(dir, ".lighthouseci");
    const summary = JSON.parse(
      await readFile(join(output, "run-summary.json")),
    );
    const manifest = JSON.parse(await readFile(join(output, "manifest.json")));
    const assertions = JSON.parse(
      await readFile(join(output, "assertion-results.json")),
    );
    assert.deepEqual(summary.errors, []);
    assert.equal(summary.collectionRetries.length, 1);
    assert.equal(manifest.length, 18);
    assert.equal(
      assertions.filter((assertion) => assertion.level === "error").length,
      6,
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

for (const scenario of [
  "other-runtime",
  "usable-metric",
  "incomplete-load",
  "failed-readiness",
  "wrong-url",
  "missing-html",
]) {
  test(`NO_NAVSTART retry excludes ${scenario}`, async () => {
    const dir = await mkdtemp(join(tmpdir(), "performance-no-trace-retry-"));
    let calls = 0;
    try {
      const result = await runPerformance(fixtureConfig(dir), {
        audit: async (url) => {
          calls++;
          const lhr = makeReport(url);
          lhr.runtimeError = {
            code: scenario === "other-runtime" ? "OTHER_ERROR" : "NO_NAVSTART",
          };
          lhr.categories.performance.score = null;
          if (scenario !== "usable-metric")
            for (const audit of Object.values(lhr.audits))
              audit.numericValue = null;
          if (scenario === "incomplete-load")
            lhr.runWarnings = [INCOMPLETE_LOAD_WARNING];
          if (scenario === "wrong-url")
            lhr.requestedUrl = "http://localhost:3000/other";
          return {
            lhr,
            report:
              scenario === "missing-html"
                ? undefined
                : "<!doctype html><title>invalid</title>",
            contentReadiness:
              scenario === "failed-readiness" ? { passed: false } : undefined,
          };
        },
      });
      assert.equal(result.exitCode, 1);
      assert.equal(calls, 1);
      const summary = JSON.parse(
        await readFile(join(dir, ".lighthouseci", "run-summary.json")),
      );
      assert.deepEqual(summary.collectionRetries, []);
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  });
}

test("malformed category preserves failed-run summary and partial report artifacts", async () => {
  const dir = await mkdtemp(join(tmpdir(), "performance-malformed-category-"));
  let calls = 0;
  try {
    const result = await runPerformance(fixtureConfig(dir), {
      audit: async (url) => {
        calls++;
        const lhr = makeReport(url);
        lhr.categories.performance = null;
        return {
          lhr,
          report: "<!doctype html><title>malformed fixture</title>",
        };
      },
    });
    assert.equal(result.exitCode, 1);
    assert.equal(calls, 1);
    const output = join(dir, ".lighthouseci");
    const summary = JSON.parse(
      await readFile(join(output, "run-summary.json")),
    );
    const manifest = JSON.parse(await readFile(join(output, "manifest.json")));
    assert.equal(summary.exitCode, 1);
    assert.match(summary.errors[0].message, /malformed category/);
    assert.equal(manifest.length, 1);
    assert.equal(manifest[0].isRepresentativeRun, true);
    assert.equal(manifest[0].summary.performance, null);
    assert.equal(
      JSON.parse(await readFile(manifest[0].jsonPath)).categories.performance,
      null,
    );
    assert.match(
      await readFile(manifest[0].htmlPath, "utf8"),
      /malformed fixture/,
    );
    assert.deepEqual(
      JSON.parse(await readFile(join(output, "assertion-results.json"))),
      [],
    );
    assert.deepEqual(
      JSON.parse(await readFile(join(output, "assertion-results-all.json"))),
      [],
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

const safeDefaults = ["--disable-background-networking", "--no-first-run"];
for (const ready of [true, false]) {
  test(`CI content qualification retains genuine reports: ready=${ready}`, async () => {
    const dir = await mkdtemp(join(tmpdir(), "ci-content-qualification-"));
    const previous = process.env.CI_PERF_HARNESS;
    process.env.CI_PERF_HARNESS = "1";
    let calls = 0;
    try {
      const result = await runPerformance(fixtureConfig(dir), {
        audit: async (url, _settings, _dependencies, context) => {
          calls++;
          assert.equal(context.verifyContent, true);
          return {
            lhr: makeReport(url),
            report: "<!doctype html><title>retained fixture</title>",
            contentReadiness: {
              passed: ready,
              reason: ready
                ? "exact_fixture_content_and_loaded_media"
                : "unexpected_page_or_fallback",
            },
          };
        },
      });
      assert.equal(result.exitCode, ready ? 0 : 1);
      assert.equal(calls, ready ? 18 : 1);
      const output = join(dir, ".lighthouseci");
      const readiness = JSON.parse(
        await readFile(join(output, "content-readiness.json")),
      );
      assert.equal(readiness.length, calls);
      assert.equal(readiness[0].passed, ready);
      const manifest = JSON.parse(
        await readFile(join(output, "manifest.json")),
      );
      assert.equal(manifest.length, calls);
      assert.match(
        await readFile(manifest[0].htmlPath, "utf8"),
        /retained fixture/,
      );
    } finally {
      if (previous === undefined) delete process.env.CI_PERF_HARNESS;
      else process.env.CI_PERF_HARNESS = previous;
      await rm(dir, { recursive: true, force: true });
    }
  });
}
function fakeChrome({ events, scenario, stderr = "", capture }) {
  return class {
    static defaultFlags() {
      return safeDefaults;
    }
    constructor(options) {
      capture.options = options;
      this.options = options;
      this.port = 9999;
      this.chromeProcess = {
        exitCode: scenario === "launch failure" ? 17 : null,
        signalCode: null,
      };
    }
    get flags() {
      return [...this.options.chromeFlags, "--remote-debugging-port=0"];
    }
    async launch() {
      events.push("launch");
      await writeFile(join(this.options.userDataDir, "chrome-err.log"), stderr);
      if (scenario === "launch failure")
        throw new Error("PRIVATE_ERROR_SENTINEL");
    }
    async kill() {
      events.push("kill");
      if (scenario === "cleanup failure")
        throw new Error("PRIVATE_CLEANUP_SENTINEL");
    }
  };
}

for (const failure of [false, true]) {
  test(`CI owns the supplied Lighthouse page and closes it on engine failure=${failure}`, async () => {
    const events = [],
      capture = {};
    const url = "http://localhost:3000/en/search";
    const page = {
      url: () => url,
      evaluate: async () => {
        events.push("inspect");
        return {
          url,
          unavailable: false,
          heading: "Search",
          searchReady: true,
        };
      },
      close: async () => events.push("page.close"),
    };
    const browser = {
      newPage: async () => {
        events.push("newPage");
        return page;
      },
      disconnect: async () => events.push("disconnect"),
    };
    const deps = [
      {
        default: async (requested, flags, engineConfig, suppliedPage) => {
          events.push("engine");
          assert.equal(requested, url);
          assert.equal(suppliedPage, page);
          assert.equal(engineConfig, undefined);
          assert.deepEqual(flags, {
            ...config.ci.collect.settings,
            port: 9999,
            output: "html",
            logLevel: "info",
          });
          if (failure) throw new Error("engine fixture");
          return { lhr: makeReport(url), report: "<!doctype html>" };
        },
      },
      { Launcher: fakeChrome({ events, scenario: "success", capture }) },
      {
        default: {
          executablePath: async () => "/nonexistent-fixture-browser",
          connect: async (options) => {
            assert.deepEqual(options, {
              browserURL: "http://127.0.0.1:9999",
              defaultViewport: null,
            });
            return browser;
          },
        },
      },
    ];
    if (failure)
      await assert.rejects(
        auditWithChrome(url, config.ci.collect.settings, deps, {
          verifyContent: true,
        }),
        /engine fixture/,
      );
    else
      assert.equal(
        (
          await auditWithChrome(url, config.ci.collect.settings, deps, {
            verifyContent: true,
          })
        ).contentReadiness.passed,
        true,
      );
    assert.deepEqual(events, [
      "launch",
      "newPage",
      "engine",
      ...(failure ? [] : ["inspect"]),
      "page.close",
      "disconnect",
      "kill",
    ]);
  });
}

for (const scenario of [
  "success",
  "engine failure",
  "launch failure",
  "cleanup failure",
]) {
  test(`owned Chrome lifecycle, projected diagnostics and settings: ${scenario}`, async () => {
    const dir = await mkdtemp(join(tmpdir(), "chrome-lifecycle-"));
    const events = [],
      capture = {};
    const url = "http://localhost/fixture";
    const result = {
      lhr: makeReport(url),
      report: "<!doctype html><title>fixture</title>",
      artifacts: {
        Trace: {
          traceEvents: [
            {
              name: "TracingStartedInBrowser",
              cat: "__metadata",
              ts: 100000,
              args: {
                data: {
                  frames: [
                    {
                      frame: "PRIVATE_FRAME_SENTINEL",
                      processId: 7,
                      url: "https://private.example/?token=PRIVATE_TRACE_SENTINEL",
                    },
                  ],
                },
              },
            },
            {
              name: "clock_sync",
              cat: "__metadata",
              ts: 101000,
              args: { sync_id: "PRIVATE_TRACE_SENTINEL" },
            },
          ],
        },
      },
    };
    const engineError = new Error("engine fixture");
    const diagnosticsPath = join(dir, "diagnostic.json");
    const context = {
      diagnosticsPath,
      urlIndex: 1,
      run: 1,
      source: {
        checkout_sha: "1".repeat(40),
        checkout_tree: "2".repeat(40),
        candidate_sha: "3".repeat(40),
        run_id: "123",
        run_attempt: "1",
        config_sha256: "4".repeat(64),
        Secret: "PRIVATE_IDENTITY_SENTINEL",
        env: "PRIVATE_ENV_SENTINEL",
      },
    };
    const deps = [
      {
        default: async (requestedUrl, flags) => {
          events.push("engine");
          assert.equal(requestedUrl, url);
          assert.deepEqual(flags, {
            ...config.ci.collect.settings,
            port: 9999,
            output: "html",
            logLevel: "info",
          });
          if (scenario === "engine failure") throw engineError;
          return result;
        },
      },
      {
        Launcher: fakeChrome({
          events,
          scenario,
          capture,
          stderr:
            "PRIVATE_STDERR_SENTINEL No usable sandbox! arbitrary private contents",
        }),
      },
      {
        default: {
          executablePath: async () => {
            await Promise.resolve();
            events.push("path resolved");
            return "/fixture/official-chrome";
          },
        },
      },
    ];
    try {
      if (scenario === "success")
        assert.equal(
          await auditWithChrome(url, config.ci.collect.settings, deps, context),
          result,
        );
      else
        await assert.rejects(
          auditWithChrome(url, config.ci.collect.settings, deps, context),
          scenario === "engine failure"
            ? engineError
            : /Chrome (launch|cleanup) failed/,
        );
      assert.deepEqual(
        events,
        scenario === "launch failure"
          ? ["path resolved", "launch", "kill"]
          : ["path resolved", "launch", "engine", "kill"],
      );
      assert.deepEqual(capture.options.chromeFlags, [
        ...safeDefaults,
        "--headless=new",
      ]);
      assert.equal(capture.options.ignoreDefaultFlags, true);
      await assert.rejects(stat(capture.options.userDataDir), {
        code: "ENOENT",
      });
      const bytes = await readFile(diagnosticsPath, "utf8"),
        diagnostic = JSON.parse(bytes);
      assert.ok(!bytes.includes("PRIVATE_"));
      assert.deepEqual(diagnostic.stderr_reasons, ["sandbox_unavailable"]);
      assert.equal(diagnostic.checkout_sha, context.source.checkout_sha);
      assert.equal(diagnostic.checkout_tree, context.source.checkout_tree);
      assert.equal(diagnostic.candidate_sha, context.source.candidate_sha);
      assert.equal(diagnostic.run_id, "123");
      assert.equal(diagnostic.run_attempt, "1");
      assert.equal(diagnostic.config_sha256, "4".repeat(64));
      assert.equal(
        diagnostic.exit_code,
        scenario === "launch failure" ? 17 : null,
      );
      assert.equal(diagnostic.cleanup_failed, scenario === "cleanup failure");
      assert.equal(diagnostic.collection_completed, scenario === "success");
      assert.equal(diagnostic.security_flags_rejected, false);
      assert.deepEqual(
        diagnostic.trace,
        scenario === "success" || scenario === "cleanup failure"
          ? traceDiagnostics(result.artifacts.Trace.traceEvents)
          : { status: "unavailable" },
      );
      assert.equal((await stat(diagnosticsPath)).mode & 0o777, 0o600);
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  });
}

test("both bounded NO_NAVSTART attempts retain safe trace summaries", async () => {
  const dir = await mkdtemp(join(tmpdir(), "chrome-trace-projection-"));
  const previous = process.env.CI_PERF_HARNESS;
  process.env.CI_PERF_HARNESS = "1";
  const events = [];
  const capture = {};
  const pages = [];
  let calls = 0;
  const traceEvents = [
    {
      name: "TracingStartedInBrowser",
      cat: "__metadata",
      ts: 100000,
      args: {
        data: {
          frames: [
            {
              frame: "PRIVATE_FRAME_SENTINEL",
              processId: 7,
              url: "https://private.example/?token=PRIVATE_TRACE_SENTINEL",
            },
          ],
        },
      },
    },
    {
      name: "clock_sync",
      cat: "__metadata",
      ts: 101000,
      args: { sync_id: "PRIVATE_TRACE_SENTINEL" },
    },
  ];
  const deps = [
    {
      default: async (url, _flags, _engineConfig, measuredPage) => {
        events.push("engine");
        assert.equal(measuredPage, pages.at(-1));
        calls++;
        const lhr = makeReport(url);
        lhr.runtimeError = { code: "NO_NAVSTART" };
        lhr.categories.performance.score = null;
        for (const audit of Object.values(lhr.audits))
          audit.numericValue = null;
        return {
          lhr,
          report: "<!doctype html><title>fixture</title>",
          artifacts: { Trace: { traceEvents } },
        };
      },
    },
    { Launcher: fakeChrome({ events, scenario: "success", capture }) },
    {
      default: {
        executablePath: async () => "/fixture/chrome",
        connect: async (options) => {
          events.push("connect");
          assert.deepEqual(options, {
            browserURL: "http://127.0.0.1:9999",
            defaultViewport: null,
          });
          return {
            newPage: async () => {
              events.push("newPage");
              const page = {
                evaluate: async () => {
                  throw new Error(
                    "Failed NO_NAVSTART reports must not be inspected for readiness",
                  );
                },
                close: async () => events.push("page.close"),
              };
              pages.push(page);
              return page;
            },
            disconnect: async () => events.push("disconnect"),
          };
        },
      },
    },
  ];
  try {
    const result = await runPerformance(fixtureConfig(dir), {
      audit: (url, settings, _dependencies, context) =>
        auditWithChrome(url, settings, deps, context),
    });
    assert.equal(result.exitCode, 1);
    assert.equal(calls, 3);
    assert.equal(pages.length, 3);
    assert.notEqual(pages[0], pages[1]);
    assert.notEqual(pages[1], pages[2]);
    assert.deepEqual(events, [
      "launch",
      "connect",
      "newPage",
      "engine",
      "page.close",
      "disconnect",
      "kill",
      "launch",
      "connect",
      "newPage",
      "engine",
      "page.close",
      "disconnect",
      "kill",
      "launch",
      "connect",
      "newPage",
      "engine",
      "page.close",
      "disconnect",
      "kill",
    ]);
    const output = join(dir, ".lighthouseci");
    for (const suffix of ["", "-retry", "-retry2"]) {
      const bytes = await readFile(
        join(output, `chrome-startup-1-1${suffix}.json`),
        "utf8",
      );
      const diagnostic = JSON.parse(bytes);
      assert.equal(diagnostic.trace.counts.navigation_start, 0);
      assert.equal(diagnostic.trace.counts.clock_sync, 1);
      assert.equal(diagnostic.trace.main_frame_source, "browser");
      assert.ok(!bytes.includes("PRIVATE_"));
    }
    const summary = JSON.parse(
      await readFile(join(output, "run-summary.json"), "utf8"),
    );
    assert.equal(summary.collectionRetries.length, 2);
    assert.match(summary.errors[0].message, /NO_NAVSTART/);
  } finally {
    if (previous === undefined) delete process.env.CI_PERF_HARNESS;
    else process.env.CI_PERF_HARNESS = previous;
    await rm(dir, { recursive: true, force: true });
  }
});

test("effective pinned Linux launcher flags preserve sandbox mechanisms", async () => {
  const { Launcher } = await import("chrome-launcher");
  const options = {
    chromePath: "/fixture/chrome",
    chromeFlags: [...Launcher.defaultFlags(), "--headless=new"],
    ignoreDefaultFlags: true,
    userDataDir: "/fixture/profile",
  };
  const launcher = new Launcher(options);
  launcher.port = 0; // spawnProcess sets the dynamic port immediately before spawn.
  const flags = launcher.flags;
  assert.ok(flags.includes("--headless=new"));
  assert.ok(flags.includes("--remote-debugging-port=0"));
  assert.ok(
    !flags.some((flag) =>
      /^--(?:no-sandbox|disable-(?:setuid|namespace|seccomp-filter|gpu)-sandbox|disable-web-security|ignore-certificate-errors|allow-insecure-localhost)/.test(
        flag,
      ),
    ),
  );
  assert.deepEqual(
    flags.filter(
      (flag) =>
        !flag.startsWith("--remote-debugging-port=") &&
        !flag.startsWith("--user-data-dir=") &&
        flag !== "about:blank",
    ),
    options.chromeFlags,
  );
});

for (const forbidden of [
  "--no-sandbox",
  "--disable-setuid-sandbox",
  "--disable-namespace-sandbox",
  "--disable-web-security",
  "--ignore-certificate-errors",
  "--allow-insecure-localhost",
]) {
  test(`security bypass is rejected before browser launch: ${forbidden}`, async () => {
    const events = [],
      capture = {};
    class Unsafe extends fakeChrome({ events, scenario: "success", capture }) {
      static defaultFlags() {
        return [forbidden];
      }
    }
    const deps = [
      {
        default: async () => {
          throw new Error("engine must not execute");
        },
      },
      { Launcher: Unsafe },
      { default: { executablePath: () => "/fixture/chrome" } },
    ];
    await assert.rejects(
      auditWithChrome("http://localhost/fixture", {}, deps),
      /Chrome validate_flags failed/,
    );
    assert.deepEqual(events, []);
  });
}

test("launch failure produces no LHR, no retries, safe source-bound diagnostics and exit1", async () => {
  const dir = await mkdtemp(join(tmpdir(), "chrome-no-collection-"));
  const events = [],
    capture = {};
  const deps = [
    {
      default: async () => {
        throw new Error("engine must not execute");
      },
    },
    {
      Launcher: fakeChrome({
        events,
        scenario: "launch failure",
        capture,
        stderr: "missing private data",
      }),
    },
    { default: { executablePath: () => "/fixture/chrome" } },
  ];
  try {
    const result = await runPerformance(fixtureConfig(dir), {
      audit: (url, settings, _deps, context) =>
        auditWithChrome(url, settings, deps, context),
      configSha256: "5".repeat(64),
    });
    assert.equal(result.exitCode, 1);
    assert.deepEqual(result.manifest, []);
    assert.deepEqual(result.assertions, []);
    assert.deepEqual(events, ["launch", "kill"]);
    const diagnostic = JSON.parse(
      await readFile(join(dir, ".lighthouseci", "chrome-startup-1-1.json")),
    );
    const identity = await sourceIdentity(process.cwd());
    for (const [key, value] of Object.entries(identity))
      assert.equal(diagnostic[key], value);
    assert.deepEqual(diagnostic.stderr_reasons, ["unknown"]);
    assert.equal(diagnostic.stage, "launch");
    assert.equal(diagnostic.config_sha256, "5".repeat(64));
    assert.ok(!JSON.stringify(result).includes("PRIVATE_"));
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("stderr projection emits only known categories and never raw contents", () => {
  assert.deepEqual(classifyChromeStderr("PRIVATE_SECRET unknown"), ["unknown"]);
  assert.deepEqual(
    classifyChromeStderr(
      "PRIVATE_SECRET error while loading shared libraries libprivate.so",
    ),
    ["missing_shared_library"],
  );
  assert.deepEqual(
    classifyChromeStderr("AppArmor user namespace denied PRIVATE_SECRET"),
    ["user_namespace_policy"],
  );
});

test("hosted identity projects only checkout/head/run fields and fails closed on mismatch", async () => {
  const dir = await mkdtemp(join(tmpdir(), "identity-control-"));
  const eventPath = join(dir, "event.json");
  try {
    const local = await sourceIdentity(process.cwd(), {});
    await writeFile(
      eventPath,
      JSON.stringify({
        pull_request: {
          head: { sha: "1".repeat(40) },
          body: "PRIVATE_EVENT_SENTINEL",
        },
      }),
    );
    const env = {
      GITHUB_ACTIONS: "true",
      GITHUB_EVENT_NAME: "pull_request",
      GITHUB_EVENT_PATH: eventPath,
      GITHUB_SHA: local.checkout_sha,
      GITHUB_RUN_ID: "123",
      GITHUB_RUN_ATTEMPT: "1",
      SECRET: "PRIVATE_ENV_SENTINEL",
    };
    const hosted = await sourceIdentity(process.cwd(), env);
    assert.deepEqual(hosted, {
      checkout_sha: local.checkout_sha,
      checkout_tree: local.checkout_tree,
      candidate_sha: "1".repeat(40),
      run_id: "123",
      run_attempt: "1",
    });
    await writeFile(eventPath, JSON.stringify({ after: local.checkout_sha }));
    const push = await sourceIdentity(process.cwd(), {
      ...env,
      GITHUB_EVENT_NAME: "push",
    });
    assert.equal(push.candidate_sha, local.checkout_sha);
    await assert.rejects(sourceIdentity(process.cwd(), env), /identity/);
    await writeFile(
      eventPath,
      JSON.stringify({ pull_request: { head: { sha: "private-invalid" } } }),
    );
    await assert.rejects(sourceIdentity(process.cwd(), env), /identity/);
    await writeFile(
      eventPath,
      JSON.stringify({ pull_request: { head: { sha: "1".repeat(40) } } }),
    );
    await assert.rejects(
      sourceIdentity(process.cwd(), { ...env, GITHUB_SHA: "9".repeat(40) }),
      /identity/,
    );
    await assert.rejects(
      sourceIdentity(process.cwd(), { ...env, GITHUB_RUN_ID: "private" }),
      /identity/,
    );
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("CLI invalid input exits nonzero before browser collection", () => {
  const result = spawnSync(
    process.execPath,
    [
      new URL("./lighthouse-runner.mjs", import.meta.url).pathname,
      "--unsupported",
    ],
    { encoding: "utf8" },
  );
  assert.equal(result.status, 1);
  assert.match(result.stderr, /Usage/);
});

for (const status of [200, 409]) {
  test(`checkout measurement seeds one fixture cart item first (status ${status})`, async () => {
    const calls = [];
    const page = {
      goto: async (target, options) => calls.push(["goto", target, options]),
      waitForNetworkIdle: async () => calls.push(["idle"]),
      evaluate: async (fn, listingId) => {
        calls.push(["evaluate", listingId]);
        assert.equal(typeof fn, "function");
        return { status, items: 1 };
      },
    };
    const run = seedCheckoutCart("http://localhost:3000/en/checkout", page);
    if (status === 200) await run;
    else await assert.rejects(run, /Checkout cart seed failed \(409\)/);
    assert.deepEqual(calls, [
      ["goto", "http://localhost:3000/en", { waitUntil: "domcontentloaded" }],
      ["idle"],
      ["evaluate", CHECKOUT_FIXTURE_LISTING_ID],
    ]);
  });
}

test("checkout cart seed is re-read and re-seeded until the cart is readable", async () => {
  let evaluations = 0;
  const page = {
    goto: async () => undefined,
    waitForNetworkIdle: async () => {
      throw new Error("home page never went idle");
    },
    evaluate: async () => ({ status: 200, items: ++evaluations < 2 ? 0 : 1 }),
  };
  await seedCheckoutCart("http://localhost:3000/en/checkout", page);
  assert.equal(evaluations, 2);
});

test("checkout cart seed fails when the cart never becomes readable", async () => {
  let evaluations = 0;
  const page = {
    goto: async () => undefined,
    evaluate: async () => {
      evaluations++;
      return { status: 200, items: 0 };
    },
  };
  await assert.rejects(
    seedCheckoutCart("http://localhost:3000/en/checkout", page),
    /not readable after 3 attempts/,
  );
  assert.equal(evaluations, 3);
});
