#!/usr/bin/env node
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");

// Execute the TypeScript audit collector (Node imports the transpiled test output is awkward;
// shell out to a tiny inline vitest helper instead).
import { spawnSync } from "node:child_process";

function loadJson(path) {
  return JSON.parse(readFileSync(path, "utf8"));
}

function getNode(tree, path) {
  let node = tree;
  for (const part of path.split(".")) {
    if (!part) continue;
    if (!node || typeof node !== "object" || !Object.hasOwn(node, part)) return undefined;
    node = node[part];
  }
  return node;
}

function setLeaf(tree, path, value) {
  const parts = path.split(".");
  let node = tree;
  for (let i = 0; i < parts.length - 1; i += 1) {
    const part = parts[i];
    if (!Object.hasOwn(node, part) || typeof node[part] !== "object") node[part] = {};
    node = node[part];
  }
  const leaf = parts.at(-1);
  node[leaf] = value;
}

const auditJs = `
import { auditAdminI18n, loadCatalog } from './apps/admin/lib/admin-i18n-key-audit.ts';
const root = '${join(ROOT, "packages/i18n/messages")}';
const result = auditAdminI18n(root);
console.log(JSON.stringify({
  used: [...result.used].filter((r) => r.catalog === 'admin'),
  missingFr: result.missingFr,
  missingZh: result.missingZh,
}));
`;

const run = spawnSync("node", ["--experimental-strip-types", "--input-type=module", "-e", auditJs], {
  cwd: ROOT,
  encoding: "utf8",
});
if (run.status !== 0) {
  console.error(run.stderr);
  process.exit(1);
}
const { used, missingFr, missingZh } = JSON.parse(run.stdout.trim());

const messagesDir = join(ROOT, "packages/i18n/messages");
const en = loadJson(join(messagesDir, "en/admin.json"));

for (const locale of ["fr", "zh"]) {
  const path = join(messagesDir, `${locale}/admin.json`);
  const tree = loadJson(path);
  const missing = locale === "fr" ? missingFr : missingZh;
  let added = 0;
  for (const line of missing) {
    const adminPath = line.replace(/^[^:]+: admin\./, "");
    const enValue = getNode(en, adminPath);
    if (typeof enValue !== "string") continue;
    setLeaf(tree, adminPath, enValue);
    added += 1;
  }
  writeFileSync(path, `${JSON.stringify(tree, null, 2)}\n`);
  console.log(`✔ ${locale}/admin.json backfilled ${added} used keys from EN`);
}