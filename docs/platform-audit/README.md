# Convergeo platform audit

**Pilot recommendation · Hold financial clearance pending verification.** The first decisions concern manual cash refunds, the shop’s net debit after release, unpaid ticket card sessions and the visibility of disabled promotions. A hold applies to the affected workflow. It does not establish that a loss or disclosure occurred.

[Download the audit workbook](./Convergeo-Audit.xlsx) · [Source baseline](https://github.com/KaluMuso/Convergeo/commit/175cbd76b38f9272d92cffa77f621c28a94a6d74) · 19 December 2026 UTC

This review consolidates the pilot money, document privacy and storefront checks. It uses selected source paths on master at `175cbd76b38f9272d92cffa77f621c28a94a6d74`. No customer records, deployment settings or credentials were inspected. No transactions, application tests or CI runs were initiated. The checks below are proposed acceptance tests.

## How to use the register

Filter **Register** in the workbook by status and area. **Hold** identifies a source-level conflict with a pilot requirement. **Verify** calls for further evidence or a policy decision. **Observed** identifies a control present in the source. The status describes the reviewed snapshot only. For sign-off, record the integrated commit and synthetic test results, then repeat every affected check. An open PR alone cannot close a finding.

## Pilot rules

- For cash returns, record a manual refund once. Hold the affected shop earnings during an unresolved return, including during payout reservation. Offset a negative balance against future earnings without initiating a shop withdrawal.
- On shop fault, reverse the original shop net. Convergeo absorbs commission, applicable delivery and return-trip costs. Refund paid delivery once per order. On change of mind, refund the full item price and exclude original delivery.
- Book cash once, after delivery and only when the dispute and door-payment checks permit it. Reconcile late provider outcomes before attributing cash to a rider.
- While Events is off, prevent new ticket obligations and unpaid payment starts. Preserve reconciliation for funds already submitted.

## Evidence and acceptance tests

### M01 · Cash refunds — Hold

The change-of-mind flow calls the automatic refund executor. Its cash check only requires a collection.

**Acceptance check** — Route both cash lanes to awaiting_hand_refund. Record the amount, date, MoMo number and reference once. Verify zero provider payouts and cap combined refunds at cash collected.

[lane2.py L436–475](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/returns/lane2.py#L436-L475) · [execute.py L949–955](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/refunds/execute.py#L949-L955) · [PR #1608](https://github.com/KaluMuso/Convergeo/pull/1608)

### M02 · Shop net after release — Hold

The generic clawback debits the item refund less refundable delivery. It does not subtract the original commission.

**Acceptance check** — On a K1,000 item with K100 commission, return K1,000 to the buyer and debit the shop K900. Reverse commission once. Check the balance after a prior payout.

[execute.py L631–642](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/refunds/execute.py#L631-L642) · [templates.py L301–318](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/ledger/templates.py#L301-L318) · [PR #1657](https://github.com/KaluMuso/Convergeo/pull/1657)

### M03 · Duplicate item claims — Verify

Each return gets a new ID. Refund idempotency uses that ID, so same-key retry handling alone cannot prove one refund per item.

**Acceptance check** — Submit two simultaneous returns for one item in a multi-item order. Require one live claim and one refund. Confirm another item remains independently returnable.

[lane2.py L448–470](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/returns/lane2.py#L448-L470) · [returns.py L320–336](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/returns.py#L320-L336) · [PR #1657](https://github.com/KaluMuso/Convergeo/pull/1657)

### M04 · Change of mind — Observed

The full-item calculation zeroes delivery deductions, return transport and restocking. The buyer retains responsibility for the original delivery charge.

**Acceptance check** — On a K1,000 item plus K50 original delivery, preview, execution and retry should all return K1,000. Test coupon allocation separately against the amount paid.

[math.py L74–84](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/refunds/math.py#L74-L84) · [lane2.py L412–425](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/returns/lane2.py#L412-L425) · [execute.py L750](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/refunds/execute.py#L750-L750) · [PR #1631](https://github.com/KaluMuso/Convergeo/pull/1631)

### M05 · Collection and disputes — Verify

The collection and shop release are separate postings. A shared collection key prevents duplicate booking but does not establish a dispute check at each posting.

**Acceptance check** — Race a dispute with confirmation. Refuse new booking during an open dispute, prevent duplicate releases and reconcile a crash between postings.

[cod.py L493–526](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/payments/cod.py#L493-L526) · [cod.py L556–565](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/payments/cod.py#L556-L565) · [PR #1624](https://github.com/KaluMuso/Convergeo/pull/1624)

### M06 · Late door payment — Verify

An expired Mobile Money attempt may later succeed. The booking path checks for a recorded door settlement before posting cash.

**Acceptance check** — Keep unresolved attempts out of rider cash. Test delayed success during redelivery, terminal failure, duplicate callbacks and collector attribution.

[door.py L97–102](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/payments/door.py#L97-L102) · [door.py L1482–1494](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/payments/door.py#L1482-L1494) · [cod.py L511–526](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/payments/cod.py#L511-L526) · [PR #1624](https://github.com/KaluMuso/Convergeo/pull/1624)

### T01 · New commitments — Observed

Paid checkout and free RSVP now call the Events guard. Fresh payment claims check for tickets before the payment RPC.

**Acceptance check** — With Events off, refuse both ticket entry points and new card or MoMo claims. Keep product-only checkout available.

[internal_tickets.py L105–114](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/internal_tickets.py#L105-L114) · [internal_tickets.py L146–157](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/internal_tickets.py#L146-L157) · [initiate.py L273–278](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/payments/initiate.py#L273-L278) · [PR #1632](https://github.com/KaluMuso/Convergeo/pull/1632)

### T02 · Unpaid card resume — Hold

The resume path skips the Events check and returns widget details. An existing attempt alone does not prove money has reached the provider.

**Acceptance check** — Disable Events after session creation but before widget launch. Block unpaid collection while allowing verification and reconciliation of submitted payments.

[initiate.py L273–278](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/payments/initiate.py#L273-L278) · [payments_card.py L681–707](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/payments_card.py#L681-L707) · [page.tsx L268–279](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/apps/customer/app/%5Blocale%5D/%28shop%29/checkout/card/%5BpaymentId%5D/page.tsx#L268-L279) · [PR #1658](https://github.com/KaluMuso/Convergeo/pull/1658)

### D01 · Export bucket — Verify

Exports include invoice snapshots. The API issues a 15-minute link. The inspected bucket configuration does not establish the deployed privacy of private-artifacts.

**Acceptance check** — Verify a private bucket, denied anonymous listing and cross-account reads, expiring links and removal of expired bundles using synthetic records.

[privacy.py L36–38](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/privacy.py#L36-L38) · [privacy.py L201–204](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/privacy.py#L201-L204) · [privacy.py L247–265](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/privacy.py#L247-L265) · [config.toml L127–140](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/supabase/config.toml#L127-L140) · [PR #1630](https://github.com/KaluMuso/Convergeo/pull/1630)

### D02 · Licence evidence — Verify

The licence API stores a relative document reference. The KYC uploader accepts NRC and selfie types. Licence ownership and signing remain unverified.

**Acceptance check** — Document the bucket and signer. Reject another vendor’s object reference and require authorized review before download.

[vendor_licences.py L130–142](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/vendor_licences.py#L130-L142) · [vendor_licences.py L398–404](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/vendor_licences.py#L398-L404) · [kyc_media.py L45–48](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/kyc_media.py#L45-L48)

### D03 · KYC reviewer scope — Verify

KYC detail requires vendors.manage. Moderators inherit that permission. Review links last five minutes.

**Acceptance check** — Confirm the approved reviewer list. Test the least-privileged reviewer, unrelated vendors and revoked roles. Audit document access without recording signed links.

[auth.py L220–222](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/core/auth.py#L220-L222) · [auth.py L451–459](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/core/auth.py#L451-L459) · [admin_kyc.py L36](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/admin_kyc.py#L36-L36) · [admin_kyc.py L747–753](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/admin_kyc.py#L747-L753)

### D04 · KYC object ownership — Observed

The signer derives the vendor scope and the validator checks the vendor folder and canonical document name.

**Acceptance check** — With two synthetic owners, confirm each can upload only to their own namespace and cannot list or read the other’s objects.

[kyc_media.py L84–103](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/kyc_media.py#L84-L103) · [document_evidence.py L87–106](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/services/kyc/document_evidence.py#L87-L106) · [config.toml L127–133](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/supabase/config.toml#L127-L133)

### D05 · Invoice grant scope — Verify

The grant covers order, subject, role and expiry. The document kind is selected separately. Order authorization is rechecked at redemption.

**Acceptance check** — Verify that a grant only returns the intended document, rejects unrelated orders and expires after ten minutes. Preserve the live ownership check.

[invoices.py L45](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/invoices.py#L45-L45) · [invoices.py L66–73](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/invoices.py#L66-L73) · [invoices.py L238–253](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/invoices.py#L238-L253) · [invoices.py L265–279](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/invoices.py#L265-L279)

### F01 · Flash promotions — Hold

The ordinary homepage reads slots directly. The preview API filters flash deals. The banner checks time and content without checking the switch.

**Acceptance check** — With a live synthetic campaign and ads_flash_deals off, remove the countdown, link and empty space in ordinary and preview modes. Repeat with a warm cache.

[merch-data.ts L284–291](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/apps/customer/app/%5Blocale%5D/%28shop%29/_components/merch-data.ts#L284-L291) · [merch-data.ts L548–555](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/apps/customer/app/%5Blocale%5D/%28shop%29/_components/merch-data.ts#L548-L555) · [admin_merch.py L662–663](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/services/api/app/routers/admin_merch.py#L662-L663) · [page.tsx L147–149](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/apps/customer/app/%5Blocale%5D/%28shop%29/page.tsx#L147-L149) · [flash-deal.tsx L33–49](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/apps/customer/app/%5Blocale%5D/%28shop%29/_components/flash-deal.tsx#L33-L49)

### F02 · Vertical discovery — Observed

A shared resolver checks explicit Services and Events switches. Search tabs filter hidden kinds and the homepage checks the Events row.

**Acceptance check** — Test both flags independently across menus, stored links, result counts, suggestions and direct pages in all public locales.

[storefront-availability.ts L20–22](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/apps/customer/lib/storefront-availability.ts#L20-L22) · [results-tabs.tsx L511–515](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/apps/customer/app/%5Blocale%5D/%28shop%29/_components/search/results-tabs.tsx#L511-L515) · [page.tsx L291–294](https://github.com/KaluMuso/Convergeo/blob/175cbd76b38f9272d92cffa77f621c28a94a6d74/apps/customer/app/%5Blocale%5D/%28shop%29/page.tsx#L291-L294) · [PR #1625](https://github.com/KaluMuso/Convergeo/pull/1625)

## Change coordination

The table records GitHub state at review time. Open branches may have changed since earlier reviews. Their inclusion does not certify their fixes. The coordinator will reconcile the overlapping customer copy in #1656 and #1626. Review their combined wording against the refund and delivery rules before publication.

| PR                                                       | State  | Reviewed reference                                                                                | Scope                                                                                                         |
| -------------------------------------------------------- | ------ | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| [#1608](https://github.com/KaluMuso/Convergeo/pull/1608) | open   | [ff103307](https://github.com/KaluMuso/Convergeo/commit/ff103307018afe725eef153f65e6ba4976be98c5) | fix(returns): hand-refund path for cash-order returns (#1600)                                                 |
| [#1624](https://github.com/KaluMuso/Convergeo/pull/1624) | open   | [9cecd29a](https://github.com/KaluMuso/Convergeo/commit/9cecd29a4f81754b0bafc2e3b262e844b1898fb8) | feat(admin): Confirm cash collected button for delivered cash orders (#1623)                                  |
| [#1625](https://github.com/KaluMuso/Convergeo/pull/1625) | Merged | [779716ca](https://github.com/KaluMuso/Convergeo/commit/779716ca32e0c6150df7557dd7c2107e297ee485) | fix(customer): hide services and events everywhere while their flags are off                                  |
| [#1626](https://github.com/KaluMuso/Convergeo/pull/1626) | open   | [5c0c5397](https://github.com/KaluMuso/Convergeo/commit/5c0c5397aa155f39150979d866791c119e418898) | fix(customer): pilot-true legal and help copy, wrapped list markdown, hide event help                         |
| [#1630](https://github.com/KaluMuso/Convergeo/pull/1630) | open   | [757450fc](https://github.com/KaluMuso/Convergeo/commit/757450fca40b80cd0c9abf1b214e797dc7b855ff) | feat(storage): create private-artifacts bucket for data exports                                               |
| [#1631](https://github.com/KaluMuso/Convergeo/pull/1631) | Merged | [4aef1366](https://github.com/KaluMuso/Convergeo/commit/4aef1366118d22f5bdbbf799867e0a18cc8eea61) | fix: refund the full item price on change-of-mind returns (pilot)                                             |
| [#1632](https://github.com/KaluMuso/Convergeo/pull/1632) | Merged | [9f56a282](https://github.com/KaluMuso/Convergeo/commit/9f56a282c09db8e622d480eb5b0f7bbbc2f91e8d) | fix(api): gate payment start for ticket checkouts behind events_live                                          |
| [#1656](https://github.com/KaluMuso/Convergeo/pull/1656) | open   | [bc9d5697](https://github.com/KaluMuso/Convergeo/commit/bc9d5697e9451e7ee753b628512b6dee6c91353a) | fix(customer): align pilot returns, manual payouts and K500 cash-on-delivery copy                             |
| [#1657](https://github.com/KaluMuso/Convergeo/pull/1657) | open   | [7616242b](https://github.com/KaluMuso/Convergeo/commit/7616242b787b57aca80e768eeef8a6506dc3e201) | fix(returns): clawback reverses the shop's net only after release; one live return per item (#1631 follow-up) |
| [#1658](https://github.com/KaluMuso/Convergeo/pull/1658) | open   | [81f38596](https://github.com/KaluMuso/Convergeo/commit/81f385964a29bef3d29039b40cd0f75a1616e0fa) | fix(api): do not resume an unpaid ticket card session while events_live is off (#1632 follow-up)              |
