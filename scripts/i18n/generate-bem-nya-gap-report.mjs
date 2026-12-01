#!/usr/bin/env node
/**
 * Regenerates docs/i18n/bem-nya-gap-report.md and bem-nya-gap-report.csv.
 * Lists bem/nya keys that are missing or byte-identical to English (all apps).
 * Does not modify message JSON files.
 */
import { createHash } from "node:crypto";
import { mkdir, readdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import process from "node:process";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const MSG = join(ROOT, "packages/i18n/messages");
const OUT_DIR = join(ROOT, "docs/i18n");
const MD_PATH = join(OUT_DIR, "bem-nya-gap-report.md");
const CSV_PATH = join(OUT_DIR, "bem-nya-gap-report.csv");

const TARGET_LOCALES = ["bem", "nya"];
const EN_LOCALE = "en";

/** Namespaces present under packages/i18n/messages/en */
const ALL_NAMESPACES = (await readdir(join(MSG, EN_LOCALE)))
  .filter((f) => f.endsWith(".json"))
  .map((f) => f.replace(/\.json$/, ""));

/** Which consumer app "owns" a namespace for reviewer routing. */
const NAMESPACE_APP = {
  admin: "admin",
  vendor: "vendor",
  ai: "admin",
  legal: "admin",
  customer: "customer",
  account: "customer",
  orders: "customer",
  checkout: "customer",
  catalog: "customer",
  search: "customer",
  auth: "customer",
  common: "customer",
  marketing: "customer",
  directory: "customer",
  events: "customer",
  services: "customer",
  notifications: "customer",
  clips: "customer",
  nav: "customer",
  social: "customer",
};

const PRIORITY_ORDER = {
  P1: 1, // customer checkout / orders / help-adjacent
  P2: 2, // other customer
  P3: 3, // vendor
  P4: 4, // admin (+ ai/legal)
};

function priorityFor(namespace, key) {
  const app = NAMESPACE_APP[namespace] ?? "customer";
  const full = `${namespace}.${key}`;
  if (app === "customer") {
    if (
      namespace === "checkout" ||
      namespace === "orders" ||
      full.includes("help") ||
      namespace === "customer"
    ) {
      return "P1";
    }
    return "P2";
  }
  if (app === "vendor") return "P3";
  return "P4";
}

function flattenLeaves(obj, prefix = "") {
  const out = new Map();
  for (const [key, value] of Object.entries(obj)) {
    const path = prefix ? `${prefix}${key}` : key;
    if (value !== null && typeof value === "object" && !Array.isArray(value)) {
      for (const [k, v] of flattenLeaves(value, `${path}.`).entries()) {
        out.set(k, v);
      }
    } else if (typeof value === "string") {
      out.set(path, value);
    }
  }
  return out;
}

async function loadNamespace(locale, namespace) {
  const path = join(MSG, locale, `${namespace}.json`);
  try {
    const raw = await readFile(path, "utf8");
    return flattenLeaves(JSON.parse(raw));
  } catch (err) {
    if (
      err &&
      typeof err === "object" &&
      "code" in err &&
      err.code === "ENOENT"
    ) {
      return null;
    }
    throw err;
  }
}

function csvEscape(value) {
  const s = String(value ?? "");
  if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

async function main() {
  const rows = [];
  let headSha = "unknown";
  try {
    const { execFile } = await import("node:child_process");
    const { promisify } = await import("node:util");
    const exec = promisify(execFile);
    const { stdout } = await exec("git", ["rev-parse", "HEAD"], { cwd: ROOT });
    headSha = stdout.trim();
  } catch {
    // outside git
  }

  for (const namespace of ALL_NAMESPACES.sort()) {
    const enLeaves = await loadNamespace(EN_LOCALE, namespace);
    if (!enLeaves) continue;

    const bemMap = await loadNamespace("bem", namespace);
    const nyaMap = await loadNamespace("nya", namespace);

    for (const [key, enText] of enLeaves) {
      const bemStatus =
        bemMap === null || !bemMap.has(key)
          ? "missing"
          : bemMap.get(key) === enText
            ? "same-as-en"
            : "ok";
      const nyaStatus =
        nyaMap === null || !nyaMap.has(key)
          ? "missing"
          : nyaMap.get(key) === enText
            ? "same-as-en"
            : "ok";

      if (bemStatus === "ok" && nyaStatus === "ok") continue;

      const app = NAMESPACE_APP[namespace] ?? "customer";
      const priority = priorityFor(namespace, key);
      const fullKey = `${namespace}.${key}`;

      rows.push({
        key: fullKey,
        app,
        enText,
        bemStatus,
        nyaStatus,
        priority,
        namespace,
      });
    }
  }

  rows.sort((a, b) => {
    const pd = PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority];
    if (pd !== 0) return pd;
    const ad = a.app.localeCompare(b.app);
    if (ad !== 0) return ad;
    return a.key.localeCompare(b.key);
  });

  const bemGaps = rows.filter((r) => r.bemStatus !== "ok").length;
  const nyaGaps = rows.filter((r) => r.nyaStatus !== "ok").length;
  const byPriority = {};
  for (const p of ["P1", "P2", "P3", "P4"]) {
    const slice = rows.filter((r) => r.priority === p);
    byPriority[p] = {
      total: slice.length,
      bem: slice.filter((r) => r.bemStatus !== "ok").length,
      nya: slice.filter((r) => r.nyaStatus !== "ok").length,
    };
  }

  const generatedAt = new Date().toISOString();
  const md = [
    "# Bemba / Nyanja translation gap report",
    "",
    `**Generated:** ${generatedAt} · **Git:** \`${headSha}\` · **Command:** \`node scripts/i18n/generate-bem-nya-gap-report.mjs\``,
    "",
    "Rows list every leaf key where **bem** or **nya** is **missing** (no locale file or no key) or **same-as-en** (value byte-identical to English). Keys that match English in both locales are omitted.",
    "",
    "Companion CSV for native reviewers: [`bem-nya-gap-report.csv`](./bem-nya-gap-report.csv).",
    "",
    "## Summary",
    "",
    "| Metric | Count |",
    "| ------ | ----- |",
    `| Rows (any bem/nya gap) | ${rows.length} |`,
    `| bem gaps | ${bemGaps} |`,
    `| nya gaps | ${nyaGaps} |`,
    "",
    "## Priority buckets (review order)",
    "",
    "| Priority | Scope | Rows | bem gaps | nya gaps |",
    "| -------- | ----- | ---- | -------- | -------- |",
    `| P1 | Customer checkout, orders, help | ${byPriority.P1.total} | ${byPriority.P1.bem} | ${byPriority.P1.nya} |`,
    `| P2 | Other customer namespaces | ${byPriority.P2.total} | ${byPriority.P2.bem} | ${byPriority.P2.nya} |`,
    `| P3 | Vendor app | ${byPriority.P3.total} | ${byPriority.P3.bem} | ${byPriority.P3.nya} |`,
    `| P4 | Admin app (+ ai, legal) | ${byPriority.P4.total} | ${byPriority.P4.bem} | ${byPriority.P4.nya} |`,
    "",
    "## App totals",
    "",
    "| App | Rows |",
    "| --- | ---- |",
    ...["customer", "vendor", "admin"].map((app) => {
      const n = rows.filter((r) => r.app === app).length;
      return `| ${app} | ${n} |`;
    }),
    "",
    "## How to regenerate",
    "",
    "```bash",
    "node scripts/i18n/generate-bem-nya-gap-report.mjs",
    "```",
    "",
    "Do not hand-edit the CSV; regenerate after message file changes.",
    "",
  ].join("\n");

  const csvLines = [
    "key,app,en text,bem status,nya status,priority",
    ...rows.map((r) =>
      [
        csvEscape(r.key),
        csvEscape(r.app),
        csvEscape(r.enText),
        csvEscape(r.bemStatus),
        csvEscape(r.nyaStatus),
        csvEscape(r.priority),
      ].join(","),
    ),
  ];

  await mkdir(OUT_DIR, { recursive: true });
  await writeFile(MD_PATH, md, "utf8");
  await writeFile(CSV_PATH, `${csvLines.join("\n")}\n`, "utf8");

  const digest = createHash("sha256")
    .update(csvLines.join("\n"))
    .digest("hex")
    .slice(0, 12);
  console.log(`Wrote ${MD_PATH}`);
  console.log(`Wrote ${CSV_PATH} (${rows.length} rows, csv sha256:${digest})`);
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
