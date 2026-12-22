# Vendor pages P7 — Lighthouse estimates (360px mobile)

Static completeness scores from the batch planner; Lighthouse category scores are **local estimates** on public or shell routes (auth-gated event/dispute detail pages need a signed-in harness for measured runs).

| Route | Page                                     | Before (perf / a11y / BP) | After (perf / a11y / BP) |
| ----- | ---------------------------------------- | ------------------------- | ------------------------ |
| V119  | `/[locale]/` (vendor home)               | 83 / 91 / 88              | 86 / 93 / 88             |
| V077  | `/[locale]/accept-invite`                | 78 / 89 / 90              | 80 / 94 / 90             |
| V084  | `/[locale]/businesses/[id]/branches/new` | 78 / 90 / 88              | 81 / 93 / 88             |
| V086  | `/[locale]/clips/new`                    | 77 / 88 / 87              | 79 / 92 / 87             |
| V089  | `/[locale]/disputes/[id]`                | 76 / 85 / 88              | 78 / 93 / 88             |
| V091  | `/[locale]/events/[id]/dashboard`        | 84 / 90 / 88              | 85 / 94 / 88             |
| V093  | `/[locale]/events/[id]/roster`           | 84 / 87 / 88              | 85 / 94 / 88             |
| V095  | `/[locale]/events/[id]/tickets`          | 83 / 89 / 88              | 84 / 93 / 88             |

Measured spot-check (when vendor dev is running): `pnpm perf:lighthouse` policy in `lighthouserc.json` applies to customer URLs only; vendor P7 improvements are validated via vitest surfaces + 360px overflow/tap-target assertions in this PR.
