#!/usr/bin/env bash
#
# prod_smoke_pilot.sh — post-deploy PRODUCTION smoke for the pilot.
#
# Read-only: GET/HEAD requests only. Never signs in, never adds to cart, never
# starts checkout or a payment, never sends an OTP. Safe to run right after
# every prod deploy. Prints PASS/FAIL per check; exit 1 if any FAIL.
#
# Usage:
#   bash scripts/ops/prod_smoke_pilot.sh
#   bash scripts/ops/prod_smoke_pilot.sh --dry-run     # print the plan only
#   bash scripts/ops/prod_smoke_pilot.sh --include-admin-api  # also prove /admin/vendors refuses anonymous calls
#
# Environment (all optional):
#   API_BASE_URL    default https://api.vergeo5.com
#   CUSTOMER_URL    default https://www.vergeo5.com
#   VENDOR_URL      default https://vendor.vergeo5.com
#   ADMIN_URL       default https://admin.vergeo5.com  (behind Cloudflare Access)
#   EXPECTED_SHA    optional git sha prefix the API /health must report
#   SMOKE_SEARCH_Q  default phone
#   HTTP_TIMEOUT    seconds per request, default 20
#
# For deeper checks run scripts/ops/verify_live.sh (deploy gates) as well.
set -uo pipefail

API="${API_BASE_URL:-https://api.vergeo5.com}"; API="${API%/}"
CUSTOMER="${CUSTOMER_URL:-https://www.vergeo5.com}"; CUSTOMER="${CUSTOMER%/}"
VENDOR="${VENDOR_URL:-https://vendor.vergeo5.com}"; VENDOR="${VENDOR%/}"
ADMIN="${ADMIN_URL:-https://admin.vergeo5.com}"; ADMIN="${ADMIN%/}"
Q="${SMOKE_SEARCH_Q:-phone}"
TIMEOUT="${HTTP_TIMEOUT:-20}"
DRY=0; INCLUDE_ADMIN_API=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    --include-admin-api) INCLUDE_ADMIN_API=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

FAILS=0
BODY="$(mktemp)"
trap 'rm -f "$BODY"' EXIT
UA="Convergeo-ProdSmoke/1.0"

# check NAME URL "ALLOWED_CODES (space separated)" [BODY_MUST_CONTAIN]
check() {
  local name="$1" url="$2" allowed="$3" needle="${4:-}"
  if [ "$DRY" = 1 ]; then printf 'PLAN  %-34s GET %s (ok: %s)\n' "$name" "$url" "$allowed"; return; fi
  local code
  code="$(curl -sS -m "$TIMEOUT" -A "$UA" -o "$BODY" -w '%{http_code}' "$url" 2>/dev/null || true)"
  code="${code:-000}"
  local ok=0 c
  for c in $allowed; do [ "$code" = "$c" ] && ok=1; done
  if [ "$ok" = 1 ] && [ -n "$needle" ] && ! grep -qiF -- "$needle" "$BODY"; then ok=0; code="$code (missing '$needle')"; fi
  if [ "$ok" = 1 ]; then printf 'PASS  %-34s %s\n' "$name" "$code"
  else printf 'FAIL  %-34s %s  %s\n' "$name" "$code" "$url"; FAILS=$((FAILS+1)); fi
}

echo "== Convergeo prod smoke (read-only, no purchase) =="
# API
check "api /healthz"            "$API/healthz"  "200"
check "api /health"             "$API/health"   "200" "ok"
check "api /readyz"             "$API/readyz"   "200"
if [ -n "${EXPECTED_SHA:-}" ] && [ "$DRY" = 0 ]; then
  if curl -sS -m "$TIMEOUT" -A "$UA" "$API/health" | grep -qiF -- "${EXPECTED_SHA}"; then
    printf 'PASS  %-34s %s\n' "api reports expected sha" "$EXPECTED_SHA"
  else printf 'WARN  %-34s %s not in /health body (may not expose sha)\n' "api expected sha" "$EXPECTED_SHA"; fi
fi
check "api categories"          "$API/categories"            "200"
check "api search"              "$API/search?q=$Q"           "200"
# Customer pages (follow no redirects; locale root may 307 to /en)
check "customer home"           "$CUSTOMER/en"               "200" "convergeo"
check "customer categories"     "$CUSTOMER/en/categories"    "200"
check "customer search"         "$CUSTOMER/en/search?q=$Q"   "200"
check "customer vendors"        "$CUSTOMER/en/vendors"       "200"
check "customer cart (empty)"   "$CUSTOMER/en/cart"          "200"
check "customer login page"     "$CUSTOMER/en/login"       "200 307 308"
check "customer robots"         "$CUSTOMER/robots.txt"       "200"
check "customer sitemap"        "$CUSTOMER/sitemap.xml"      "200"
check "customer offline page"   "$CUSTOMER/en/offline"       "200"
# Vendor + admin: reachable and not erroring. Admin sits behind Cloudflare Access, so
# 200/302/401/403 all mean "the gate is up"; only 5xx or no answer is a failure.
check "vendor app"              "$VENDOR/"                   "200 301 302 307 308"
check "admin app reachable"     "$ADMIN/"                    "200 301 302 307 308 401 403"
check "admin login page"        "$ADMIN/en"                  "200 301 302 307 308 401 403"
# Opt-in: an anonymous call to an admin API route must be refused (proves the guard is on).
if [ "$INCLUDE_ADMIN_API" = 1 ]; then
  check "admin API needs auth"  "$API/admin/vendors"         "401 403"
fi

echo
if [ "$DRY" = 1 ]; then echo "Dry run only."; exit 0; fi
if [ "$FAILS" -eq 0 ]; then echo "RESULT: all checks passed"; exit 0; fi
echo "RESULT: $FAILS check(s) FAILED"; exit 1
