# Auth email branding (Vergeo5)

Public brand is **Vergeo5**. Supabase Auth sends the sign-in and payout-number
verification codes, so their subject and sender name live in the Supabase dashboard
(prod `dpadrlxukcjbewpqympu`, staging `iyasmrmbcrvlfxpzescb`), not in the API.
The API's own emails already use `TEMPLATE_STREAMS` (`adapters/email.py`).

Dashboard changes (King, per project):

1. Authentication > Emails > SMTP Settings: **Sender name** = `Vergeo5`
   (sender address stays on the verified Resend domain, e.g. `no-reply@mail.vergeo5.com`).
2. Authentication > Emails > Templates, set Subject on each:
   - Confirm sign up: `Confirm your Vergeo5 account`
   - Magic link (used for email OTP codes, incl. payout number change): `Your Vergeo5 verification code`
   - Reset password: `Reset your Vergeo5 password`
   - Change email address: `Confirm your new Vergeo5 email`
   - Reauthentication: `Your Vergeo5 verification code`
   - Invite user: `You have been invited to Vergeo5`
3. In each template body replace any "Convergeo" text with "Vergeo5".

SMS sender stays "Convergeo"; legal copy keeps "Convergeo Online Services".
