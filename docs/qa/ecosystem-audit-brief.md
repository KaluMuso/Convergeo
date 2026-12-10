# Ecosystem QA & integration audit — brief

Source: King's message of 10 Dec 2026 (the longer attached brief did not reach the thread; this file holds what was sent in the message. Replace it if the full brief is supplied).

## Rules
- No real money, no prod data changes, no security loosening.
- Transactional tests run on STAGING only. Prod is browse/read-only.
- One owner per file/module.
- Findings become GitHub issues (deduped), labelled Critical/High/Medium/Low/Improvement plus an area label. Each has steps, expected vs actual, evidence and verification criteria.
- Close nothing without evidence.

## Phase 1 (10 Dec, before go/no-go; pilot-critical only)
a) Fix first: #1319 (WhatsApp opt-in, pilot blocker) and #1318 CI failures. RELCTRL-01 is not required, so #1339/#1340/#1341 count as green.
b) Cursor agents, one area each: Backend APIs; Database; Auth/RBAC code; Tests (full suites, failures and flaky tests).
c) Sonnet browser subagents on STAGING: customer journey (register, search, cart, Mobile Money checkout, order status, receipt); vendor journey (sign-up, KYC, listing with photos, accept order, pickup PIN, payout view); admin journey (approve vendor/product, view order, role blocks, audit log entry); 360px / tablet / desktop pass with console errors and failed requests.
d) Haiku: triage all open issues (status, owner, linked PR, tests, verified yes/no).
e) Sonnet: n8n inventory (trigger, endpoint, credentials, expected payload; all stay inactive).
Phase 1 report by 16:00 Lusaka: go/no-go blockers first, then High, then the rest.

## Phase 2 (after go/no-go, continuous)
Every page, button and endpoint; full end-to-end chains including n8n. Fix, independently verify, regression, close with evidence. Board: GitHub Project "QA Audit" plus a daily summary in #convergeo-dev.

Report times: 10:00 / 13:00 / 16:00 / 19:00 Lusaka, each with a line on Cursor % used.
