# Vaccines + Billing + Cashier — Phased Plan

Captures the reception/vaccine/payment workflow. Built in small phases, each
tested + committed + reviewed. **Reuses existing models — no duplication.**

## What already exists (reused, not rebuilt)
- **Service pricing/commissions/discounts** → `Service`, `DoctorServiceCommission`, `ServiceBundleItem`.
- **Vaccine pricing** → `VaccineBrand.price` (sell) + `purchase_price` (cost) + `max_discount`.
- **Billing & collection** → `Invoice` / `InvoiceItem` / `Payment` (paid / balance / discount per line; doctor share; payer/coverage).
- **Discounts by category/date** → `NamedDiscount` (has `client_category`, `start/end_date`, `applies_to(patient, doctor_id, on_date)`).
- **Contracts/insurance** → `PayerEntity` / `PayerContract`.
- **Vaccine schedule & history** → `Vaccine`, `VaccineBrand`, `VaccineScheduleTemplate`, `PatientVaccine`, `patient_plan()` / `next_due_dose()`.
- **Stock** → `VaccineInventory` batches (FEFO deduction already in the give-dose route).
- **Reminders** → giving a dose already sends the WhatsApp `vaccine_given` template with the next-due date; mandatory vaccines already skip stock.

## Phases

### Phase 1 — Multi-dose vial inventory unit ✅ (done)
- `VaccineBrand.doses_per_vial` (1 = single-dose ampoule/patient; N = one vial covers N patients).
- Stock counted in **patient doses**; add-batch accepts **vials** (× doses/vial) or doses; stock shows "N doses (≈M vials)".
- Brand management + add-batch UI updated.

### Phase 2 — Vaccine as a bookable service
- Appointment `service = vaccine` (free service): reception searches patient → picks "vaccine" service → picks the vaccine (commercial name) + dose number → booking shows in the board as "vaccine".
- Mandatory vaccines = info-only (no stock, no charge); optional brands carry a price.

### Phase 3 — Doctor adds vaccine in the room → reception charge
- In the visit/exam, doctor records the administered vaccine (dose), with a **"given outside clinic"** flag that skips stock + charge.
- Clinic-given dose → deduct 1 dose from stock (FEFO) + flag a pending charge for reception.
- Whether a walk-in exam patient also wants a vaccine surfaces to reception.

### Phase 4 — Collection / cashier screen
- Per-patient "dues today" (exam/consult + vaccine) with paid / remaining / discount.
- Charge vaccine on exit; **refund request** when the doctor changes exam→consult after reception charged exam.
- End-of-day cashier drawer reconciliation (collected − refunds).

### Phase 5 — Reminders, certificate, messaging polish
- Reminder for the **next** dose after each given dose (per schedule); booster/seasonal: "done" vs "needs a yearly booster".
- Certificate shows the dose **timeline** with labels (first / second / third / booster / seasonal).
- Only doctor-recorded doses appear in the patient file; mandatory-status is information for the doctor.

### Phase 6 — Discounts/category everywhere
- Link a patient to their category + contract/discount from anywhere it's relevant (booking, visit, invoice), surfaced consistently and without re-entry.

### Done since
- **Per-doctor pricing** (`DoctorServiceCommission.price_override`, incl. free).
- **Visit type → service mapping** (`utils/pricing.py`).
- **Visit → invoice container**: billing a visit pre-fills the base line at the doctor's price.
- **Doctor account statement** (Reports → Staff → كشف حساب): cases by service + doctor share, printable.

### Vaccine path — done
- **doctor_fee per brand** + **clinic_margin** (price − cost − fee).
- **Vaccine profit/loss report** (Reports → Vaccine profit/loss).
- **PatientVaccine.doctor_id**: doses credited to the doctor; the doctor
  statement now shows a "Vaccines" line with their cut.
- **Billing**: given priced doses pre-fill the patient's invoice and are
  marked billed (PatientVaccine.invoice_id) so they collect on exit.

### Vaccine path — done (cont.)
- **Book a vaccine as a service**: vaccine + dose on the appointment, stock
  status in the picker, shown on the board; shortcut to a purchase order.
- **"Given outside clinic"** flag → no stock, no charge, not in P&L/doctor share.
- **Vaccine-batch stocktake** (Inventory → Vaccine stocktake).

### Doctor economics on vaccines (requested)
- Add `VaccineBrand.doctor_fee` = the part of the vaccine price that goes to the
  doctor (his cut per dose). So a vaccine dose, when billed, records a doctor
  share like any service line, and shows up in the doctor statement.
- **Profit/loss per vaccine** = `price − purchase_price − doctor_fee` (clinic
  margin). A vaccine margin report so the clinic knows it profits vs loses.

### Mandatory vs optional vaccines (confirmed understanding)
- **Mandatory / government** vaccines: given at government units, **not** in the
  clinic → **no stock, no charge**. Info-only: the doctor tracks the child's
  status. (Code already skips stock when `is_mandatory`.)
- **Optional** vaccines: given in the clinic → tracked in stock + billed.

### Stocktake
- Store stocktake exists (Inventory → Store → Stocktake) for general items.
- ✅ اتعمل (PR #498) — the vaccine-batch stocktake (Inventory → Vaccine stocktake):
  one warehouse at a time (the fridge first), a row per batch with its lot
  number, and a difference becomes a numbered adjustment document per batch
  (what the shelf held, what was counted, when, by whom). Checked on 17 Nov
  2026 against `inventory.vaccine_stocktake` and `tests/test_fridge_and_item_card.py`;
  this line had still said TODO.

### MenQuadfi — ✅ اتعمل (PR الجاي)
From the owner's brief «إضافة تطعيم MenQuadfi لبرنامج PediaPro» (1 Jan 2027).
- The trade name under Meningococcal ACWY in the catalogue, with the other
  spellings the old programs use (Men Quadfi, مينكوادفي, منكوادفي) —
  `vaccine_match.BRAND_ALIASES`. It is a store item like every brand (stock is
  per brand), and a dose the family brings uses the existing «الأهل هيجيبوه»
  (`supplied_outside`) — no stock, no reconciliation.
- Six age rules (`_AGE_BANDED["MENACWY"]`, `MCV4-MENQUADFI-*`) by the age at
  the **family's** first ACWY dose (`match_age_on = "family"`): 6w–5m four
  doses (8 weeks, 8 weeks, then 12 months or 8 weeks after, whichever later),
  6–11m two (90 days and not before 12 months), 12–23m two (90 days), 2–9y
  one; then 11 years if the last dose came before ten, and 16 years (8 weeks
  at least after) — 10–15y one dose then 16, 16y+ one dose.
- **Seeded off.** Until the manager turns them on, a MenQuadfi child follows
  one dose from two years. The switch is on the vaccine's schedules screen
  («قواعد العمر الخاصة بكل اسم تجاري»), a doctor's or the manager's, with
  the FDA label, the CDC notes and MMWR 75(1) beside it.
- Tests: `tests/test_menquadfi.py` — the table's three worked examples to the
  day, the ages 2, 5, 7, 11, 12, 20 months and 2, 12, 17 years, Nimenrix and
  Menactra before MenQuadfi, the switch, and the spellings.

Left for the doctors, not the program:
- The six open points in the brief, and the review sheet
  (`menquadfi-doctors/جدول_MenQuadfi_للأطباء.pdf`). If they write a different
  table, the rows are edited on the same screen.
- Boosters every 3 or 5 years for a child at higher risk: the doctor adds them
  — the program has no "higher risk" mark on a child to read.
- A primary series so late that its last dose falls after ten years would
  still be offered the dose at eleven; the doctor decides.

## Open decisions
- Refund on exam→consult: actual cash back vs paper drawer adjustment.
- Vaccine doctor share as a per-brand `doctor_fee` (recommended) vs a separate
  vaccination-fee service.
