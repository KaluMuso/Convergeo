# Going global: country configuration design

Status: DRAFT for King's review (19 Dec 2026). Design only, plus one zero-behaviour-change seam (section 9). Nothing here changes what Zambia customers or vendors see. Zambia (ZM, ZMW) stays the default and the only live country.

## 1. Goal and non-goals

Goal: make "country" a first-class, data-driven concept so a second market is a configuration and adapter exercise, not a rewrite.

Non-goals: launching a second country, multi-currency carts, cross-border orders, changing any locked decision (D1–D37), or moving money logic. Integer minor units, escrow, and the state machines stay exactly as they are.

## 2. What is Zambia-specific today (audit)

| Concern             | Where it lives now                                                                                                                                                                                                          | Coupling                                                                      |
| ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| Currency            | `services/api/app/services/payments/money.py` (`SUPPORTED_CURRENCY = "ZMW"`, `assert_zmw_currency`), `packages/i18n/src/format/money.ts` (`formatK`, hard `K` prefix, `en-ZM`), `packages/types/src/api/money.ts` (`Ngwee`) | Hard-coded; also column/field names say `ngwee`                               |
| Phone               | `services/api/app/services/social/phone.py` (`+260`, `260[79][5-7]…`), OTP and WhatsApp flows                                                                                                                               | Hard-coded regex and prefix                                                   |
| Tax                 | `services/api/app/services/invoicing/*` (series RCT/INV/CRN, TPIN, VSDC stub), D13 Turnover Tax then VAT                                                                                                                    | Zambia ZRA rules baked into invoice builder wording                           |
| Payments            | `services/api/app/services/payments/registry.py` (`PaymentStrategy` protocol, provider name lookup) with only `lenco` registered                                                                                            | Good seam already exists; provider choice is not per-country                  |
| Notifications       | `services/api/app/services/notifications/adapter_registry.py` and `adapters/{whatsapp,sms,email}.py`; SMS is Africa's Talking                                                                                               | Channel adapters are pluggable; sender IDs and SMS provider are Zambia-chosen |
| Delivery addressing | Landmark + GPS, Lusaka manual dispatch, nationwide pickup (`services/dispatch`, `services/pickup`, `services/geo`)                                                                                                          | Province/district/landmark model, no postcode concept                         |
| Languages           | `packages/i18n/src/locales.ts`: en, bem, nya, fr (public), zh                                                                                                                                                               | Locale list is global, not per country                                        |
| Compliance copy     | Zambia DPA wording, escrow wording naming Lenco                                                                                                                                                                             | Copy, not code                                                                |

## 3. Core idea: a CountryConfig record

One typed record per country, loaded server-side and exposed to clients through `/public/config` (read-only subset). Resolved by (a) the vendor's registered country for money, tax and payout decisions, and (b) the buyer's selected market for display and delivery. Default is `ZM` everywhere until a second record exists.

```
CountryConfig
  code:            "ZM"                      # ISO 3166-1 alpha-2
  enabled:         true                      # only ZM true at launch
  currency:
    code:          "ZMW"                     # ISO 4217
    minor_unit:    2                         # decimals; 100 ngwee = 1 ZMW
    symbol:        "K"
    symbol_position: "prefix"
    minor_unit_name: "ngwee"
  phone:
    country_calling_code: "260"
    e164_regex:    "^\\+260[79][5-7]\\d{7}$"  # mobile only, validated server-side
    national_format_hint: "09X XXX XXXX"
  tax:
    regime_id:     "zm_turnover_tax"         # selects a TaxRegime strategy
    default_rate_bp: 400                     # basis points; mirrors D13 amendment
    vat_enabled:   false                     # per-category flag already in schema
    tax_id_label:  "TPIN"
    invoice_series: ["RCT", "INV", "CRN"]
    fiscal_device: "zra_vsdc"                # null where none
  payments:
    collection_providers: ["lenco"]          # ordered; first is default
    payout_providers:     ["lenco"]
    methods:       ["mobile_money", "card", "cod"]
    cod_cap_minor: 50000                     # K500 (guardrail)
    mobile_money_networks: ["mtn", "airtel"] # zamtel payout-only
  delivery:
    address_model: "landmark_gps"            # or "postcode", "district_ward"
    admin_levels:  ["province", "district"]
    dispatch_zones: ["lusaka"]
    pickup_nationwide: true
  languages:
    default: "en"
    enabled: ["en", "bem", "nya", "fr"]
  legal:
    privacy_regime: "zm_dpa_2021"
    escrow_provider_name: "Lenco"            # for the locked escrow wording
  notifications:
    sms_provider:  "africastalking"
    sms_sender_id: "Convergeo"
    whatsapp_enabled: true
```

Storage: a `countries` table (one row per code, JSONB `config`, `enabled`, `updated_at`), seeded with the ZM row, read through the existing `platform_config` caching pattern. Changes go through the guarded admin config path with audit log, like other config. Schema validation by a Pydantic v2 strict model on write, so a malformed row cannot be saved. The migration is additive and reversible; it is not part of this PR.

## 4. Per-concern design

### 4.1 Currency and money

Principle: stored amounts stay integer minor units. Only the unit name and the decimals vary.

- Keep the DB column and API field names (`*_ngwee`) for now; renaming is a breaking change with no benefit while only ZMW exists. For a second currency, add a sibling `currency` field on money-bearing rows (default `ZMW`) rather than renaming. Decision needed later: rename to `amount_minor` with a compatibility alias.
- Python: replace the hard-coded `SUPPORTED_CURRENCY` check with a lookup against the enabled countries' currencies. `Decimal` only, minor unit read from config (zero-decimal currencies such as RWF/UGX must not divide by 100).
- TypeScript: `formatK()` becomes a thin wrapper over `formatMoney(minor, {currency, locale})` using `Intl.NumberFormat` currency style with a Zambia override so ZMW keeps the exact `K1,234.56` output. Existing tests pin this output and must stay green.
- One order = one currency. No mixed-currency carts. A vendor sells in their country's currency. FX display ("approx. in USD") is out of scope.
- Commission, hold, and ledger rows carry the order currency. Reconciliation runs per provider+currency.

### 4.2 Phone numbers

- Replace ad-hoc `+260` code with a `normalize_phone(raw, country)` that uses the country's calling code and regex, falling back to E.164 validation (a library such as `phonenumbers` can be adopted behind this function in the implementation phase).
- Stored form is always E.164. Existing rows are already `+260…`, so no data migration.
- OTP and WhatsApp send paths accept any enabled country's number; unsupported prefixes are rejected with the existing error shape.

### 4.3 Tax regime

A `TaxRegime` strategy, selected by `tax.regime_id`, answers three questions: which tax lines apply to an order line, how invoices are numbered and worded, and which fiscal integration (if any) to call.

- `zm_turnover_tax`: current behaviour. No VAT lines on documents, titles "Payment receipt"/"Invoice", series RCT/INV/CRN-YYYY-NNNNNN, TPIN label.
- `zm_vat` (already designed per D13): activates at registration, per-category VAT flag, VSDC/Smart Invoice submission replacing `submit_to_vsdc_stub`.
- New countries add a regime class (for example `generic_vat_inclusive`, `ke_etims`, `za_vat`) without touching order, payment, or ledger code. Tax is computed server-side only and never by the client.
- Tax identifier fields on vendors become `(tax_id_type, tax_id_value)` per country; Zambia keeps TPIN. The unique-TPIN rule from the held post-pilot migration stays Zambia-scoped.
- Invoice wording is looked up from the regime plus locale, never hard-coded in the builder.

### 4.4 Payment-provider adapter

The seam exists: `PaymentStrategy` protocol and `registry.register/get`. What is missing is country awareness.

- Registry key becomes `(provider)` as today, and a `resolve_provider(country, purpose)` function returns the provider name from `payments.collection_providers` / `payout_providers`. Callers that currently pass `"lenco"` keep doing so until a second provider exists.
- A new provider implements the existing protocol (`initiate_collection`, `query_status`, `initiate_payout`, `resolve_account`, `verify_webhook`) and its own `config`/`models` package like `payments/lenco/`.
- Unchanged invariants for every provider: idempotent webhooks, references from our encoded IDs, `Decimal` at the boundary, no float, state transitions only via guarded functions, escrow and ledger semantics identical. The provider adapter maps its statuses onto our `CollectionStatus`/`TransferStatus`.
- Refund model: Lenco has no refund API so refunds are ledger-orchestrated payouts. A provider that does have refunds exposes a capability flag (`supports_native_refund`) and the refund service picks the path; default stays payout.
- Payout rails differ by country (mobile money networks, bank codes). `resolve_account` returns a normalised result; network and bank lists come from the country config.

Candidate providers for later countries (research needed, not a recommendation): Flutterwave, Paystack, Pesapal, DPO, local mobile-money aggregators. Selection is a business decision for the first target country.

### 4.5 Delivery addressing

Today: landmark plus GPS, Lusaka manual dispatch, nationwide pickup.

- Add `delivery.address_model` and `admin_levels`. Zambia: province, district, landmark text, GPS pin. A country using postcodes sets `postcode` with a regex and the checkout form shows it.
- Store addresses as a structured JSON blob keyed by the model (`{"model":"landmark_gps", ...}`) so shape changes do not need column changes. Existing rows are read as model `landmark_gps`.
- Dispatch zones and courier lists (`services/dispatch/couriers.py`) become per-country data. Shipping-rate tables are per vendor per country.
- Cross-border shipping is out of scope.

### 4.6 Languages

- `enabled` languages become a per-country list; the global `LOCALES` stays the superset of translation catalogs.
- Locale routing keeps `/{locale}/...`. A market selector sets country; the language selector is limited to that country's list; default per country.
- Number/date formatting uses `Intl` with the (language, country) pair, for example `en-ZM`, `fr-CD`. Message keys stay in next-intl; no new hardcoded strings. New-language catalogs follow the existing sidecar and placeholder checks in `packages/i18n`.
- Brand rule stays: customer-facing name "Convergeo", domain vergeo5.com. Per-country domains (ccTLDs) are a later SEO decision; hreflang by country is added then.

### 4.7 Notifications, legal, and support

- SMS provider and sender ID per country (Africa's Talking covers several African markets, so it can stay the first choice). WhatsApp templates are approved per language; each country needs a template set.
- Privacy and consent copy is keyed by `legal.privacy_regime` (Zambia DPA now; GDPR-style or local equivalents later).
- Support number, business registration and PACRA-style identifiers are per-country footer data.

## 5. Data model changes (summary, all additive)

1. `countries(code pk, enabled, config jsonb, created_at, updated_at)` with RLS: public read of the enabled subset via API only, admin write.
2. `vendors.country_code` default `'ZM'`, not null.
3. `orders.currency`, `payments.currency`, ledger rows: `currency` default `'ZMW'`.
4. `vendor_tax_ids(vendor_id, country_code, type, value)` replacing the single TPIN column over time (keep the old column until backfilled).
5. Delivery address JSON gains `model` key (readers default to `landmark_gps`).

Each migration is reversible, includes a backfill that sets Zambia defaults, and goes through the combined dry-run list for King's push. No file names with auth/api/key/token/secret.

## 6. Phased rollout

| Phase | Content                                                                                                                                                                          | Behaviour change                                    |
| ----- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| 0     | This document; one tiny code seam (section 9)                                                                                                                                    | None                                                |
| 1     | `countries` table plus ZM seed; `/public/config` exposes a read-only country block; Python and TS read currency, phone, and language from config with ZM fallbacks; parity tests | None for ZM                                         |
| 2     | `TaxRegime` strategy extraction; invoice wording from regime+locale                                                                                                              | None for ZM (golden-file test on existing invoices) |
| 3     | Currency column on orders/payments/ledger; `resolve_provider`; address model JSON                                                                                                | None for ZM                                         |
| 4     | First target country: pick provider, regime, delivery model, legal review; enable behind a flag and a closed pilot                                                               | New market only                                     |

Phases 1–3 each ship behind "ZM only" invariants: the same tests, same outputs, same money. Phase 4 needs King's go-ahead and separate legal and payment-provider work.

## 7. Testing strategy

- Parity tests: for ZM, config-driven money, phone, and invoice output equals the current hard-coded output byte for byte (reuse `money.test.ts`, `test_money.py`, invoicing golden tests).
- Failure-path tests (money rule): unsupported currency rejected, disabled country rejected, mixed-currency cart rejected, zero-decimal currency conversion, malformed country config refused at write.
- RLS tests for `countries` and the new columns.
- No new flag is needed for Phases 1–3 because behaviour does not change; Phase 4 uses a `country_<code>_enabled` flag default off.

## 8. Risks and open decisions for King

1. Column naming: keep `*_ngwee` or rename to a neutral `*_minor` (breaking, wide blast radius). Recommendation: keep until a second currency is real.
2. First target country and its payment provider (drives Phase 4 more than anything here).
3. Per-country legal entity, tax registration, and escrow licensing. Escrow holding client funds may need a licence per country; this is a legal question, not an engineering one.
4. Whether vendors can sell across countries, which this design excludes for now.
5. Search, Ask Vergeo prompts, and AI copy currently assume Zambia; per-country grounding data is separate work.
6. Hard-coded "Zambia" copy in i18n catalogs needs an audit before any non-ZM launch (not done here).

## 9. Code seam in this PR (zero behaviour change)

`services/api/app/core/country.py` adds an immutable `ZAMBIA` default (`code`, currency code, minor-unit name, calling code, phone regex) and `get_country("ZM")`. Nothing imports it yet: `payments/money.py` keeps its own `SUPPORTED_CURRENCY = "ZMW"`, and a test checks the two agree so a drift is caught. The money, phone, and tax code paths are untouched; rewiring them is Phase 1.
