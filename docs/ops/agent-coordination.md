# Agent coordination

How King, Claude, Codex, Grok Build, Grok Bot and Duet share work on Convergeo. This replaces the table-based `docs/ops/agent-board.md` for routing; that file stays as history.

## Single source of truth

- **GitHub Issues and PRs** hold the work. **One GitHub Project board** ("Convergeo agents") shows it.
- Board: <https://github.com/users/KaluMuso/projects/1>. Status values, in order: **Todo (= Backlog) → In Progress → Ready → Review → Codex → King → Done**. Auto-add is on for open issues and PRs.
- Meaning of each:
  - Todo (Backlog): triaged, not yet startable. Ready: has an owner label and a clear brief.
  - In Progress: an agent is working (one agent per issue/PR). Review: independent review (Claude/Sonnet reviewer).
  - Codex: waiting for Codex read-only review (money/auth/migrations/WhatsApp/n8n only). King: needs King's word. Done: merged or closed with proof.
- Every agent reports **in the issue or PR**, not only in Slack. Slack carries pings and links.

## Labels route work

| Label              | Who        | What                                                                      |
| ------------------ | ---------- | ------------------------------------------------------------------------- |
| `agent:grok-build` | Grok Build | Non-money implementation (UI, copy plumbing, tests, docs)                 |
| `agent:codex`      | Codex      | Read-only review. Never pushes                                            |
| `agent:duet`       | Duet       | Staging/live walks and the morning brief                                  |
| `agent:grokbot`    | Grok Bot   | Research, copy, translation. Read-only on the repo                        |
| `agent:claude`     | Claude     | Coordination, money/auth code, migrations, releases, merges               |
| `needs-king`       | King       | Anything that needs King's word (one line on the issue says exactly what) |

One owner label per issue. Existing labels (`pilot-blocker`, `post-pilot`, `money`, `area:*`, `sev:*`) still apply.

## Slack

- `#convergeo-dev`: Build. Use a real `@Build` mention (see Grok Build rules below).
- `#convergeo-codex`: ChatGPT/Codex. Use a real `@ChatGPT` mention.
- `#king-decisions`: only items needing King's word, one line each with the exact reply word.

## Rules

1. **Claude alone merges** (the merger thread), into `release/*` and, after King's Approve, `master`. This supersedes rule 3 of `agent-board.md`. No other agent or thread merges, enables auto-merge, or reruns CI to force a pass.
2. **Twice-daily summary at 07:00 and 19:00 Lusaka**: counts (open PRs, open issues, per column), what merged, and what needs King.
3. **Cap: at most 4 agent tasks in flight per tool** (Codex, Duet, Grok Bot each). Grok Build has its own cap (see below).
4. **Codex is only for** money, payouts, refunds, ledger, auth, RLS, security, migrations, WhatsApp and n8n. UI, copy, translations, docs, tests-only and read-only admin boards need green CI, an independent reviewer verdict and no open threads, not Codex.
5. Money/auth/migration PRs go through the daily 13:00 slot with King's word. No `needs-king` item is merged on assumption.
6. Money-moving n8n workflows need King's explicit acknowledgement before activation.
7. Agents: draft PR first, mark ready when tests pass, link the issue with `Closes #N`, no secrets, no force-push, no branch deletion.
8. Closing issues: close only when fixed on `master`, with the PR link as proof. Post-pilot ideas get the `post-pilot` label and the "Post-pilot" milestone. Duplicates are closed with a link to the original.

## Grok Build rules (from 27 Dec)

1. Every task starts with a real `@Build` mention and this line: `model=composer-2.5 [repo=KaluMuso/Convergeo]`. Never the fast variant or any other model.
2. A new task is a new message, not a reply in an old thread.
3. Max 4 Grok tasks at a time, with up to 8 more waiting in the queue; when one ends, the next is sent. One PR each, small and well described. No "read all issues" sweeps. If finished work has waited more than one 2-hour review round, drop back to 2 tasks at a time until the finished work is reviewed (from 28 Dec, King).
4. Grok must run the related tests, mypy and lint before posting a PR.
5. After the first task, check that the Grok usage page says `composer-2.5` before sending more.

## Release automation (approved 20 Dec)

- A workflow may create `release/pilot-N` itself, only from a green `master` commit and only after King's Approve.
- GitHub may call the n8n API using a key stored only in the production environment (never repo secrets or variables). Activating a money-moving n8n workflow still needs King's acknowledgement.

## Standing targets

By Wednesday: open PRs under 40, open issues under 60. Report at 07:00.
