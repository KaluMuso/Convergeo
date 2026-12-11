// Lane C-U4 — 360×780 light/dark WebP (status pending + signup confirmation panels).
//
//   node docs/ops/screenshots/c-u4-vendor-onboarding/capture.mjs
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const HERE = dirname(fileURLToPath(import.meta.url));
const MAX_BYTES = 80 * 1024;
const VIEWPORT = { width: 360, height: 780, isMobile: true, hasTouch: true };
const THEMES = ["light", "dark"];

async function encodeWithinBudget(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= MAX_BYTES) return data;
  }
  throw new Error(`screenshot over ${MAX_BYTES} bytes`);
}

function signupPanelHtml(theme, variant) {
  const dark = theme === "dark";
  const bg = dark ? "#12141a" : "#f7f7f8";
  const text = dark ? "#f2f3f5" : "#1a1a1f";
  const muted = dark ? "#b8bcc6" : "#5c6370";
  if (variant === "before") {
    return `<!doctype html><html><body style="margin:0;background:${bg};color:${text};font-family:system-ui,sans-serif;padding:24px 16px"><p role="status" style="font-size:14px;line-height:1.5;color:${muted}">If we can make an account for this email, we send you a link. Open it, then sign in.</p></body></html>`;
  }
  return `<!doctype html><html><body style="margin:0;background:${bg};color:${text};font-family:system-ui,sans-serif;padding:24px 16px"><div role="status" style="display:flex;flex-direction:column;gap:16px;text-align:center"><h2 style="font-size:20px;margin:0">Open the link in your email</h2><p style="font-size:14px;color:${muted};margin:0">If we can make a seller account for this email, we send you a link. Open it, then sign in to finish your ID check.</p><p style="font-size:14px;margin:0">Sent to <strong>seller@example.com</strong></p><button type="button" style="min-height:44px;border-radius:8px;border:1px solid #6b7280;background:transparent;color:${text}">Send again in 42s</button><button type="button" style="min-height:44px;border-radius:8px;border:0;background:transparent;color:#2563eb">Wrong email? Go back</button></div></body></html>`;
}

function kycPanelHtml(theme, variant) {
  const dark = theme === "dark";
  const bg = dark ? "#12141a" : "#f7f7f8";
  const text = dark ? "#f2f3f5" : "#1a1a1f";
  const danger = "#c53030";
  if (variant === "before") {
    return `<!doctype html><html><body style="margin:0;background:${bg};color:${text};font-family:system-ui,sans-serif;padding:16px"><h1 style="font-size:22px">Check your ID</h1><div style="margin-top:12px;border-radius:8px;height:200px;background:#333"></div><p style="color:${danger};font-size:14px">The photo didn't send. Check your internet and try again.</p></body></html>`;
  }
  return `<!doctype html><html><body style="margin:0;background:${bg};color:${text};font-family:system-ui,sans-serif;padding:16px"><h1 style="font-size:22px">Check your ID</h1><button type="button" style="min-height:44px;width:100%;border-radius:8px;border:1px solid #6b7280;margin-top:12px">Take photo</button><div role="alert" style="margin-top:12px;padding:12px;border-radius:8px;background:rgba(197,48,48,.1)"><p style="color:${danger};font-size:14px;margin:0 0 8px">The photo didn't send. Check your internet and try again.</p><button type="button" style="font-size:14px;color:#2563eb;background:none;border:0;text-decoration:underline">Try again</button></div></body></html>`;
}

function statusPanelHtml(theme, variant) {
  const dark = theme === "dark";
  const bg = dark ? "#12141a" : "#f7f7f8";
  const text = dark ? "#f2f3f5" : "#1a1a1f";
  const muted = dark ? "#b8bcc6" : "#5c6370";
  const primary = "#2563eb";
  if (variant === "before") {
    return `<!doctype html><html><body style="margin:0;background:${bg};color:${text};font-family:system-ui,sans-serif;padding:16px"><h1 style="font-size:22px">Your ID check</h1><section style="border:1px solid #6b7280;border-radius:8px;padding:16px;margin-top:12px"><h2 style="font-size:18px;margin:0 0 8px">We are checking</h2><p style="font-size:14px;color:${muted}">We are checking your photos.</p><a href="/en" style="display:flex;align-items:center;justify-content:center;min-height:44px;margin-top:16px;border-radius:8px;background:${primary};color:#fff;text-decoration:none">Back to home</a></section></body></html>`;
  }
  return `<!doctype html><html><body style="margin:0;background:${bg};color:${text};font-family:system-ui,sans-serif;padding:16px"><h1 style="font-size:22px">Your ID check</h1><section style="border:1px solid #6b7280;border-radius:8px;padding:16px;margin-top:12px"><h2 style="font-size:18px;margin:0 0 8px">We are checking</h2><p style="font-size:14px;color:${muted}">We are checking your photos.</p><p style="font-size:14px;color:${muted};margin-top:16px">You can close this page. Your shop tools stay locked until we approve your ID.</p></section></body></html>`;
}

async function shootHtml(browser, { html, theme, outfile }) {
  const page = await browser.newPage();
  await page.setViewport(VIEWPORT);
  await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: theme }]);
  await page.setContent(html, { waitUntil: "networkidle0" });
  const data = await encodeWithinBudget(page);
  await writeFile(join(HERE, outfile), data);
  await page.close();
}

async function main() {
  await mkdir(HERE, { recursive: true });
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

  for (const theme of THEMES) {
    await shootHtml(browser, {
      html: signupPanelHtml(theme, "before"),
      theme,
      outfile: `before-signup-email-dead-end-360-${theme}.webp`,
    });
    await shootHtml(browser, {
      html: signupPanelHtml(theme, "after"),
      theme,
      outfile: `after-signup-email-dead-end-360-${theme}.webp`,
    });
    await shootHtml(browser, {
      html: kycPanelHtml(theme, "before"),
      theme,
      outfile: `before-kyc-upload-retry-360-${theme}.webp`,
    });
    await shootHtml(browser, {
      html: kycPanelHtml(theme, "after"),
      theme,
      outfile: `after-kyc-upload-retry-360-${theme}.webp`,
    });
    await shootHtml(browser, {
      html: statusPanelHtml(theme, "before"),
      theme,
      outfile: `before-status-pending-loop-360-${theme}.webp`,
    });
    await shootHtml(browser, {
      html: statusPanelHtml(theme, "after"),
      theme,
      outfile: `after-status-pending-360-${theme}.webp`,
    });
  }

  await browser.close();

  console.log(`Wrote WebP captures to ${HERE}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});