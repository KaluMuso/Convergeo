# WhatsApp sign-in fallback: help when a code has not arrived

Status: **approved design** (owner go, 22 Dec 2026). The screen change ships in its own PR.

## 1. Problem

Delivery of our WhatsApp sign-in code is **intermittent**. On 22 Dec a number that had missed earlier
codes received one, and its owner had not messaged us first. So messaging us first is **not proven**
to fix it.

Likely cause, **not confirmed**: the phone was asleep or offline, and Meta drops authentication
messages after about 10 minutes. The owner is testing awake against asleep phones. The template and
its time limit stay as they are until then.

## 2. What the customer sees

In this order, on the code screen and the checkout code step:

1. "Code not arriving? Open WhatsApp on your phone, check you are online, then tap Send a new code."
2. A "Send us Hi" link to our business number. It is something to try, not a promise or a required
   step.
3. "Use email or Google". Left out for a buyer who is already signed in that way.

The code and how it is checked do not change.

## 3. Build

- The block shows only while phone sign-in is on (`NEXT_PUBLIC_PHONE_OTP_ENABLED`).
- Link: `https://wa.me/<sender>?text=Hi`. `<sender>` is the **Cloud API sending number**, not the
  support number, so it has its own public value, `NEXT_PUBLIC_WHATSAPP_SENDER`. The link is hidden
  when the value is unset.
- No change to limits. The existing 3 codes per number per 10 minutes still applies, and the first
  failed send counts as one.
- No API, database, webhook or hook change.
- With `whatsapp_inbound` on, each "Hi" also lands in the admin inbox. The vendor command work would
  answer a vendor's "Hi" with its menu. Both are acceptable.
- It goes to staging first.

## 4. Not doing: confirming a number from an inbound message

Letting the webhook confirm a number when the customer sends us a prepared message was designed,
reviewed and rejected (Duet, then the owner, 22 Dec). The proof runs backwards: someone else can
start the sign-in, persuade the number's owner to send the message, and gain the account or attach
the number to their own.

If this is not enough, the only route to consider is the normal direction: the customer
messages us, we **reply** with a code, and they type it. It would not help a phone that cannot
receive our replies, and it needs its own design and security review.

## 5. Security review

Duet, read-only, 22 Dec 2026: sending "Hi" and then asking for a new code is approved. No new
security surface; the normal code is kept. The wording and order in section 2 are the owner's, set
after that review.
