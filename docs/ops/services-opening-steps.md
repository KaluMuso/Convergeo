# Steps for opening services

Services are switched off. Only King changes a switch. Do these in order.

1. Release the API first, then the customer, vendor and admin apps.
2. Keep both job schedules in n8n off: the job confirmation tick and the job expiry tick. The
   confirmation tick completes jobs by itself, and the pilot rule is no automatic release. It stays
   off until Codex has cleared the change. The expiry tick is read together with it.
3. Check on staging, with services on: post a job, send a price, accept, pay, see each other's
   phone number, share the address, mark done, confirm, review.
4. Check that a shop with a live service shows no phone number on its public page.
5. Turn on `services_live`. This opens posted jobs only.
6. Open each other way on its own, later: `services_book_now`, `services_free_requests`,
   `services_direct_quotes`.

To close services again, turn `services_live` off. Jobs that are already paid keep running.
