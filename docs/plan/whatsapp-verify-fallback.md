# WhatsApp sign-in fallback: say hi, then resend

Status: **approved design** (owner go, 22 Dec 2026). The screen change ships in its own PR.

## 1. Problem

Some numbers never receive our sign-in code although Meta accepts the message. On 21 Dec a test
phone received codes only after it had messaged our business number first. That is **one
observation, not a confirmed cause**. The Meta error code (logged once the status-logging changes
reach production) should be read to confirm it.

## 2. What the customer does

Taps a link, sends "Hi" to our business number, taps Resend, and types the normal code. The code
and how it is checked do not change.

## 3. Build

- On the code screen and the checkout code step, show: "Code not arriving? Send us a message on
  WhatsApp, then tap Resend. Or use email or Google."
- Link: `https://wa.me/<sender>?text=Hi`. `<sender>` is the **Cloud API sending number**, not the
  support number, so it has its own public value, `NEXT_PUBLIC_WHATSAPP_SENDER`. The block is hidden
  when the value is unset.
- No change to limits. The existing 3 codes per number per 10 minutes still applies, and the first
  failed send counts as one.
- No API, database, webhook or hook change.
- With `whatsapp_inbound` on, each "Hi" also lands in the admin inbox. The vendor command work would
  answer a vendor's "Hi" with its menu. Both are acceptable.
- Measure: count resends from this block and successful verifications after them.

## 4. Not doing: confirming a number from an inbound message

Letting the webhook confirm a number when the customer sends us a prepared message was designed,
reviewed and rejected (Duet, then the owner, 22 Dec). The proof runs backwards: someone else can
start the sign-in, persuade the number's owner to send the message, and gain the account or attach
the number to their own.

If saying hi is not enough, the only route to consider is the normal direction: the customer
messages us, we **reply** with a code, and they type it. It would not help a phone that cannot
receive our replies, and it needs its own design and security review.

## 5. Security review

Duet, read-only, 22 Dec 2026: the say-hi flow is approved. No new security surface; the normal code
is kept.
