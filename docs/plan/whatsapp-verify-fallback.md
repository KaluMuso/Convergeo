# WhatsApp "send us a message" sign-in fallback (design only)

Status: **reviewed design. Nothing here is built.** No code, migration, flag or setting changes.
Date: 22 Dec 2026.

## 1. Problem

Some numbers never receive our sign-in code although Meta accepts the message. On 21 Dec a test
phone received codes only after it had messaged our business number first. That is **one
observation, not a confirmed cause**. The Meta error code (logged once the status-logging changes
reach production) should be read before going beyond option A.

## 2. Two options

|                                             | A. Say hi, then resend                               | B. Verify by sending us a code                             |
| ------------------------------------------- | ---------------------------------------------------- | ---------------------------------------------------------- |
| What the customer does                      | Taps a link, sends "Hi", taps Resend, types the code | Taps a link, sends a prepared message, returns to the site |
| What confirms the number                    | The normal Supabase code                             | Our signed webhook                                         |
| Works if our messages never reach the phone | No                                                   | Yes                                                        |
| New security surface                        | None                                                 | Large (section 5)                                          |
| Needs                                       | UI copy and one public env value                     | Table, endpoints, hook change, webhook change, #1702       |

**Decision (owner, 22 Dec 2026): option A.** Building it waits for the owner's go.

**Option B is rejected** after security review (section 8), for sign-in and for confirming a phone at
checkout or on the profile: the proof runs backwards, so it can hand an attacker someone's account or
number. If A is not enough, the only route is the variant in section 5 (the customer messages us,
then types the code we reply with). Sections 4 and 5 are kept as the record of why B was rejected.

## 3. Option A: say hi, then resend

- On the code screen (and the checkout code step), after the resend countdown, show: "Code not
  arriving? Send us a message on WhatsApp, then tap Resend. Or use email or Google."
- Link: `https://wa.me/<sender>?text=Hi`. `<sender>` must be the **Cloud API sending number**, not
  the support number, so it needs its own value (`NEXT_PUBLIC_WHATSAPP_SENDER`). Hide the block
  when unset.
- No change to limits. The existing 3 codes per number per 10 minutes still applies, and the first
  failed send counts as one.
- With `whatsapp_inbound` on, each "Hi" also lands in the admin inbox. The vendor command work
  would answer a vendor's "Hi" with its menu. Both are acceptable.
- Measure: count resends from this block and successful verifications after them.

## 4. Option B (rejected): verify by sending us a code

### 4.1 Scope

- Allowed: customer sign-in, sign-up, and confirming a phone at checkout or on the profile.
- **Not allowed:** step-up checks (account deletion, payout method change), and sign-in to any
  account holding a vendor or admin role. Those keep a typed code or email.
- Zambian mobile numbers only (`+260[79]` followed by 8 digits), as the code sender does today.

### 4.2 Flow

1. The customer asks for the fallback. `POST /auth/whatsapp-verify/start {phone, purpose}`.
2. The API creates a challenge and returns `challenge_id`, a 256-bit `browser_secret`, an expiry
   and the `wa.me` link. The response is the same whether or not an account exists.
3. The prepared message is a fixed sentence per locale, for example:
   `Convergeo sign-in. I started this myself. Code: <CODE>` (`<CODE>`: 10 random base32 characters).
4. The customer sends it. The webhook confirms the challenge only if **all** of these hold:
   signature valid; `messages[].from` present and equal to the challenge phone; the whole message
   equals the fixed sentence (spacing and case ignored); challenge `pending` and not expired;
   message id not already used.
5. The browser polls `POST /auth/whatsapp-verify/claim {challenge_id, browser_secret}` every few
   seconds. Once confirmed, the claim returns a Supabase session (4.3).

The message handler runs **after STOP/START and before the inbound inbox**, so the code is never
stored in `whatsapp_inbound_messages` or logged.

### 4.3 How a session is created

A webhook confirmation is not a Supabase session. We do not mint tokens or set passwords. Instead
Auth still issues its own code and we hand it to our server instead of sending it:

1. Claim moves the challenge `confirmed -> claiming` (a conditional update, valid 30 seconds).
2. The API asks Auth for a code: `/auth/v1/otp` for sign-in or sign-up, or the existing
   phone-change request with the user's own token for checkout and profile.
3. `send-sms-otp`, after checking the hook signature, asks the database whether this number has a
   `claiming` challenge. If so it stores the code encrypted (AES-GCM, secret
   `WHATSAPP_VERIFY_KEY`) on the challenge row and returns success **without sending**. This check
   comes before the send limit and allowlist, because nothing is sent.
4. The API reads the code, calls Auth verify (`sms` or `phone_change`), deletes the stored code,
   marks the challenge `claimed` and returns the session once. The browser calls `setSession`.

To check in the build: Auth's resend cooldown applies when a code was just requested (the claim
must wait and retry), and Auth's per-IP limits will see the API server's address for all claims.

### 4.4 Data and states

`whatsapp_verify_challenges` (RLS on, no policies, client grants revoked, service role only):
`id`, `phone_hash` (HMAC, never the number), `code_hash`, `browser_secret_hash`, `purpose`,
`user_id` (checkout and profile only), `status`, `otp_ciphertext`, `consumed_wa_message_id`
(unique), `created_at`, `expires_at` (10 minutes).

`pending -> confirmed -> claiming -> claimed`, or `-> expired` / `-> failed`. Transitions only
through guarded functions, each writing an audit row. Starting a new challenge for a number expires
the older ones. Rows are deleted after 2 days.

### 4.5 Limits and switches

- Start: 3 per number per 10 minutes, a per-IP limit, and a global daily cap.
- Claim: rate limited per challenge; a wrong `browser_secret` five times fails the challenge.
- DB flag `whatsapp_verify` (missing row = off) plus a number allowlist for the pilot, separate
  from the send allowlist. Off means start returns "not available" and the hook never diverts.
- Everything fails closed: database or Auth errors give no session.

## 5. Security

**The main risk: the direction of proof is reversed.** With a typed code, the person on the website
must hold the phone. With B, the person on the website only has to get the phone's owner to send a
message. An attacker can start a challenge for a victim's number, send the victim the link under a
pretext, and be signed in as the victim. The same trick on the checkout or profile path attaches the
victim's number to the attacker's account.

Mitigations, which **reduce but do not remove** it:

- Only the fixed sentence is accepted, so a link cannot replace the wording the victim sees.
- Vendor and admin accounts are excluded; step-up checks are excluded.
- One reply to the sender after confirmation: "Your number was just used to sign in to Convergeo.
  If this was not you, contact support." It may not arrive, and it does not end the session.
- Email the account's confirmed address too, when there is one.
- Short expiry, single use, session returned only to the browser holding the secret.

**The only route if A is not enough** keeps the normal direction: the customer messages us, we
**reply** with a code, and they type it. It removes the attack above but does not help a phone that
cannot receive our replies. Option A already gets this benefit with no new code. This variant would
need its own design and review.

Other points:

| Risk                                            | Handling                                                                                 |
| ----------------------------------------------- | ---------------------------------------------------------------------------------------- |
| Forged webhook                                  | Existing `X-Hub-Signature-256` check; no app secret means reject                         |
| Meta redelivery                                 | Unique `consumed_wa_message_id` and conditional updates                                  |
| Guessing a code                                 | Useless without sending from the challenge's own number                                  |
| Concurrent normal code request while `claiming` | That code is diverted to the challenge and the other request gets none; 30-second window |
| Account enumeration                             | Start answers identically; "no account" appears only after the number is proven          |
| Recycled numbers                                | Same exposure as typed codes; not solved here                                            |
| Leak of the stored code                         | Encrypted, deleted on claim, never logged                                                |

**WhatsApp usernames.** Meta's [business-scoped user ID documentation](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids/)
says `from` can be **omitted** for people who have a username, unless we messaged or were messaged
by that number in the last 30 days or it is in our contact book. Such a message cannot confirm a
challenge. The first build must treat it as "not confirmed" and show email or Google. Asking for the
number with Meta's contact-info request is a later decision. A shared contact card must never count.

## 6. Dependencies

- **#1702** (inbound ledger): the message routing, the free-form reply helper and number masking
  that B plugs into. It and its migration must land first. A does not depend on it.
- The signed webhook must be live and subscribed to messages. Staging and production share one
  WhatsApp account callback that points at production, so B cannot be tested end to end on staging
  until a staging callback is arranged.
- #1925, #1928, #1931: B must use their hook error format (HTTP 200 with an `error` object) and keep
  the send limit untouched.
- Cost: B sends at most one reply per confirmation. Third-party reports say replies inside the
  24-hour window became chargeable on 1 Oct 2026; check Meta's rate card before building.

## 7. Tests B must ship

Wrong sender; missing `from`; altered sentence; expired, reused and superseded codes; redelivered
message id; bad signature; wrong `browser_secret`; vendor and admin refusal; flag off; hook does not
divert without a `claiming` row; code never appears in logs or the inbox table; RLS matrix.

## 8. Security review verdict

Duet, read-only, 22 Dec 2026, on commit `f8eda11e`: safe as a document; nothing is built.

- **A (section 3): approved.** No new security surface; the normal code is kept.
- **B for sign-in: not acceptable.** An attacker starts sign-in, talks the number's owner into sending
  the message and gains their account. The mitigations reduce but do not remove this.
- **B for checkout or profile phone confirmation: not acceptable either.** It lets someone attach
  another person's number.
- Diverting Auth's code in the hook (4.3) adds risk without fixing the backwards proof.
- If 4.3 were ever reused: tie the claim to the challenge's `user_id` and token on checkout and
  profile; claims from the API's own IP would break Auth's per-IP limits; a "reply STOP" instruction
  would opt people out of all WhatsApp messages (removed from section 5).
