# Vendor login email toggle — review proof (#1378)

## Root cause (hit target, not invalid HTML)

The phone login help control is a `<button type="button">` inside `FormField` help text. Valid HTML allows that inside `<p>`; browsers do not reparent the button. The production failure on 360×800 was **touch targeting**:

- Before `min-h-11`, the button’s layout box was ~19px tall (text line-height only).
- `elementFromPoint` at the toggle **centre** still returns `BUTTON[type=button]` (invalid-HTML / overlay theories ruled out).
- `elementFromPoint` **16px below centre** returns `FORM` on the parent UI, so `onEmailFallback` never ran on real taps.
- Playwright `locator.click()` aims at the box centre and still passed on the old UI, which hid the bug.

**Fix:** `min-h-11` on the email fallback control in shared `apps/customer/app/[locale]/(auth)/_components/phone-form.tsx` (vendor and customer login both use this `PhoneForm`; commit `170926fb8615`), plus `e2e/specs/vendor-login-email-toggle.spec.ts` pointer click at `box.y + height/2 + 16`.

## E2E spec — parent vs fix

| SHA                                         | Role                                  | Expected `vendor-login-email-toggle.spec.ts` |
| ------------------------------------------- | ------------------------------------- | -------------------------------------------- |
| `5e7de375218c68fafb91b02bbd968f6933c51542`  | Parent (form-field help wrapper only) | **Fails** offset pointer click on 360×800    |
| `170926fb861586ac7f500dddfa6d23c5ca81890b`  | Fix (`min-h-11` touch target)         | **Passes**                                   |
| `HEAD` on `cursor/vendor-email-toggle-5945` | Same fix + master merge               | **Passes**                                   |

Repro locally (vendor app on `:3001`):

```bash
cd e2e
E2E_BASE_URL=http://127.0.0.1:3000 E2E_VENDOR_BASE_URL=http://127.0.0.1:3001 \
  npx playwright test specs/vendor-login-email-toggle.spec.ts
```

Local re-run (2026-12-10, vendor `pnpm --filter vendor dev` on `:3001`, dummy `NEXT_PUBLIC_SUPABASE_*`):

**Parent UI (`phone-form` at `5e7de375`, final spec)** — fails at offset `elementFromPoint` (`FORM`):

```
✘ vendor login · phone help email toggle opens the email form (pointer click) (3.0s)
Expected pattern: /^BUTTON/i
Received string:  "FORM"
```

**Fix (`min-h-11` + final spec)** — passes:

```
✓ vendor login · phone help email toggle opens the email form (pointer click) (11.7s)
1 passed (12.5s)
```

To confirm failure on parent:

```bash
git checkout 5e7de375218c68fafb91b02bbd968f6933c51542
# restart vendor dev, then run the same playwright command → expect 1 failed
git checkout cursor/vendor-email-toggle-5945
```

CI: after push, use the **E2E** job on the PR workflow run for pass logs on `170926fb` / branch HEAD. Parent failure is not expected in CI history unless a one-off job is dispatched on `5e7de375`.

## RELCTRL-01 “Merge release gate” failure

On run [48535568520](https://github.com/KaluMuso/Convergeo/actions/runs/48535568520) (candidate `170926fb`):

- **Release control contract (RELCTRL-01)** — pass
- **Merge release gate (RELCTRL-01)** — fail with: `no protected staging operation found for candidate 170926fb8615`

That merge gate is release-train policy (staging operation linkage for the candidate SHA), not a test or lint failure on this PR. It does not block the functional fix; King/Claude resolves staging ops when promoting to `release/*`.
