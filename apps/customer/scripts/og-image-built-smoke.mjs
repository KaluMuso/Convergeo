#!/usr/bin/env node
/**
 * Smoke-test the OG route on a production `next start` server.
 * Usage: BASE_URL=http://127.0.0.1:3000 node scripts/og-image-built-smoke.mjs
 */
import { createHash } from "node:crypto";

const base = (process.env.BASE_URL ?? "http://127.0.0.1:3000").replace(/\/$/, "");
const locale = "en";
const productSlug = process.env.OG_TEST_PRODUCT_SLUG ?? "itel-a70";
const expectedCacheControl = "public, max-age=300, s-maxage=300";

async function fetchPng(path) {
  const url = `${base}${path}`;
  const response = await fetch(url);
  const body = Buffer.from(await response.arrayBuffer());
  return {
    url,
    status: response.status,
    contentType: response.headers.get("content-type") ?? "",
    cacheControl: response.headers.get("cache-control") ?? "",
    sha256: createHash("sha256").update(body).digest("hex"),
    bytes: body.length,
  };
}

function assert(condition, message) {
  if (!condition) {
    console.error("FAIL:", message);
    process.exitCode = 1;
  } else {
    console.log("OK:", message);
  }
}

const paths = {
  home: `/${locale}/opengraph-image?type=home`,
  product: `/${locale}/opengraph-image?type=product&slug=${encodeURIComponent(productSlug)}`,
  productForged: `/${locale}/opengraph-image?type=product&slug=${encodeURIComponent(productSlug)}&name=Forged&price=K999`,
  unknown: `/${locale}/opengraph-image?type=product&slug=${encodeURIComponent("no-such-product-og-smoke")}`,
};

const results = {};
for (const [key, path] of Object.entries(paths)) {
  results[key] = await fetchPng(path);
  assert(results[key].status === 200, `${key} status 200`);
  assert(results[key].contentType.includes("image/png"), `${key} is image/png`);
  assert(results[key].bytes > 100, `${key} has PNG bytes`);
}

assert(
  results.product.cacheControl === expectedCacheControl,
  `product Cache-Control is ${expectedCacheControl}`,
);
assert(
  results.home.cacheControl === expectedCacheControl,
  `plain home card Cache-Control is ${expectedCacheControl}`,
);

assert(
  results.product.sha256 !== results.home.sha256,
  "known product slug renders a distinct card from the plain home card",
);
assert(
  results.productForged.sha256 === results.product.sha256,
  "forged query params do not change the product card",
);
assert(
  results.unknown.sha256 === results.home.sha256,
  "unknown product slug renders the plain home card",
);

console.log(JSON.stringify(results, null, 2));
process.exit(process.exitCode ?? 0);