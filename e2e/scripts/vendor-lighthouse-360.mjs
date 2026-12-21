// Lighthouse 360×740 sample for vendor shell routes (local dev + harness mock).
import { spawn } from "node:child_process";
import { mkdir, readdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { startMockBackend } from "../../docs/ops/screenshots/harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const VENDOR = process.env.E2E_VENDOR_BASE_URL ?? "http://127.0.0.1:3001";
const MOCK_PORT = Number(process.env.VENDOR_LAYOUT_MOCK_PORT ?? "54332");
const OUT = process.env.LHCI_OUT_DIR ?? join(HERE, "../../docs/ops/lighthouse-vendor-layout-360");

const ROUTES = ["/en", "/en/orders", "/en/listings", "/en/events/new", "/en/jobs"];

async function runLhci(urls, label, cookie) {
  const config = {
    ci: {
      collect: {
        numberOfRuns: 1,
        url: urls,
        settings: {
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
            cpuSlowdownMultiplier: 4,
          },
          onlyCategories: ["performance", "accessibility", "best-practices"],
          // Signed-in fixture session: without it the vendor middleware redirects every route to /login.
          extraHeaders: { Cookie: `${cookie.name}=${cookie.value}` },
        },
      },
      upload: { target: "filesystem", outputDir: join(OUT, label) },
    },
  };
  const configPath = join(OUT, `${label}-config.json`);
  await writeFile(configPath, JSON.stringify(config, null, 2));
  return new Promise((resolve, reject) => {
    const child = spawn("pnpm", ["exec", "lhci", "autorun", `--config=${configPath}`], {
      stdio: "inherit",
      shell: false,
    });
    child.on("exit", (code) => (code === 0 ? resolve(undefined) : reject(new Error(`lhci ${label} exit ${code}`))));
  });
}

/** Fail loudly if any audited page landed somewhere other than the requested route (e.g. /login). */
async function assertStayedOnRoutes(urls, label) {
  const dir = join(OUT, label);
  const files = (await readdir(dir)).filter((f) => /^lhr-.*\.json$/.test(f));
  if (files.length === 0) {
    throw new Error(`no Lighthouse reports found in ${dir}`);
  }
  for (const file of files) {
    const lhr = JSON.parse(await readFile(join(dir, file), "utf8"));
    const requested = new URL(lhr.requestedUrl ?? lhr.finalUrl).pathname;
    const final = new URL(lhr.finalUrl).pathname;
    if (!urls.some((u) => new URL(u).pathname === requested) || final !== requested) {
      throw new Error(`audit of ${requested} ended on ${final}; the fixture session was not accepted`);
    }
  }
}

async function main() {
  await mkdir(OUT, { recursive: true });
  const mock = await startMockBackend({ port: MOCK_PORT });
  mock.setRoles(["vendor"]);
  const cookie = mock.sessionCookie();
  const urls = ROUTES.map((path) => `${VENDOR}${path}`);
  console.log("Run vendor dev on :3001 with harness env (mock port %s). Cookie: %s", MOCK_PORT, cookie.name);
  console.log("Auditing:", urls.join(", "));
  const phase = process.argv[2] === "after" ? "after" : "before";
  try {
    await runLhci(urls, phase, cookie);
    await assertStayedOnRoutes(urls, phase);
  } finally {
    await mock.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});