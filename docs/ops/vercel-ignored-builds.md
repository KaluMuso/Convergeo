# Vercel ignored builds (build-minute budget)

Each of `convergeo-customer`, `convergeo-vendor` and `convergeo-admin` sets
`"ignoreCommand": "npx -y turbo-ignore@2.11.11"` in its own `apps/<app>/vercel.json`.
`vercel.json` takes precedence over the project's dashboard "Ignored Build Step", so the
behaviour is reviewable in git.

`turbo-ignore` runs in the app's root directory and asks Turborepo whether that app **or any
workspace package it depends on** (`packages/ui`, `types`, `config`, `i18n`, ...) changed
since the last deployed commit on that branch (`VERCEL_GIT_PREVIOUS_SHA`; falls back to
`HEAD^` for a brand-new branch). Not affected means the build is skipped and shows as
"Ignored" on the PR. If it cannot decide (shallow clone, error), it builds.

Verified locally (turbo 2.11.11, change on top of master):

| Change in the last commit | customer | vendor | admin |
| ------------------------- | -------- | ------ | ----- |
| `apps/vendor/**` only     | skip     | build  | skip  |
| `packages/ui/**`          | build    | build  | build |
| `docs/**` only            | skip     | skip   | skip  |

Notes:

- Every branch still builds when its app or a shared package changes, including `staging`
  and `claude/**` PR branches. Branches under `fix/**`, `feat/**`, `cursor/**`, `ci/**` and
  similar are already excluded from Vercel by `git.deploymentEnabled`.
- Lockfile or `package.json` changes build only the apps whose dependency set changed.
- To force a build, push a change under the app or a package it uses, or use "Redeploy" in
  Vercel (a redeploy does not run the ignore step).
