# Convergeo Lusaka Pilot Playbook (`vergeo5.com`)

**Document Purpose:** Practical operating playbook for Convergeo's Lusaka pilot across five launch categories: Stationery / School Supplies, Electronics + Solar / Backup Power, Wholesale (FMCG & B2B), Events, and Beauty Services.  
**Last Updated:** December 2026 (Lusaka, Zambia — CAT / UTC+2)

> **Status: research input, corrected 20 Dec 2026.** Drafted by Grok from public sources; corrected against Convergeo's pilot rules before filing. Locked decisions live in `docs/plan/00-decisions.md` and the pilot scope in `docs/plan/capabilities-model.md`; where this file disagrees, they win. Prices marked `(unverified)` are estimates. Do not quote competitor fees or prices externally until checked.
>
> **Corrections made to the original:**
>
> - Vendor payout minimum is **K300** (not K150); the K8.50 fee is unchanged. (Other K150 figures are ticket or deposit prices and are unchanged.)
> - **3% is the Supplies (wholesale) commission paid by the vendor**, not a buyer discount or built-in tier pricing.
> - Removed claims about features that are **not switched on**: WhatsApp auto-messages and WhatsApp tickets/reminders, the offline gate scanner, the per-staff slot calendar, a sponsor sales dashboard, and ZRA Smart Invoice.
> - Removed Zamtel as a payment method (not offered).
> - Timings now come from code and `platform_config` (unpaid prepaid cancel 12h; delivered auto-confirm 48h; COD completes only after cash is booked), not from the original.
> - Section 4 (WhatsApp templates) is **draft wording only** and uses plain template names with no `convergeo_` prefix, to match the approved templates, not submitted to Meta. See the comparison with the 14 approved templates in the PR description.

---

## Convergeo Platform Ground-Truth Rules (Pilot Reference)

Every sales conversation, onboarding step, product page, and customer notification in the Lusaka pilot must stay strictly aligned with these live platform rules:

- **Escrow Flow:** `You paid → Held by Convergeo → Released`
- **Vendor Payouts:** Minimum **K300** payout threshold; flat **K8.50** transfer fee per payout (shown to the vendor and deducted from the payout).
- **Cash on Delivery (COD) & Prepaid Expiry:** COD is capped at **K500 including delivery** and needs a signed-in buyer with a phone number. Timings are read from code and `platform_config` (checked 20 Dec 2026, seed values; prod may override): **unpaid prepaid orders auto-cancel after 12 hours** (`unpaid_order_cancel_hours`; COD orders are never auto-cancelled); **delivered orders auto-confirm 48 hours after delivery** (`release_after_delivered_hours`) unless a dispute is open, and a **delivered COD order does not auto-complete at 48 hours: it stays `delivered` until the cash is booked**, then completes. Vendor accept window is 24 hours (`vendor_accept_hours`).
- **Services Escrow:** **100% upfront** paid by the customer and held in escrow by Convergeo until service completion.
- **Events Escrow:** Ticket funds are held in escrow by Convergeo until **after the event**.
- **Fee Structure:** The customer pays the Lenco payment fee; Convergeo earns its commission from the vendor (**3% on Supplies / wholesale**, 5% electronics, 8% home, 10% fashion & beauty, 12% services, 5% event tickets, 0% free RSVP). **3% is the Supplies commission, not a discount to the buyer.** Wholesale tier prices are set by the vendor. Delivery is charged separately.
- **WhatsApp (D35):** Customer and transactional WhatsApp, when switched on, runs only on the **official Meta WhatsApp Business Cloud API** (never WAHA). **WhatsApp auto-messages are not switched on in the pilot.** Pilot messages go by email and in-app; support is a human-answered number (the support number shown on the Contact page). Do not promise WhatsApp tickets, confirmations or reminders.
- **Parked Features (Do Not Promise as Live):** Buy Now, Pay Later (BNPL — pending Bank of Zambia licence) and cash gift cards (pending 2026 National Payment Systems Act legal review).
- **Terminology Standard:** Always use **"Mobile Money"** (Airtel Money, MTN Mobile Money; Zamtel is not offered in the pilot) across customer communications and templates.

---

## Section 1: Category Deep-Dives (Lusaka Pilot)

> **Pricing & Data Integrity Note:** Prices backed by live Zambian vendor/platform listings checked during this research run are cited with their source URLs. All other Kwacha ranges are explicitly marked `(unverified)` or `(unverified local estimate)` so field and product teams never mistake estimates for audited quotes.

---

### 1.1 Stationery / School Supplies

#### What Lusaka Customers Check Before Buying

- **Exact school booklist match:** Parents and school bursars verify exact exercise book ruling (A4 vs A5, 40/80/192 pages, lined vs squared vs plain, Grade 1 vs upper primary), textbook edition/ISBN, and curriculum alignment (ECZ / Cambridge / IGCSE).
- **Paper quality & binding:** Bond paper vs newsprint (whether ink bleeds through), hardcover durability for counter books, and whether mathematical sets, scientific calculators (e.g., Casio fx-82MS/fx-991EX), and pens are genuine rather than fragile knockoffs.
- **Pack counts & unit pricing:** Whether a listed price is per single item, per pack of 5/10, or per dozen/box—especially during back-to-school rushes (January, May, September).
- **Stock availability & same-day/next-day delivery:** Parents buying last-minute before term opens need confirmation that the entire list is actually in stock in Lusaka so they do not make three trips to Cairo Road or Kamwala.
- **Receipt availability (ZRA Smart Invoice is not live):** Corporate offices, NGOs, and private schools check whether the vendor can issue a receipt for reimbursement. Convergeo issues a payment receipt; do not promise a ZRA Smart Invoice.

#### Top 5 Trust Signals (Lusaka Buyers)

1. **Verified Lusaka shopfront address** (e.g., Cairo Road, Kamwala, Manda Hill, East Park, Woodlands) with clear pickup/dispatch hours.
2. **Itemized bundle checklists** matching common Lusaka school supply lists (page count, ruling, brand clearly stated in photos and specs).
3. **Convergeo escrow badge** (`You paid → Held by Convergeo → Released`) guaranteeing refunds if wrong editions or missing quantities arrive.
4. **Authentic brand close-ups** showing original packaging/holograms on calculators, pens (BIC, Staedtler, Faber-Castell), and textbooks.
5. **Fast replacement & COD eligibility** on orders ≤K500 so cautious first-time parents can verify items on delivery before scaling to full-term baskets.

#### Typical Price Ranges in Zambian Kwacha (ZMW)

| Item / Sub-Category                                              | Typical Lusaka Price Range (ZMW) | Verification Status / Source                                                                                                              |
| ---------------------------------------------------------------- | -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Standard A5/A4 exercise book (40–80 pages, newsprint/bond)       | **K1 – K10** per book            | Verified ([Penmarks Limited, Cairo Rd](https://penmarks.net/shop/exercise-book/))                                                         |
| Executive A4 80-page lined exercise book (e.g., Lila)            | **K18** per book                 | Verified ([Bookworld Zambia](https://www.bookworldzambia.com/stationery/writing-books/lila-executive-a4-80-pages-lined-exercise-book-wp)) |
| A4 hardcover counter book (192–288 pages)                        | **K35 – K85** per book           | `(unverified local estimate)`                                                                                                             |
| Box of ballpoint pens (50-pack) / geometry set                   | **K60 – K180**                   | `(unverified local estimate)`                                                                                                             |
| Scientific calculator (standard secondary school)                | **K250 – K750**                  | `(unverified local estimate)`                                                                                                             |
| Primary/secondary school backpack                                | **K250 – K900**                  | `(unverified local estimate)`                                                                                                             |
| Full back-to-school stationery bundle (1 child, excl. textbooks) | **K450 – K1,500**                | `(unverified local estimate)`                                                                                                             |
| Primary/secondary textbook (local ECZ vs Cambridge)              | **K120 – K850** per book         | `(unverified local estimate)`                                                                                                             |

#### Common Payment Habits

- **Mobile Money (Airtel Money, MTN Mobile Money; Zamtel is not offered in the pilot):** Dominant for parents ordering online or via WhatsApp for quick checkout and school-gate/home delivery.
- **Cash / COD:** Very common for baskets under K500; fits cleanly under Convergeo's **≤K500 COD cap**. Larger multi-child back-to-school baskets (K600–K2,500+) must be prepaid via Mobile Money or card (unpaid prepaid orders are cancelled automatically; do not quote the hours).
- **Bank Transfer / Corporate LPO:** Used by private schools, churches, NGOs, and offices buying reams of A4 paper and term supplies in bulk.

---

### 1.2 Electronics + Solar / Backup Power

#### What Lusaka Customers Check Before Buying

- **ZESCO load-shedding runtime & true capacity:** Buyers scrutinise real watt/kVA ratings, pure sine wave vs modified sine wave output (critical for fridges, TVs, and laptops), and LiFePO4 lithium vs lead-acid/gel battery cycle life (1,500–6,000 cycles vs short-lived gel batteries).
- **What is included vs excluded:** Whether solar combos include panels, mounting rails, DC/AC protection kits, cabling, and installation—or hardware only.
- **Genuine serial numbers, IMEI & sealed boxes:** For smartphones, laptops, and routers (Starlink kits, MiFi, UPS), Lusaka buyers check sealed packaging, IMEI verification, UK/Zambian 3-pin plugs, and local network/5G/4G band compatibility.
- **Local Lusaka warranty & after-sales support:** Buyers strongly prefer sellers with a physical Lusaka showroom/workshop who honour 1-year phone/electronics warranties or 5-to-10-year inverter/lithium battery warranties locally rather than "import-only" sellers.
- **Licensed installation & surge protection:** For 3kVA–6kVA hybrid systems, homeowners check whether the vendor provides or refers an ERB/licensed technician so warranties are not voided by bad wiring.

#### Top 5 Trust Signals (Lusaka Buyers)

1. **Convergeo escrow protection** (`You paid → Held by Convergeo → Released`)—critical on high-ticket K5,000–K65,000+ purchases where WhatsApp prepayment scams are notorious.
2. **Written local warranty terms** clearly stating battery/inverter/device warranty duration, Lusaka service centre location, and swap/repair turnaround.
3. **Full technical spec sheets & authentic hardware photos** (inverter model plate, BMS/LiFePO4 specs, panel wattage, and exact inclusions/exclusions).
4. **Verified physical showroom/warehouse in Lusaka** (e.g., East Park Mall, Kabwata, Makeni, Cairo Road, Great East Road) with option for buyer inspection on pickup or tracked delivery.
5. **Verified customer reviews & installation photos** showing completed Lusaka home/office setups running through ZESCO outages.

#### Typical Price Ranges in Zambian Kwacha (ZMW)

| Item / Sub-Category                                                                  | Typical Lusaka Price Range (ZMW) | Verification Status / Source                                                                                                                                                                           |
| ------------------------------------------------------------------------------------ | -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Portable 1000W UPS inverter + built-in 100Ah (~1.3kWh) lithium battery (Kapa Energy) | **K10,000**                      | Verified ([Freshtec Energy Zambia, Makeni](https://freshtec.co.zm/back-up-kits/373-1000w-ups-inverter-with-100ah-kapa.html))                                                                           |
| 3.6kW/24V hybrid inverter (MUST)                                                     | **K5,250**                       | Verified ([Exponent Zambia](https://www.exponent.co.zm/store/power-backup/))                                                                                                                           |
| 5kW/48V inverter (Luxpower to Deye hybrid)                                           | **K11,500 – K27,500**            | Verified ([Exponent Zambia](https://www.exponent.co.zm/store/power-backup/))                                                                                                                           |
| 100Ah lithium battery (25.6V MUST to 48V Dyness)                                     | **K13,500 – K19,500**            | Verified ([Exponent Zambia](https://www.exponent.co.zm/store/power-backup/))                                                                                                                           |
| 5kW Hybrid inverter + 4.8kWh lithium battery combo (Solis S5 + Pylontech UP5000)     | **K39,300 – K39,500**            | Verified ([LAES Online Store](https://shop.laeszambia.com/product/solis-s5-5k-hybrid-with-1-x-pylontech-up5000/))                                                                                      |
| 5kW–6kVA complete solar kit (inverter + 5kWh lithium + 6–8 panels, excl. install)    | **K43,239 – K65,806**            | Verified ([EcoHive Energy, Kabwata](https://ecohiveenergy.com/product/deye-6kva-5kwh-solar-combo/); [Elleyhill Power, East Park Mall](https://elleyhillzm.com/products/5kw-standard-home-comfort-kit)) |
| Mini DC UPS (Wi-Fi router / fiber ONT backup)                                        | **K450 – K1,200**                | `(unverified local estimate)`                                                                                                                                                                          |
| Budget to mid-range Android smartphone (Tecno/Infinix/Samsung A-series)              | **K2,200 – K8,500**              | `(unverified local estimate)`                                                                                                                                                                          |
| Refurbished / new business laptop (Core i5/i7)                                       | **K5,500 – K22,000**             | `(unverified local estimate)`                                                                                                                                                                          |

#### Common Payment Habits

- **Prepaid Mobile Money & Bank Transfer:** Almost all solar kits, phones, and laptops exceed Convergeo's **≤K500 COD cap**, so buyers pay upfront via Mobile Money (often split across wallets if hitting daily wallet limits) or bank transfer/card through Lenco.
- **Small Accessories on COD (≤K500):** Phone cables, power banks, surge protectors, and router DC cables under K500 frequently use COD.
- **Note on Instalments:** Some Lusaka solar dealers advertise private 3-month payment plans or bank financing; on Convergeo, **do not promise BNPL** (parked pending BoZ licence). Focus on full escrow safety (`You paid → Held by Convergeo → Released`) and transparent prepaid checkout.

---

### 1.3 Wholesale (FMCG & B2B)

#### What Lusaka Customers Check Before Buying

- **Landed unit cost & MOQ tiers:** Tuckshop/kantemba owners, mini-marts, restaurants, and lodges calculate exact per-unit margin after delivery cost (e.g., per-case price on cooking oil, sugar, mealie meal, beverages, toiletries, cleaning supplies) and check tiered discounts for 5+, 10+, or 50+ cases.
- **Expiry dates & batch freshness:** Retailers inspect manufacturing and best-before dates closely—no buyer wants short-dated stock dumped on them.
- **Invoices & TPIN:** Registered mini-marts, caterers and corporate buyers want proper invoices for tax compliance. Convergeo issues a payment receipt and shows the vendor's TPIN as provided by the seller; ZRA Smart Invoice is not live. Confirm tax wording with ZRA before quoting it.
- **Consistent stock & same-day dispatch:** Running out of fast-moving lines (sugar, cooking oil, drinks, detergents) costs daily foot traffic; buyers verify real warehouse stock and reliable Lusaka delivery (or fast bay pickup at Chinika, Light Industrial Area, Soweto, or Kamwala).
- **Damaged-case / short-delivery resolution:** Wholesale buyers check how crushed cartons, leaking bottles, or missing cases are credited on delivery.

#### Top 5 Trust Signals (Lusaka Buyers)

1. **Clear tier-pricing tables** showing exact unit and carton prices at each MOQ (vendor-set tier prices with a minimum order quantity, shown on the product page when the wholesale buyer page is switched on).
2. **Convergeo escrow protection** (`You paid → Held by Convergeo → Released`) so kantemba and mini-mart owners outside central Lusaka can order without sending cash blindly to unknown brokers.
3. **Verified supplier profile** (registered company name, TPIN, physical Lusaka warehouse/depot).
4. **Visible best-before / batch freshness guarantee** (e.g., minimum 6+ months shelf life on dry FMCG).
5. **Predictable dispatch windows & itemized delivery notes** for quick count-and-sign handoff at the shop door.

#### Typical Price Ranges in Zambian Kwacha (ZMW)

| Item / Sub-Category (Wholesale Cases/Bulk)          | Typical Lusaka Price Range (ZMW) | Verification Status / Source  |
| --------------------------------------------------- | -------------------------------- | ----------------------------- |
| Cooking oil (case of 12 × 750ml or 6 × 2L)          | **K450 – K950** per case         | `(unverified local estimate)` |
| Carbonated soft drinks / bottled water (case of 24) | **K110 – K280** per case         | `(unverified local estimate)` |
| Laundry soap / washing powder carton (bulk pack)    | **K280 – K650** per carton       | `(unverified local estimate)` |
| Sugar (bale of 10 × 2kg)                            | **K450 – K750** per bale         | `(unverified local estimate)` |
| Toilet paper (bale of 48 rolls)                     | **K220 – K420** per bale         | `(unverified local estimate)` |
| Typical mini-mart / restaurant replenishment order  | **K2,500 – K25,000+** per order  | `(unverified local estimate)` |

#### Common Payment Habits

- **Mobile Money (Airtel Money / MTN Mobile Money):** Heavily used by kantemba owners, small salons, and caterers for K500–K10,000 restock orders.
- **Bank Transfer / EFT & Card (via Lenco):** Preferred by registered mini-marts, lodges, schools, and offices for larger orders (K10,000+) to keep clean accounting trails.
- **Cash at Depot / Limited COD:** Traditional cash-and-carry dominates Soweto/Kamwala, but Convergeo's **≤K500 COD cap** means virtually all wholesale orders run prepaid through Convergeo escrow—which eliminates cash-in-transit theft risk for both buyer and driver.

---

### 1.4 Events

#### What Lusaka Customers Check Before Buying

- **Event legitimacy & organiser identity:** With frequent fake event flyers and last-minute venue/artist cancellations on social media, buyers verify that the venue (e.g., R&G Arena, Lusaka Showgrounds, The Music Club at East Park, Mulungushi Conference Centre, Ciêla) and headliners are genuinely booked.
- **Total ticket price & tier perks:** Exact difference between Early Bird, Regular, VIP, and Table packages (e.g., seating, fast-track entry, VIP toilets, bar access, or drinks included) and whether hidden booking fees inflate checkout.
- **Instant ticket delivery & smooth gate entry:** Buyers want an immediate QR ticket (email or in the app)—not waiting hours for a promoter to manually confirm a Mobile Money screenshot.
- **Refund protection if cancelled or postponed:** Buyers hesitate to buy early-bird tickets weeks ahead unless they trust they will get their money back if the event flops or is cancelled.
- **Event logistics:** Start/gate-open times, age restrictions (e.g., 18+ ID check), parking/security, and payment methods accepted inside the venue.

#### Top 5 Trust Signals (Lusaka Buyers)

1. **Convergeo post-event escrow guarantee** (`You paid → Held by Convergeo → Released` after the event)—eliminates buyer fear of paying for a cancelled or fake show.
2. **Instant official QR ticket** (in the app and by email) right after Mobile Money or card confirmation.
3. **Verified organiser profile & confirmed venue details** (full street address, gate open/close times, age rules, and clear refund/postponement terms).
4. **Transparent ZMW checkout** showing ticket face value plus the Lenco payment fee upfront, with no surprise USD FX conversion.
5. **Clear tier breakdown & remaining ticket count** (Early Bird vs Regular vs VIP vs Group Tables) to drive legitimate urgency.

#### Typical Price Ranges in Zambian Kwacha (ZMW)

| Event Type / Tier                                                        | Typical Lusaka Price Range (ZMW)                                                                 | Verification Status / Source                                                                                                        |
| ------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------- |
| Comedy / live music club night (e.g., The Music Club, East Park Mall)    | **K85** single seat; **K120** executive; **K200** Golden Circle; **K440 – K1,200** tables of 4–6 | Verified ([Quicket Zambia — Laugh Lusaka](https://www.quicket.co.zm/events/182868-laugh-lusaka-a-comedy-special-featuring-q-dube/)) |
| Major outdoor festival / concert (e.g., R&G Oktoberfest 2026, R&G Arena) | **K150** Regular pre-sale (**K200** gate); **K500** VIP pre-sale (**K700** gate)                 | Verified ([R&G Oktoberfest 2026](https://www.rgoktoberfest.com/tickets))                                                            |
| Lusaka music festival entry (e.g., Lusaka Showgrounds)                   | **From K150**                                                                                    | Verified ([Evntry Zambia](https://event.co.zm/))                                                                                    |
| Networking mixer / masterclass / workshop                                | **K150 – K600**                                                                                  | `(unverified local estimate)`                                                                                                       |
| Business conference / summit (e.g., Mulungushi Conference Centre)        | **K500 – K3,500**                                                                                | `(unverified local estimate)`                                                                                                       |
| VVIP / corporate hospitality table (6–10 guests)                         | **K3,000 – K15,000+**                                                                            | `(unverified local estimate)`                                                                                                       |

#### Common Payment Habits

- **Mobile Money (Airtel Money, MTN Mobile Money; Zamtel is not offered in the pilot):** Overwhelmingly the #1 digital ticket payment method in Lusaka, especially for buyers under 35.
- **Physical cash / Shoprite Computicket / Gate Cash:** Still huge for last-minute buyers who distrust unknown websites or decide on Saturday afternoon to attend.
- **Visa / Mastercard:** Used by corporate conference attendees, diaspora visitors, and VIP table buyers. (Tickets on Convergeo are strictly prepaid—never COD—with funds held in escrow until after the event.)

---

### 1.5 Beauty Services (Salons, Barbers, Spas, Makeup & Braiding)

#### What Lusaka Customers Check Before Buying

- **Real portfolio photos (no stolen Pinterest/Instagram pics):** Clients inspect actual before-and-after photos of knotless braids, wig installs, fades, acrylic nails, or bridal makeup done by _that specific stylist_—especially neatness of parting, hairline melt, and finishing.
- **All-inclusive vs bring-your-own pricing:** In Lusaka braiding salons, buyers immediately check whether the listed price is _"wigs inclusive"_ (braiding hair/extensions included) or labour-only, and whether hair wash, blow-dry, or takedown costs extra.
- **Chair wait time & true duration:** Clients want to know if a 10:00 booking means sitting in the chair at 10:00 or waiting two hours while the stylist finishes walk-ins.
- **Hygiene, ventilation & load-shedding readiness:** Cleanliness of clippers/combs/pedicure basins, availability of backup power (for dryers, clippers, steamers, and lighting during ZESCO outages), and water supply.
- **Exact location, parking & home-call transport fees:** Whether the salon is inside a mall/complex (East Park, Libala Mall, Mass Media, Rhodes Park, Ibex Hill) or market (Kabwata Market), and the exact call-out fee for home visits.

#### Top 5 Trust Signals (Lusaka Buyers)

1. **Verified real-work gallery & tagged stylist reviews** showing consistent quality, punctuality, and hygiene ratings.
2. **Convergeo 100% upfront service escrow** (`You paid → Held by Convergeo → Released` upon completion)—reassures clients that they will not lose their money if a stylist ghosts or cancels, while guaranteeing the salon gets paid when the job is done.
3. **Itemized service menu with explicit inclusions & duration** (e.g., _"Knotless Braids — Bum Length, Hair Included, 4h 30m"_).
4. **Clear cancellation, late-arrival & reschedule rules** displayed before checkout (e.g., cut-off hours for free reschedule).
5. **Clear booking confirmation** (in the app and by email) with salon address and booking reference. Automatic reminders are a later feature.

#### Typical Price Ranges in Zambian Kwacha (ZMW)

| Service Sub-Category                                     | Typical Lusaka Price Range (ZMW)                   | Verification Status / Source                                                                                                                                                                                                                                           |
| -------------------------------------------------------- | -------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Cornrows / styling braids / braid takedown               | **K100 – K180**                                    | Verified ([Fresha Lusaka](https://www.fresha.com/lp/en/tt/hair-braiding/in/zm-lusaka))                                                                                                                                                                                 |
| Natural hair twists / blow-dry                           | **K120 – K250**                                    | Verified ([NK Hair Care, Kabwata](https://www.salons10.com/ZM/Lusaka/111202502046522/NK-Hair-Care); [Fresha Lusaka](https://www.fresha.com/lp/en/tt/hair-braiding/in/zm-lusaka))                                                                                       |
| Knotless / boho / goddess braids (market to mall salons) | **K200 – K450** (hair-inclusive options K250–K450) | Verified ([NK Hair Care](https://www.salons10.com/ZM/Lusaka/111202502046522/NK-Hair-Care); [L&M Beauty Parlor](https://www.salons10.org/ZM/Lusaka/106613067448745/L-and-m-beauty-parlor); [Fresha Lusaka](https://www.fresha.com/lp/en/tt/hair-braiding/in/zm-lusaka)) |
| Spanish curls / micro locs / sisterlocs retie            | **K350 – K750**                                    | Verified ([NK Hair Care](https://www.salons10.com/ZM/Lusaka/111202502046522/NK-Hair-Care); [L&M Beauty Parlor](https://www.salons10.org/ZM/Lusaka/106613067448745/L-and-m-beauty-parlor))                                                                              |
| Basic pedicure / acrylic nail extensions                 | **K300 – K450**                                    | Verified ([Transformation Beauty Studio, Libala Mall via Fresha](https://www.fresha.com/lp/en/tt/hair-braiding/in/zm-lusaka))                                                                                                                                          |
| Scalp & hair health treatment                            | **K500**                                           | Verified ([Enrich By Naseema, Rhodes Park via Fresha](https://www.fresha.com/lp/en/tt/hair-braiding/in/zm-lusaka))                                                                                                                                                     |
| Microshading / Ombre brows                               | **From K1,500**                                    | Verified ([Enrich By Naseema via Fresha](https://www.fresha.com/lp/en/tt/hair-braiding/in/zm-lusaka))                                                                                                                                                                  |
| Men's fade / beard trim (barbershop, compound to mall)   | **K50 – K250**                                     | `(unverified local estimate)`                                                                                                                                                                                                                                          |
| Soft glam / bridal makeup (MUA)                          | **K350 – K2,500+**                                 | `(unverified local estimate)`                                                                                                                                                                                                                                          |
| Full-body spa massage (60 min)                           | **K450 – K1,200**                                  | `(unverified local estimate)`                                                                                                                                                                                                                                          |

#### Common Payment Habits

- **Mobile Money (Airtel Money / MTN Mobile Money):** Widely used today for informal WhatsApp booking deposits (typically K50–K150 `(unverified local estimate)`) and full walk-out payments.
- **Cash:** Still common at neighborhood barbershops and market salons for walk-in clients.
- **Convergeo Model Shift:** On Convergeo, beauty bookings are **100% upfront in escrow** (Mobile Money or card via Lenco) and released to the vendor upon completion—eliminating the awkward "send deposit screenshot on WhatsApp, pay balance later" friction while protecting both sides.

---

## Section 2: Events — How Lusaka Organisers Sell Tickets Today & How to Win Them

### 2.1 Current Lusaka Ticketing Landscape

Lusaka event organisers rarely rely on a single channel. Most run a patchwork of 2–4 channels simultaneously:

1. **Shoprite Computicket (in-store) + Online Partners (e.g., Tessera):** The default for large festivals and concerts (such as R&G Oktoberfest at R&G Arena) because walk-in shoppers trust paying cash or card at a Shoprite Money Market counter.
2. **Quicket Zambia (`quicket.co.zm`):** Well-established for comedy nights, mid-sized concerts, corporate conferences, and lifestyle events (e.g., shows at The Music Club, East Park Mall). Offers online checkout and WhatsApp booking assistance.
3. **Local Zambian Digital Platforms (`TicketHUB ZM`, `Evntry`, `Webtickets Zambia`):** Growing adoption among younger promoters and mid-tier event hosts who want native MTN/Airtel/Zamtel Mobile Money checkout and WhatsApp QR ticket delivery.
4. **Manual WhatsApp + Mobile Money Lists:** Extremely common for brunches, club nights, workshops, church events, and pop-ups. Buyers send Airtel/MTN Mobile Money to a promoter's personal line, forward a screenshot on WhatsApp, and get added to an Excel sheet or printed guest list at the gate.
5. **Physical Hard-Copy Tickets & Gate Cash:** Printed tickets distributed through malls, radio stations, salons, or campus ambassadors, plus heavy walk-up cash sales at the gate (often priced K50–K200 higher than pre-sale).

### 2.2 Published Fees & Payout Terms Comparison

| Platform / Channel                         | Published Fees                                                                                                                                                                                                 | Payout / Settlement Terms                                                          | Source / Verification                                                                                                                                                                                                 |
| ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Quicket Zambia** (`quicket.co.zm`)       | **7% commission** (organiser) + **K5/ticket booking fee** (buyer); free events free _(Zambia brochure; SA standard is 2.4% comm + 2.5% processing + R7.50, and Quicket notes rates vary by country/agreement)_ | Deducted from event proceeds before payout; exact Zambia payout lag `(unverified)` | Verified ([Quicket Zambia Brochure](https://blog.quicket.com/wp-content/uploads/2020/02/Experience-Awesome-Quicket-Zambia.pdf); [Quicket Help](https://help.quicket.com/portal/en/kb/articles/how-quicket-fees-work)) |
| **TicketHUB ZM** (`tickethubzm.com`)       | **ZMW 2.00/ticket** platform fee + Flutterwave processing: **5.0% Mobile Money**, **3.5% local card**, **4.8% intl card**, **ZMW 4.00 local bank transfer**                                                    | Exact payout timeline `(unverified)`                                               | Verified ([TicketHUB ZM Pricing](https://tickethubzm.com/en/page/pricing-and-fees))                                                                                                                                   |
| **Evntry** (`event.co.zm`)                 | **6% platform commission** (organiser) + **K8 or 3% service fee** (whichever is higher, buyer) + processing (**2.5% Mobile Money**, **5% Visa/Mastercard**)                                                    | Escrow until event completes; **7–14 day settlement**                              | Verified ([Evntry Zambia](https://event.co.zm/))                                                                                                                                                                      |
| **Computicket (Shoprite) / Tessera**       | Not publicly published online `(unverified)`                                                                                                                                                                   | Typically post-event bank settlement `(unverified)`                                | Active channel verified ([R&G Oktoberfest](https://www.rgoktoberfest.com/tickets))                                                                                                                                    |
| **Webtickets Zambia** (`webtickets.co.zm`) | Not publicly published online `(unverified)`                                                                                                                                                                   | `(unverified)`                                                                     | Active channel verified ([Webtickets ZM](https://webtickets.co.zm/v2/))                                                                                                                                               |
| **Manual WhatsApp + Mobile Money**         | Zero platform fee, but high hidden loss (fraud, staff reconciliation hours, Mobile Money cash-out fees)                                                                                                        | Instant to promoter's personal wallet (zero buyer protection)                      | Local market norm `(unverified)`                                                                                                                                                                                      |
| **Convergeo** (`vergeo5.com`)              | Customer pays Lenco payment fee; Convergeo earns transparent commission/service fee; **K8.50 flat payout transfer fee** (min **K300** payout)                                                                  | **Held in escrow until after the event**, then released in ZMW                     | Convergeo Ground Truth                                                                                                                                                                                                |

### 2.3 Real Organiser Pain Points in Lusaka

1. **Fake Mobile Money screenshots & duplicated PDFs:** On manual WhatsApp sales, scammers edit Airtel/MTN SMS confirmations or forward one PDF ticket to five friends. Gate staff cannot tell who scanned first.
2. **Gate bottlenecks & poor venue mobile data:** At crowded venues (Showgrounds, R&G Arena, outdoor arenas), congested 4G networks freeze cloud-only scanning apps, causing angry queues and forcing bouncers to wave people through unchecked.
3. **Promoter & gate-cash leakage:** Physical ticket books and cash boxes at the gate routinely lose 10–25% `(unverified local estimate)` to unrecorded cash entries, friendly favours, or missing stubs.
4. **Slow settlements & painful FX/international card fees:** Foreign platforms (Eventbrite) price or settle in USD/EUR with weak local Mobile Money support; even local platforms like Evntry quote 7–14 day post-event settlements.
5. **Low early-bird conversion due to buyer distrust:** Lusaka audiences wait until the final 48 hours—or pay at the gate—because they have been burned by postponed concerts where promoters spent the ticket cash and could not refund buyers.

### 2.4 What Would Make Lusaka Organisers Switch to Convergeo

To win Lusaka organisers away from manual WhatsApp lists and legacy ticketing, Convergeo must lead with five concrete levers grounded in our actual stack:

1. **Dynamic, single-use QR tickets:** Every paid Mobile Money or card order issues a unique rotating QR code in the buyer's account, which helps against screenshot fraud and manual reconciliation. (WhatsApp delivery is not on in the pilot.)
2. **Gate check-in:** Staff scan the QR at the door. There is **no offline scanner yet**; gate phones need a data connection, so organisers should plan for venue signal.
3. **Escrow Trust Badge that lifts Early-Bird sales:** Framing Convergeo's post-event escrow (`You paid → Held by Convergeo → Released` after the event) as a _conversion weapon_ for organisers: buyers actually buy Early Bird tickets 3 weeks early when they see Convergeo guarantees refunds if the event is cancelled.
4. **Clean, fast ZMW post-event payouts (K300 min, K8.50 flat fee):** Beat the 7–14 day payout lag with a predictable post-event release directly to the organiser's ZMW account/wallet once event completion is confirmed, with zero USD conversion headaches and customer-paid Lenco fees.
5. **Honest handling of upfront organiser cash-flow needs (without breaking buyer protection):** Many organisers ask for ticket money early to pay sound/venue deposits. Convergeo must **never break post-event escrow protection**. Instead, win them by: (a) showing ticket sales by tier from the organiser's sales view (not a polished sponsor dashboard yet), (b) encouraging organisers to cover venue deposits via sponsors/VIP table commitments while using Convergeo for clean general/VIP ticketing, and (c) guaranteeing rapid post-event payout release immediately after the show concludes.

---

## Section 3: Beauty Services — Lusaka Booking Norms & Salon App Requirements

### 3.1 Lusaka Booking Norms

#### Deposits vs. Convergeo's 100% Upfront Escrow

- **How Lusaka salons work today:** Mid-to-upscale salons, nail techs, and MUAs ask for a **K50–K150** `(unverified local estimate)` Mobile Money deposit via WhatsApp to lock a slot, with the balance paid in cash or Mobile Money after the service. Market salons (e.g., Kabwata Market) often take walk-ins or zero-deposit WhatsApp bookings.
- **Why the status quo breaks:** Clients still distrust sending deposits to unknown personal Mobile Money numbers (fear of being blocked or waiting 3 hours despite booking). Meanwhile, stylists who take zero-deposit bookings lose half their Saturday income when a 4-hour knotless-braids client ghosts.
- **How Convergeo solves both sides:** Convergeo collects **100% upfront into escrow** (`You paid → Held by Convergeo → Released` on service completion). The stylist knows the client is 100% committed and the full payment is already secured; the client knows Convergeo holds the money safely until they actually get their hair/nails/makeup done.

#### No-Shows, Late Arrivals & "Chair Waiting Time"

- **Client side:** Lusaka traffic (Great East Road, Kafue Road, Kabulonga/Ibex peak hours) makes 15–30 minute delays common. Established studios already publish explicit late/cancellation fees—for example, Transformation Beauty Studio at Libala Mall lists a **K50 late & cancellation fee** (verified via [Fresha Lusaka](https://www.fresha.com/lp/en/tt/hair-braiding/in/zm-lusaka)).
- **Salon side:** A major Lusaka pain point is _double-booking_—a client books 11:00, arrives on time, and sits until 13:30 because the stylist squeezed in a walk-in or underestimated a 5-hour braiding job.
- **Pilot policy standard:** Set a clear grace period (e.g., 15–20 minutes), a transparent free-reschedule window (e.g., ≥12–24 hours before appointment), and, later, 24-hour reminders (`booking_reminder_24h`, once WhatsApp is switched on) to cut accidental no-shows.

#### Home Visits / Mobile Stylists

- **Strong demand:** Busy professionals, brides, new mothers, and clients in Woodlands, Kabulonga, Ibex Hill, Roma, and Chalala frequently book mobile braiders, barbers, nail techs, and MUAs.
- **Transport / call-out fees:** Priced separately by Lusaka zone (typically **K80–K250** `(unverified local estimate)` depending on distance and whether the stylist carries heavy equipment like a ring light, massage table, or hair steamer).
- **Safety & load-shedding checks:** Mobile stylists need verified client phone numbers, exact estate/street pins, and upfront confirmation of whether the home has backup power (inverter/solar) and running water during ZESCO load-shedding hours.

### 3.2 What a Lusaka Salon, Barber, or Spa Actually Needs from Convergeo's App

1. **Per-staff / per-chair calendar (NOT built; slot calendar is not switched on):** Salon owners have 2–8 stylists who work at different speeds and want slot blocking so walk-ins and online bookings do not collide. Today a service is booked through a request and the vendor confirms; do not promise a slot calendar.
2. **Service Duration + Transparent Add-Ons:** Structured menus supporting base service + optional add-ons that change both price and duration (e.g., _+Braiding hair included (+K100)_, _+Wash & blow-dry (+K80, +45m)_, _+Braid takedown (+K100, +1h)_, _+Home-visit zone transport fee_).
3. **100% Upfront Mobile Money Escrow + Clear Cancel/Reschedule Rules:** Instant Lenco Mobile Money checkout, automatic escrow hold, and one-tap _"Mark Service Completed"_ confirmation by client/vendor to release funds cleanly.
4. **Automatic notifications (WhatsApp not on yet):** booking request and confirmation by email and in-app for now; WhatsApp reminders come later.
5. **Retail product upsell at checkout (idea, not built):** Salons earn high margins selling braiding hair, edge control, wig glue, beard oil, and shampoos; letting clients add retail products into the same booking basket boosts average order value.
6. **Stylist View vs. Owner Payout View:** Stylists only see their daily schedule, client name, service, and add-ons; owners see total revenue, escrow balance, commission split, and can withdraw ZMW payouts from **K300+** for a flat **K8.50** transfer fee.

---

## Section 4: English WhatsApp Utility Template Drafts (Meta Cloud API / D35) — DRAFTS, NOT SUBMITTED, WhatsApp not live for customers

> **Compliance Summary:** All 6 templates below are designed strictly for Meta's **UTILITY** category on the **official Meta WhatsApp Business Cloud API** (never WAHA). They contain zero marketing/promotional language, zero emojis, sequential `{{1}}..{{n}}` variables, brand name **"Convergeo"**, **"Mobile Money"** terminology (never informal abbreviations), and are strictly **under 300 characters** each.

---

### Template 1: `booking_request_received`

- **Category:** `UTILITY` | **Language:** `en`

```text
Hi {{1}}, Convergeo received your booking request for {{2}} with {{3}} on {{4}} at {{5}}. Your Mobile Money payment of {{6}} is held by Convergeo until the service is completed. Ref: {{7}}.
```

| Placeholder | Field                | Example Value            |
| ----------- | -------------------- | ------------------------ |
| `{{1}}`     | Customer first name  | Chanda                   |
| `{{2}}`     | Service name         | Knotless Braids (Medium) |
| `{{3}}`     | Vendor / salon name  | Enrich By Naseema        |
| `{{4}}`     | Appointment date     | Sat 26 Dec 2026          |
| `{{5}}`     | Appointment time     | 10:00 CAT                |
| `{{6}}`     | Formatted ZMW amount | K350.00                  |
| `{{7}}`     | Booking reference ID | CVG-BK-4821              |

---

### Template 2: `booking_confirmed`

- **Category:** `UTILITY` | **Language:** `en`

```text
Hi {{1}}, your Convergeo booking for {{2}} with {{3}} is confirmed for {{4}} at {{5}}. Location: {{6}}. Your {{7}} Mobile Money payment remains held by Convergeo until completion. Ref: {{8}}.
```

| Placeholder | Field                            | Example Value            |
| ----------- | -------------------------------- | ------------------------ |
| `{{1}}`     | Customer first name              | Chanda                   |
| `{{2}}`     | Service name                     | Knotless Braids (Medium) |
| `{{3}}`     | Vendor / salon name              | Enrich By Naseema        |
| `{{4}}`     | Appointment date                 | Sat 26 Dec 2026          |
| `{{5}}`     | Appointment time                 | 10:00 CAT                |
| `{{6}}`     | Salon address or home-visit area | Rhodes Park, Lusaka      |
| `{{7}}`     | Formatted ZMW amount             | K350.00                  |
| `{{8}}`     | Booking reference ID             | CVG-BK-4821              |

---

### Template 3: `booking_reminder_24h`

- **Category:** `UTILITY` | **Language:** `en`

```text
Reminder from Convergeo: Hi {{1}}, your {{2}} appointment with {{3}} is tomorrow, {{4}} at {{5}}, at {{6}}. To reschedule or view booking details, check ref {{7}} on vergeo5.com.
```

| Placeholder | Field                | Example Value            |
| ----------- | -------------------- | ------------------------ |
| `{{1}}`     | Customer first name  | Chanda                   |
| `{{2}}`     | Service name         | Knotless Braids (Medium) |
| `{{3}}`     | Vendor / salon name  | Enrich By Naseema        |
| `{{4}}`     | Appointment date     | Sat 26 Dec 2026          |
| `{{5}}`     | Appointment time     | 10:00 CAT                |
| `{{6}}`     | Location             | Rhodes Park, Lusaka      |
| `{{7}}`     | Booking reference ID | CVG-BK-4821              |

---

### Template 4: `ticket_issued`

- **Category:** `UTILITY` | **Language:** `en`

```text
Hi {{1}}, your Convergeo ticket for {{2}} on {{3}} at {{4}} is ready. Ticket ID: {{5}} ({{6}}). Your {{7}} Mobile Money payment is held by Convergeo until after the event. Present your QR code at entry.
```

| Placeholder | Field                   | Example Value                  |
| ----------- | ----------------------- | ------------------------------ |
| `{{1}}`     | Attendee first name     | Mutale                         |
| `{{2}}`     | Event title             | Lusaka Afro-Jazz Night         |
| `{{3}}`     | Event date & start time | Sat 16 Jan 2027, 19:00 CAT     |
| `{{4}}`     | Venue name              | The Music Club, East Park Mall |
| `{{5}}`     | Ticket code / ID        | CVG-TK-9042                    |
| `{{6}}`     | Ticket tier & quantity  | 1x Regular                     |
| `{{7}}`     | Formatted ZMW amount    | K150.00                        |

---

### Template 5: `event_reminder`

- **Category:** `UTILITY` | **Language:** `en`

```text
Reminder from Convergeo: Hi {{1}}, {{2}} starts on {{3}} at {{4}} at {{5}}. Gates open at {{6}}. Please have your Convergeo QR ticket ({{7}}) ready on your phone for scanning at entry.
```

| Placeholder | Field               | Example Value                  |
| ----------- | ------------------- | ------------------------------ |
| `{{1}}`     | Attendee first name | Mutale                         |
| `{{2}}`     | Event title         | Lusaka Afro-Jazz Night         |
| `{{3}}`     | Event date          | Sat 16 Jan 2027                |
| `{{4}}`     | Start time          | 19:00 CAT                      |
| `{{5}}`     | Venue name          | The Music Club, East Park Mall |
| `{{6}}`     | Gate opening time   | 18:00 CAT                      |
| `{{7}}`     | Ticket code / ID    | CVG-TK-9042                    |

---

### Template 6: `event_changed_cancelled`

- **Category:** `UTILITY` | **Language:** `en`

```text
Convergeo event update: Hi {{1}}, {{2}} scheduled for {{3}} has been {{4}}. New details: {{5}}. If cancelled, your {{6}} Mobile Money payment held by Convergeo will be refunded. Ticket ID: {{7}}.
```

| Placeholder | Field                                               | Example Value                              |
| ----------- | --------------------------------------------------- | ------------------------------------------ |
| `{{1}}`     | Attendee first name                                 | Mutale                                     |
| `{{2}}`     | Event title                                         | Lusaka Afro-Jazz Night                     |
| `{{3}}`     | Original date/time                                  | Sat 16 Jan 2027, 19:00 CAT                 |
| `{{4}}`     | Status (`rescheduled`, `relocated`, or `cancelled`) | rescheduled                                |
| `{{5}}`     | Updated date/venue or refund notice                 | Sat 23 Jan 2027, 19:00 CAT, East Park Mall |
| `{{6}}`     | Formatted ZMW amount                                | K150.00                                    |
| `{{7}}`     | Ticket code / ID                                    | CVG-TK-9042                                |

---

## Section 5: In-Person Shop-Visit Vendor Recruitment Scripts (10 Lines Each)

> **Usage Rule:** Strictly for human field reps conducting face-to-face shop, office, salon, or venue visits in Lusaka. Never paste into automated outreach tools.

---

### 5.1 Stationery / School Supplies (Shop Visit Script)

- **Line 1:** Good morning, boss — my name is [Rep Name] from Convergeo (`vergeo5.com`), a Zambian online marketplace launching our Lusaka pilot right here with trusted local shops.
- **Line 2:** I noticed you carry a strong range of school books and office stationery — how do parents and offices normally order from you before schools open?
- **Line 3:** Many shop owners we speak to along Cairo Road and Kamwala say they get endless WhatsApp messages asking for prices, and then half the buyers disappear without paying.
- **Line 4:** On Convergeo, buyers see your exact prices and packs upfront, pay with Mobile Money or card, and Convergeo holds the funds in escrow until the order is delivered.
- **Line 5:** For smaller orders up to K500, Cash on Delivery is also available, while unpaid prepaid orders are cancelled automatically so your stock is not locked up.
- **Line 6:** The customer pays the Lenco payment fee and delivery is charged separately, so your margins stay clear and predictable.
- **Line 7:** Once orders are completed, you can withdraw your money anytime from K300 upwards for just a flat K8.50 transfer fee — no monthly listing rent.
- **Line 8:** If you worry about not having time to upload products, our Lusaka pilot team photographs and lists your first 10 best-selling items or school bundles for you right here.
- **Line 9:** Parents trust buying full booklists online when they see a real Lusaka shop backed by Convergeo escrow, which brings you new customers outside walk-in foot traffic.
- **Line 10:** Can we spend 10 minutes right now taking photos of your top 5 school packs and setting up your Convergeo store so you are live before the next rush?

---

### 5.2 Electronics + Solar / Backup Power (Shop Visit Script)

- **Line 1:** Good afternoon — I am [Rep Name] from Convergeo (`vergeo5.com`), a Zambian marketplace running our Lusaka pilot for verified electronics and solar backup suppliers.
- **Line 2:** With ZESCO load-shedding, everyone in Lusaka is searching online for inverters, lithium batteries, and backup kits, but buyers are terrified of paying scammers on Facebook and WhatsApp.
- **Line 3:** Even when you are a genuine Lusaka dealer with real warranties, you probably spend hours convincing online enquiries that your shop is legitimate before they will pay.
- **Line 4:** Convergeo solves that trust gap with built-in escrow: the buyer pays upfront via Mobile Money or card, Convergeo holds the money safely, and we release it to you once the item is handed over.
- **Line 5:** Because Cash on Delivery on Convergeo is strictly capped at K500, all your high-value inverters, solar combos, phones, and laptops are 100% prepaid before dispatch — zero wasted trips.
- **Line 6:** Unpaid prepaid orders are cancelled automatically so your serial-numbered stock is not tied up by window shoppers, and the buyer covers the Lenco payment fee plus separate delivery.
- **Line 7:** When the buyer confirms receipt, your payout unlocks with a K300 minimum threshold and a flat K8.50 transfer fee straight to your account.
- **Line 8:** We also highlight your physical Lusaka showroom, exact LiFePO4/inverter specs, and local warranty terms right on the listing so serious buyers choose you over grey-market sellers.
- **Line 9:** We are onboarding a small group of verified Lusaka solar and electronics dealers first, and our team will upload your top kits for you at zero setup cost.
- **Line 10:** Let us pick 5 of your fastest-moving inverters or backup combos right now, grab the specs and prices, and get your verified store live today.

---

### 5.3 Wholesale — FMCG & B2B (Shop Visit Script)

> **Contingent script. Do not use until the wholesale buyer page is live.** Today the public catalogue and product pages exclude wholesale listings for every caller, so buyers cannot yet browse or buy tier-priced supplies. The buyer page (browse supplies, tier price and minimum quantity, existing checkout, behind a flag) is being built under #1784. Until it ships and its flag is on, reps may only collect price lists and say wholesale listing is coming; they must not promise that buyers can already view or order.

- **Line 1:** Good morning, sir/madam — I am [Rep Name] from Convergeo (`vergeo5.com`), a Zambian marketplace onboarding Lusaka wholesale distributors for our B2B pilot.
- **Line 2:** Right now, kantemba owners, mini-marts, and caterers across Lusaka spend half their morning travelling into town with cash just to check case prices and restock.
- **Line 3:** **[Once the wholesale buyer page is live]** On Convergeo, your wholesale buyers will be able to view your carton and bale prices from their shop, order in bulk, and pay upfront via Mobile Money or card through Lenco.
- **Line 4:** You set tier prices and a minimum quantity per product, so you can reward buyers who order 5, 10, or 50 cases without renegotiating every WhatsApp order. Our commission on Supplies is 3%, taken from you, not added to the buyer.
- **Line 5:** Because Cash on Delivery is capped at K500, wholesale orders are prepaid into Convergeo escrow — the money is already secured before your team pulls a single carton from the warehouse.
- **Line 6:** Delivery is charged separately and the customer covers the Lenco payment fee, while unpaid orders are cancelled automatically so your inventory stays accurate.
- **Line 7:** Once the buyer receives and signs off the delivery, funds are released to your balance, and you withdraw from K300 upwards for a flat K8.50 transfer fee.
- **Line 8:** For your registered corporate and mini-mart clients, we also show your verified business profile on your storefront.
- **Line 9:** You do not need to touch a computer to start — just share your current wholesale price list and our pilot team will format and upload your top 15 SKUs with tier pricing.
- **Line 10:** May I take a photo or copy of today's price sheet right now so we can prepare your draft wholesale catalogue and show it to you before the wholesale page goes live?

---

### 5.4 Events — Organisers & Promoters (In-Person Meeting Script)

- **Line 1:** Good afternoon — thanks for making time. I am [Rep Name] from Convergeo (`vergeo5.com`), and we are launching our Lusaka events ticketing pilot for local organisers.
- **Line 2:** Most Lusaka promoters tell us their biggest headaches are fake Mobile Money screenshots on WhatsApp, slow gate queues when mobile data drops, and fans waiting until gate day to buy.
- **Line 3:** On Convergeo, fans buy Regular, VIP, or Table tickets in seconds using Airtel Money, MTN Mobile Money, or card, and receive an official QR ticket in their account and by email.
- **Line 4:** Because every QR code is unique and scannable at the gate, you stop duplicate tickets and cut out manual Excel lists and promoter cash leakage.
- **Line 5:** Ticket funds are held safely in Convergeo escrow until after your event — which sounds strict at first, until you see how much faster fans buy Early Bird tickets when they know their money is protected.
- **Line 6:** You can see tickets sold by tier, which helps when you talk to venues or sponsors.
- **Line 7:** The ticket buyer pays the Lenco payment fee, Convergeo takes a transparent commission from you (5% on event tickets, 0% on free RSVP), and after the event your ZMW payout transfers from K300 upwards for a flat K8.50 fee.
- **Line 8:** If you need to change the venue or time, ticket holders are told by email and in the app.
- **Line 9:** There is zero cost to list your next show, and our Lusaka pilot team will set up your event page and ticket tiers, and test a ticket scan with your team.
- **Line 10:** What is the date of your next Lusaka event — can we get your Early Bird tier ready on Convergeo and test a ticket scan together?

---

### 5.5 Beauty Services — Salons, Barbers, Spas & MUAs (Shop Visit Script)

- **Line 1:** Hello, good morning — I am [Rep Name] from Convergeo (`vergeo5.com`), a Zambian platform launching our Lusaka pilot for salons, barbershops, spas, and makeup artists.
- **Line 2:** Your work looks great — quick question: how many times a week does a client book a Saturday slot on WhatsApp and then simply not show up?
- **Line 3:** Most salon owners in Lusaka tell us no-shows kill their best weekend hours, and chasing Mobile Money deposits on WhatsApp takes too much time and makes new clients nervous.
- **Line 4:** With Convergeo, clients send a booking request for your service and pay 100% upfront via Mobile Money or card; you confirm the time with them, and Convergeo holds the money safely in escrow until you finish the service. (Do not promise automatic time slots or availability management; there is no slot calendar yet.)
- **Line 5:** That means zero ghosting for your stylists, and new clients feel 100% safe booking you because Convergeo protects their payment until they are done in the chair.
- **Line 6:** You can list your exact menu with durations and add-ons — like braiding hair included, wash and blow-dry, or home-visit transport fees — so there are no price arguments at the chair.
- **Line 7:** The client gets a booking confirmation by email and in the app with your exact location, so they know where to go.
- **Line 8:** The customer pays the Lenco payment fee, and once the service is completed your money releases to your Convergeo balance, ready to withdraw from K300 upwards for a flat K8.50 transfer fee.
- **Line 9:** You can even list your hair products, wigs, or oils alongside your bookings so clients buy retail items when they book.
- **Line 10:** Can we take 10 minutes right now to upload your top 5 services, prices, and best photos so we can get your salon bookable on Convergeo today?
