# Auth email branding (Convergeo)

The name people see is **Convergeo** (King, 10 Dec 2026); the domain stays `vergeo5.com`.
Supabase Auth sends the sign-in and payout-number verification codes, so their subject and
sender name live in the Supabase dashboard (prod `dpadrlxukcjbewpqympu`, staging
`iyasmrmbcrvlfxpzescb`), not in the API. The API's own emails already use
`TEMPLATE_STREAMS` (`adapters/email.py`).

Dashboard changes (King, per project):

1. Authentication > Emails > SMTP Settings: **Sender name** = `Convergeo`
   (sender address stays on the verified Resend domain, e.g. `no-reply@mail.vergeo5.com`).
2. Authentication > Emails > Templates, set Subject on each:
   - Confirm sign up: `Confirm your Convergeo account`
   - Magic link (used for email OTP codes, incl. payout number change): `Your Convergeo verification code`
   - Reset password: `Reset your Convergeo password`
   - Change email address: `Confirm your new Convergeo email`
   - Reauthentication: `Your Convergeo verification code`
   - Invite user: `You have been invited to Convergeo`
3. In each template body replace any "Vergeo5" name with "Convergeo" (links keep `vergeo5.com`).

SMS sender stays "Convergeo"; legal copy keeps "Convergeo Online Services".
