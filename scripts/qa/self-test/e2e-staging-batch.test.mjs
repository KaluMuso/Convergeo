import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { SPEC_CLASSIFICATION } from "../../../e2e/fixtures/spec-classification.ts";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");

{
  const files = SPEC_CLASSIFICATION.map((e) => e.file);
  assert.equal(files.includes("staging-batch-q6.spec.ts"), false);

  const defaultConfig = readFileSync(path.join(REPO_ROOT, "e2e/playwright.config.ts"), "utf8");
  assert.match(defaultConfig, /grepInvert:\s*\/@staging\//);

  const stagingConfig = readFileSync(path.join(REPO_ROOT, "e2e/playwright.staging.config.ts"), "utf8");
  assert.match(stagingConfig, /grep:\s*\/@staging\//);
  assert.match(stagingConfig, /staging-batch-q6\.spec\.ts/);
}