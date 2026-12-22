# Pilot: cash on delivery with a typed phone (D39)

Flag `cod_unverified_contact_phone` (default OFF; also needs `checkout_unverified_contact_phone` ON). King flips both in admin (Config -> Feature flags).

- The typed number is **unverified** (no SMS code). It is stored only on the checkout group and is never a refund or payout destination.
- The shop or rider **must call that number before sending the order out**; the vendor order screen says so.
- COD cap K500 and the pilot K1,000 per-checkout cap are unchanged. No COD for coupon, gift or ticket checkouts.
- Turning `checkout_unverified_contact_phone` OFF stops COD for already-stored numbers too.
- Sunset: when SMS works, turn `cod_unverified_contact_phone` OFF; the verified-phone rule applies again.
- One real prod COD test: see the step list in the project files (launch/cod-prod-test-steps.md).
