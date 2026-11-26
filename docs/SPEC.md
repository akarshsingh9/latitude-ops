# Latitude Ops Forms — MVP specification

Source material: Latitude's paper trip packs (LT111/F26795, LT139/F26744, LT056/F26739, LT055 FL series),
Myca exports (trucks, trailers, drivers, trip types, route budgets) and the agreed wireframes.

## 1. Roles
| Role | Where | Does |
|---|---|---|
| Ops Manager | Tablet | Starts trips, briefing, prepares petty cash, pays out, shortage, documents returned, closes trips |
| Ops Head | Web dashboard (desktop; same pages work in a phone browser) | Approves petty cash, authorises shortages, approves briefing overrides |
| Admin | Web dashboard | Users, tablets, PIN resets. Only the Admin role sees these Settings cards; the Admin role also opens the Django admin site |
| Driver | Tablet only, no account | Signs with a stylus on the Ops Manager's tablet |

Role names: **Ops Head** (approves, on the dashboard) and **Ops Manager** (works the tablet). They were called Ops manager and Ops officer before; the codes saved in the database are still `ops_manager` (Ops Head) and `ops_officer` (Ops Manager), because sign-offs are insert-only and keep the code they were signed with.

There is no cashier. The Ops Manager who prepares the voucher also pays out.

## 2. Devices and sign-in
- Tablets are registered devices (one-time enrolment code). A registered tablet stays signed in as
  "Ops desk tablet · TAB-01"; nobody logs in or out on it.
- Each sign-off shows "Signing as" (list of ops staff) + 4-digit PIN. The PIN is checked on the server.
- Each ops staff member draws a specimen signature once at setup (admin). A PIN sign-off stamps a copy of it
  on the sign-off row, so printed forms show a signature image for ops staff as well as drivers. No specimen = can't sign.
- PINs hashed with Argon2; 5 wrong attempts locks that user's PIN until an admin resets it.
- Idle tablet dims to a lock screen; any ops staff PIN unlocks it (not a login).
- Dashboard users log in normally with their own account.
- **Fleet and Settings are open to any signed-in dashboard user**, whatever their role (or none). There is no role check on viewing or editing those pages, with one exception: **deleting a Settings value is for the Ops Head and admin only** (section 3). Approvals and sign-offs also depend on role.

## 3. Master data
- **Trucks (horse):** fleet no (e.g. LT111), registration (CAM2465ZM), status. Show only fleet no + registration in pickers. Registration is not unique (Myca has duplicates); duplicates are flagged for fixing, not refused. A truck missing from the picker can be added on the tablet ("Not listed? Add ...") and starts provisional.
- **Trailers:** fleet no (LTF074 tanker, LTSxxx semi, LTLxxx link), registration, status, interlink set
  (LTSnnn pairs with LTLnnn). A trip uses one tanker or one interlink set.
- **Drivers:** name, phone(s), status. Drivers are not tied to a truck; the truck is chosen per trip.
- **Briefing document lists** (Settings > Briefing documents). Truck: white book, COF, third-party insurance,
  road tax, carriers licence, cross-border permit, toll card. Driver: PSV licence, tanker medical, dangerous goods,
  passport. The app does not store expiry dates: at the briefing the Ops Manager checks each document in person
  or with the driver and marks it Valid / Expired / N/A (section 5). Trailers have no documents for now.
- **Customers, loading terminals, offload points** (type: TAZAMA depot / private depot / retail station), **products**
  (Diesel LSD, Petrol, …). Tablet dropdowns (these, and trucks) end with "Not listed? Add …", which creates a
  *provisional* entry. Anyone on the dashboard confirms it or merges it into an existing entry (Settings > To confirm).
  A merged entry is kept, pointing at the one that replaced it; nothing is deleted.
- **Deleting a Settings value** (route, trip type, customer, terminal, offload point, product, briefing document): Delete button for the Ops Head and admin only (checked on the server). A value that trips, vouchers or merged entries still use is refused with what uses it ("used by 3 trips"); for trip types the message suggests unticking Active. Deleting an unused route also removes its cost-line versions. Briefings already started keep their own copy of the document list.
- **Trip types:** code, name, document list. Seed exactly these five (names from Myca); the admin can add more in
  Settings later. Every type lists the same 18 lines of Latitude paper sheet "Debrief: order of documents returned"
  (the same sheet is in the LT111, LT139 and LT056 packs), in this order: Latitude manifest, Latitude RCN, Loading
  weighbridge slip, Offloading weighbridge slip, Asycuda release order, ASYCUDA World (CE20), Custom levy, Carbon tax,
  CVG, EMA, Zimbabwe toll, Livingstone bridge fee, Parking ZIM, Ministry of Health (COVID-19), Ministry of Health
  (COVID-19) - Wilson Milanzi, Truck park receipt, Zambia council levy, Tolls Zambia. No document is mandatory.
  The Myca required/optional lists are not used.
- **Routes + cost lines:** route name (Myca names: DAR - ZAMBIA, LUSAKA - BEIRA, …) and its petty-cash lines:
  name, currency (USD/ZMW), default amount *or* rate × unit (per night, per km, per day), note, on-by-default yes/no.
  Lines come from Latitude's paper vouchers first; Myca's route budgets only seed routes with no paper voucher.
  A line can have a default quantity (parking: per day x 4). Every save in Settings creates a new numbered version of the
  route's lines; old versions are never changed, so a signed voucher keeps the version it was made from.
- **Loss allowance per product:** default 0.3%, editable per product.

Data-quality fixes before import: registrations "CAK 518ZM", "CAK534.ZM", "CAK530.ZM", "CAN2175",
"CAN1619", "CAN1613"; driver phones with "2600…" and the +265 number; normalise registrations to `^[A-Z]{3}\d{2,4}ZM$`.
CSV import (trucks, trailers, drivers; command line and the Import CSV button) uses our own headers: `fleet_no, registration, status` and `name, phone, status`. It fixes what it can (spaces, full stops, missing ZM; an extra 0 after 260), imports rows it cannot fix with a note so they show under "look wrong" on the Fleet page, and reports every fix and every flagged or skipped row. +265 numbers are kept and flagged.

## 4. Starting a trip
Fields: manifest number (typed), truck, trailer or interlink set, driver, route, loading terminal, customer,
offload point, product, litres ordered (typed, not pre-filled).
- Trip type = all the letters before the digits of the manifest number, matched exactly against the trip type codes
  (`^([A-Z]+)(\d+)$`): F26795 → F, FL26506 → FL (not F). Known codes: F, L, EO, FL, LV.
  Unknown prefix → refuse with "Unknown trip type 'XX'. Ask the admin to add it in Settings."
- Manifest number must be unique; show "Not used before" or link to the existing trip.

## 5. Briefing (original layout)
- One row per document with Valid / Expired / N/A buttons; truck and driver sections.
- Any item marked Expired blocks petty cash unless the Ops Head approves an override (with reason). The mark is the record: no expiry dates are stored.
- Phone number(s) for the trip; "Cargo loading/offloading SOP explained" tick.
- Sign-offs: Ops Manager (PIN) → driver (signature).
- A signed briefing is read-only; the Ops Manager can reopen it ("Edit signed form") only while the petty cash voucher
  has **not** been signed by the preparer. Once the preparer has signed (the voucher is with the Ops Head, approved or
  paid) the briefing is locked and the Edit button is replaced by a note. It opens again only when the preparer's
  signature is cancelled: the Ops Head sends the voucher back, or the Ops Manager edits the voucher (which withdraws it).
  This keeps a voucher from waiting for approval on a briefing that has since changed.

## 6. Petty cash voucher
- Lines pre-filled from the route's cost lines; optional lines start unticked. Ops Manager can edit amounts,
  add/remove lines. Rate × quantity lines (FL) take a quantity (nights, km).
- Totals per currency. Voucher number auto-generated (PCV-nnnnn).
- **Payout (how the cash is paid):**
  - USD notes = USD total rounded **down** to the nearest $100 (editable). Never more than the USD total.
  - USD balance = USD total − USD notes.
  - Rate (ZMW per USD) typed in on the day.
  - Kwacha for balance = USD balance × rate, rounded to whole kwacha.
  - Kwacha paid = ZMW lines total + kwacha for balance.
  - Driver receives: USD notes + kwacha paid.
- "Cash collected by": driver (default) or someone else (name + NRC required).
- Sign-off order: Prepared (Ops Manager PIN) → Approved (Ops Head PIN, dashboard) → Paid out
  (driver signature, then Ops Manager PIN). No budget-vs-actual comparison in the MVP.
- Once the preparer has signed, the briefing is locked (section 5). To change it, the Ops Head sends the voucher back,
  or the Ops Manager edits the voucher (which cancels the preparer's signature and takes it out of the Ops Head's queue).

## 7. Approvals (dashboard)
- Tab with a count badge (refreshes every 30 s). No SMS or email in the MVP.
- Queue: petty cash vouchers, signed shortages, briefing overrides.
- Detail: lines, totals, payout breakdown, sign-offs so far; "Send back" (reason required) or "Approve" (PIN).
- Approver ≠ preparer. Works at phone width.

## 8. Debrief
Removed from the MVP (odometer, days out, fuel used and cash returned are not recorded in this app).
The section number is kept so references to sections 9 and 10 stay valid.

## 9. Declaration of shortage
- Inputs: loaded at 20°C (L), offloaded at 20°C (L), **Fuel rate per litre (ZMW)** (typed in; no fuel price table).
- Loss = loaded − offloaded. Allowance = loaded × product allowance %. Chargeable = max(0, loss − allowance), rounded to whole litres.
- Deduction = chargeable × fuel rate.
- Pre-written declaration filled from the trip: "I, {driver}, driver of {truck} on manifest {manifest}, accept the shortage of
  {chargeable} litres of {product} found on offloading at {offload point}. I agree that ZMW {deduction} will be deducted from my pay."
- Driver accepts and signs, then the Ops Head authorises (PIN, dashboard). There is no send-back.
- No dispute flow in the MVP (removed; may come back if the client asks). If the driver won't sign, the Ops Manager discards the shortage.
- A shortage is optional: the Ops Manager records one only when there is a loss. Once recorded, the trip can't
  close until it is authorised. An unsigned shortage can be discarded.
- Loss, allowance, chargeable litres and the deduction show live as the Ops Manager types; the server recalculates.

## 10. Documents returned
- List = the trip type document list (all 18 paper lines, section 3). One "Received" tick per document: ticked = yes,
  not ticked = no. No document is mandatory, there are no optional documents and no waiver.
- Opens once the petty cash voucher is paid out. Ticks save in the background, in order.
- The trip can close with any documents unticked. Only an open declaration of shortage holds it (section 9).
- Sign-off: Ops Manager (PIN) only, which closes the trip. No driver signature.

## 11. Sign-off engine
- `SignOff(form_type, form_id, form_version, step, signer, role, method[pin|signature], device, server_time, content_sha256, signature_image)`.
- Insert-only: a Postgres trigger rejects UPDATE/DELETE on the table.
- Order and role rules per form are enforced server-side.
- Editing a signed form creates a new version, marks its sign-offs (and later steps) cancelled, keeps both versions.
- `signature_image` is the driver's stylus signature, or for PIN steps a copy of the signer's specimen taken at signing
  (later specimen changes never alter old sign-offs).
- Fingerprint = SHA-256 of the form's canonical JSON at signing; hidden in the UI, used for verification.

## 12. Dashboard
Top nav: **Trips · Approvals (badge) · Fleet · Settings**.
- Trips: alerts (provisional entries to confirm), filters, table, CSV export.
- Trip record: summary, tabs per form, sign-off log (no fingerprint column), PDFs.
- Fleet: Trucks · Trailers · Drivers tabs, a "look wrong" list of rows needing fixing, CSV import.
- Settings: trip lists (routes & cost lines, trip types, customers, terminals, offload points, products),
  shortage (loss allowance per product), briefing documents, to confirm (provisional entries), users & roles and tablets (Django admin site, staff only).

## 13. Output
- Typed PDF per signed form (WeasyPrint), with names, a signature image for every sign-off (driver and ops staff), times and the trip record link printed as text (a QR code is a later addition: it needs a QR library).
- CSV export of trips and form data for Myca. No live Myca integration in the MVP.

## 14. Acceptance tests (use the real trip packs)
1. LT111 DAR - ZAMBIA voucher totals USD 1,037.00 + ZMW 1,640.00 (no fuel top-up, no health fee).
2. LT111 payout at rate 19.60: USD notes 1,000; balance 37; kwacha for balance 725; kwacha paid 2,365.
3. LT056 voucher USD 1,107 + ZMW 1,940 at 19.17: notes 1,100; balance 7; kwacha 134; paid 2,074.
4. LT111 shortage: loaded 38,669, offloaded 38,484 → loss 185, allowance 116, chargeable 69; at 33.27 → ZMW 2,295.63.
5. Removed (the shortage dispute flow is not in the MVP). The number is kept so later references stay valid.
6. Preparer tries to approve own voucher → refused. Payout before approval → refused.
7. Editing a signed voucher → prior sign-offs cancelled, both versions kept, log shows it.
8. Direct UPDATE/DELETE on the sign-off table → rejected by the database.
9. Trip with an open declaration of shortage → "Close trip" blocked until the Ops Head authorises it (or the Ops Manager discards an unsigned one); unticked documents never block it.
10. F26795 → trip type F; FL26506 → FL; EO12345 → EO; XY12345 → refused (unknown type); duplicate manifest → refused.
11. Wrong PIN 5 times → PIN locked; admin reset unlocks.
12. Every tablet screen usable at 1280×800 with touch only.
13. Payout rounding: USD 1,051.00 → notes 1,000, balance 51; USD 999.00 → notes 900, balance 99; USD 1,100.00 → notes 1,100, balance 0.

## 15. Not in the MVP
SMS/email alerts, the debrief form, shortage disputes, driver photos, Myca API, offline data entry, budget-vs-actual, fuel price table.
