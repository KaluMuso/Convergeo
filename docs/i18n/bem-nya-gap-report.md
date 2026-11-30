# Bemba / Nyanja translation gap report

**Generated:** 2026-11-30T05:41:51.862Z · **Git:** `a666af9199e77479fda643282a1aa5170254d180` · **Command:** `node scripts/i18n/generate-bem-nya-gap-report.mjs`

Rows list every leaf key where **bem** or **nya** is **missing** (no locale file or no key) or **same-as-en** (value byte-identical to English). Keys that match English in both locales are omitted.

Companion CSV for native reviewers: [`bem-nya-gap-report.csv`](./bem-nya-gap-report.csv).

## Summary

| Metric                 | Count |
| ---------------------- | ----- |
| Rows (any bem/nya gap) | 5938  |
| bem gaps               | 5937  |
| nya gaps               | 5930  |

## Priority buckets (review order)

| Priority | Scope                           | Rows | bem gaps | nya gaps |
| -------- | ------------------------------- | ---- | -------- | -------- |
| P1       | Customer checkout, orders, help | 216  | 216      | 216      |
| P2       | Other customer namespaces       | 1191 | 1190     | 1184     |
| P3       | Vendor app                      | 1680 | 1680     | 1679     |
| P4       | Admin app (+ ai, legal)         | 2851 | 2851     | 2851     |

## App totals

| App      | Rows |
| -------- | ---- |
| customer | 1407 |
| vendor   | 1680 |
| admin    | 2851 |

## How to regenerate

```bash
node scripts/i18n/generate-bem-nya-gap-report.mjs
```

Do not hand-edit the CSV; regenerate after message file changes.
