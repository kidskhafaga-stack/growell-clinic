"""Bringing a database's shape up to the code's, wherever that is needed.

This lived inside the ``upgrade-db`` command, which meant it could only be run
by a person at a terminal — and the one moment it is needed most is a moment
nobody is at a terminal for.

**Restoring a backup.** ``restore_backup`` put an older database and its files
back and stopped there, so newer code went looking for a column that database
has never had. The symptoms scatter — one screen fine, the next raising
``no such column`` — which reads as a corrupt backup rather than a schema a
version behind, and the honest response to a corrupt backup is to give up on it
and re-enter the settings by hand. That is the reported experience, and it was
never a bad backup.

**Schema only, on purpose.** The command also seeds catalogues and backfills
columns; none of that belongs here. A restored backup brings its own content,
and re-running seeders over somebody's restored data would add rows they did
not ask for at the exact moment they are trying to get back to a known state.
What a restore needs is for the *shape* to match the code. Nothing else.

Additive only, and idempotent: new tables, and new nullable columns. It never
drops or rewrites, so running it on a database that is already current does
nothing at all — which is what makes it safe to call on a path where nobody
chose to run it.
"""

# (table, column, column DDL type) introduced by later phases.
ADDITIONS = [
    # «تكلفة واتساب» (utils/wa_costs): الرسالة اتحاسبت على أنهي نوع عند Meta.
    # فاضي على كل رسالة قديمة، والحاسبة بتعدّها من نوع القالب.
    ("message_logs", "billing", "VARCHAR(14)"),
    # «مين اللي بعت» (utils/who_wrote): حساب ماسنجر أو إنستجرام بتاع مين في
    # العيلة، والأب أو الأم اللي في الملف لو هو. فاضيين على كل حساب قديم:
    # محدّش قال لسه.
    ("crm_contacts", "relation", "VARCHAR(20)"),
    ("crm_contacts", "parent_id", "INTEGER"),
    # «موافق» على اقتراح مدى بيحفظ المدى (أ-١٢ «من… لحد…»). فاضي على كل
    # رد قديم، وده معناه يوم واحد زي ما كان.
    ("cardio_followup_decisions", "final_due_to", "DATE"),
    # مكان طرف القسطرة بعد الأشعة (CSS.03 دليل ٤). فاضي على كل قسطرة
    # موجودة، وده الصح: محدّش كتبه قبل كده.
    ("lines", "tip", "VARCHAR(80)"),
    # The reception screen and «قرّب دورك» (utils/queue_turns): when a family
    # was called in, and whether the near-turn message went. Empty on every
    # existing booking, which is true — nobody was called through this yet.
    ("appointments", "called_at", "DATETIME"),
    ("appointments", "near_sent_at", "DATETIME"),
    # صفحات الأهل أونلاين (PARENTS_ONLINE_PLAN): the table came with أ-٢, and
    # each later part adds to it — a clinic that updated in between has the
    # table without them. Empty on every page already up, which is right.
    ("parent_pages", "ref_id", "INTEGER"),
    ("parent_pages", "ref_kind", "VARCHAR(12)"),
    ("parent_pages", "family_id", "INTEGER"),
    ("parent_pages", "left_out", "VARCHAR(400)"),
    ("parent_pages", "code", "VARCHAR(6)"),
    ("parent_pages", "offers", "VARCHAR(80)"),
    ("parent_pages", "changed_at", "DATETIME"),
    # مراقبة التقييد: قراءة عادية متعلّمة بالحدث. عيادة شغّالة بتاخد العمود
    # فاضي على كل صف موجود، وده الصح — مفيش قراية قديمة كانت أثناء تقييد.
    ("observations", "restraint_id", "INTEGER"),
    # وتالت عمود على نفس الجدول: مراقبة التخدير والتسكين — SAS.17 دليل ٣.
    ("observations", "sedation_id", "INTEGER"),
    # The second half of "a sudden weight gain over days". A clinic that has
    # already written its kilogram keeps it; the window arrives empty and the
    # alert stays exactly as dormant as it was.
    ("panel_alert_rules", "within_days", "INTEGER"),
    # The trade name's regulatory and window facts. `max_age_final_dose_days`
    # is what stops a three-year-old being offered rotavirus, so it is the one
    # that must reach an existing clinic rather than only a fresh install.
    ("vaccine_brands", "max_age_final_dose_days", "INTEGER"),
    ("vaccine_brands", "max_age_first_dose_days", "INTEGER"),
    ("vaccine_brands", "interchange_to", "VARCHAR(12)"),
    ("vaccine_brands", "interchange_flag_under_months", "INTEGER"),
    ("vaccine_brands", "valency", "VARCHAR(120)"),
    ("vaccine_brands", "antigens", "VARCHAR(200)"),
    ("vaccine_brands", "dose_volume", "VARCHAR(40)"),
    ("vaccine_brands", "registered_in_egypt", "BOOLEAN"),
    ("vaccine_brands", "available_now", "BOOLEAN"),
    ("vaccine_brands", "doses_change_by_start_age", "BOOLEAN DEFAULT 0"),
    ("vaccine_brands", "reminder_scope", "VARCHAR(40)"),
    ("vaccine_brands", "source_url", "VARCHAR(255)"),
    ("vaccine_brands", "purchase_price", "FLOAT"),
    ("vaccine_brands", "max_discount", "FLOAT"),
    ("vaccine_brands", "doses_per_vial", "INTEGER DEFAULT 1"),
    ("vaccine_brands", "doctor_fee", "FLOAT"),
    # The switchboard extension a person answers on, so «who is calling»
    # reaches the one whose phone is ringing (utils/telephony.py).
    ("users", "phone_extension", "VARCHAR(20)"),
    # Which label's age limit the clinic follows, and whether a number it
    # wrote was the label changing or its own decision. Empty on every
    # existing brand, which is true: nobody had chosen yet.
    ("vaccine_brands", "age_label_choice", "VARCHAR(12)"),
    ("vaccine_brands", "age_change_kind", "VARCHAR(16)"),
    ("vaccine_brands", "age_change_note", "VARCHAR(255)"),
    ("vaccine_brands", "age_changed_by", "INTEGER"),
    ("vaccine_brands", "age_changed_at", "DATETIME"),
    # Which classification a problem's code came from. The list held the
    # code alone, and "CA23" and "J45" are each just a string until something
    # says which book they belong to — which started mattering the moment a
    # clinic could have both loaded. Nullable: rows written before this
    # column have an answer nobody recorded, and a default would invent it.
    ("patient_problems", "icd_version", "VARCHAR(2)"),
    # A refunded invoice is closed. Without this column on an existing
    # clinic, a full refund would leave the invoice reading "unpaid" and
    # collectable again — the exact thing it exists to stop.
    ("invoices", "refunded_at", "DATETIME"),
    ("patient_vaccines", "doctor_id", "INTEGER"),
    ("patient_vaccines", "invoice_id", "INTEGER"),
    ("patient_vaccines", "given_outside", "BOOLEAN DEFAULT 0"),
    ("appointments", "vaccine_brand_id", "INTEGER"),
    ("appointments", "vaccine_dose", "INTEGER"),
    ("appointments", "extra_service_ids", "VARCHAR(200)"),
    ("stock_movements", "document_id", "INTEGER"),
    ("vaccine_inventory", "document_id", "INTEGER"),
    ("stock_movements", "warehouse_id", "INTEGER"),
    ("vaccine_inventory", "warehouse_id", "INTEGER"),
    ("store_documents", "warehouse_id", "INTEGER"),
    ("store_documents", "to_warehouse_id", "INTEGER"),
    ("cashier_shifts", "shift_number", "VARCHAR(40)"),
    ("doctor_schedules", "start_date", "DATE"),
    ("doctor_schedules", "end_date", "DATE"),
    ("doctor_schedules", "season_label", "VARCHAR(60)"),
    ("doctor_service_commissions", "price_override", "FLOAT"),
    ("doctor_service_commissions", "provides", "BOOLEAN DEFAULT 0"),
    ("parents", "auto_named", "BOOLEAN DEFAULT 0"),
    ("diagnoses", "title_en", "VARCHAR(255)"),
    ("visit_investigations", "name_en", "VARCHAR(200)"),
    ("prescription_investigations", "name_en", "VARCHAR(200)"),
    ("payments", "kind", "VARCHAR(10) DEFAULT 'payment'"),
    ("payments", "account_id", "INTEGER"),
    ("expenses", "account_id", "INTEGER"),
    ("supplier_payments", "account_id", "INTEGER"),
    ("cashier_shifts", "account_id", "INTEGER"),
    ("cash_accounts", "settles_into_id", "INTEGER"),
    # The safe a drawer is handed over to when a shift closes, and the
    # handover it produced. Both nullable, and deliberately left null on an
    # existing clinic: a till that swept nowhere yesterday must not start
    # moving money tonight because a column appeared.
    ("cash_accounts", "sweeps_into_id", "INTEGER"),
    ("cashier_shifts", "handover_id", "INTEGER"),
    ("cash_accounts", "fee_percent", "FLOAT"),
    ("cash_accounts", "settle_after_days", "INTEGER"),
    ("expenses", "shift_id", "INTEGER"),
    ("supplier_payments", "shift_id", "INTEGER"),
    ("payments", "tendered", "FLOAT"),
    ("payments", "reference", "VARCHAR(40)"),
    ("refund_requests", "line_ids", "VARCHAR(200)"),
    ("refund_requests", "payment_id", "INTEGER"),
    ("invoices", "twice_ok", "BOOLEAN DEFAULT 0"),
    ("refund_requests", "handed_at", "DATETIME"),
    ("refund_requests", "handed_by", "INTEGER"),
    ("invoice_items", "vaccine_brand_id", "INTEGER"),
    ("invoice_items", "vaccine_dose_number", "INTEGER"),
    # Whose line this is when it is not the invoice's own doctor — the
    # surgeon's fee on a stay's bill. Null means the invoice's doctor, so
    # every existing line behaves exactly as it did.
    ("invoice_items", "doctor_id", "INTEGER"),
    ("named_discounts", "payer_id", "INTEGER"),
    ("named_discounts", "min_siblings", "INTEGER DEFAULT 2"),
    ("drugs", "generic_id", "INTEGER"),
    # The consultant's round, once it is on the family's bill. Null on an
    # existing clinic means "not billed", which is what every round it has
    # ever recorded is.
    ("round_notes", "invoice_item_id", "INTEGER"),
    # The course-length rule for an ingredient: a ceiling where a printed one
    # exists, empty everywhere else. Null on an existing clinic means no rule,
    # which is exactly what that clinic had yesterday.
    ("generic_drugs", "max_course_days", "INTEGER"),
    # The English side of the name printed on a prescription. Null on an
    # existing clinic means "only one was ever typed", which is exactly what
    # every doctor there has — and the fallback prints it in both languages,
    # which is what that clinic saw yesterday.
    ("users", "rx_display_name_en", "VARCHAR(160)"),
    # Pop-ups a person switched off. Null on an existing clinic means nobody
    # has switched anything off yet, which is exactly true of one that has
    # never seen a pop-up.
    ("users", "muted_popups", "VARCHAR(200)"),
    ("users", "session_epoch", "INTEGER DEFAULT 0"),
    ("user_sessions", "device_id", "VARCHAR(32)"),
    ("activity_log", "agent", "VARCHAR(200)"),
    # The sidebar's look (glass or the clinic's gradient). Empty on every
    # existing user means the look they had yesterday.
    ("users", "sidebar_look", "VARCHAR(10)"),
    ("drug_interactions", "generic_a_id", "INTEGER"),
    ("drug_interactions", "generic_b_id", "INTEGER"),
    ("drug_interactions", "alternative", "VARCHAR(200)"),
    ("drug_interactions", "is_active", "BOOLEAN DEFAULT 1"),
    ("drugs", "pack_size", "VARCHAR(60)"),
    ("drugs", "price", "FLOAT"),
    ("drugs", "barcode", "VARCHAR(60)"),
    ("drugs", "manufacturer", "VARCHAR(120)"),
    ("drugs", "price_updated_at", "DATETIME"),
    ("drugs", "image", "VARCHAR(255)"),
    ("drugs", "leaflet", "VARCHAR(255)"),
    ("drugs", "drug_class", "VARCHAR(80)"),
    ("drugs", "class_id", "INTEGER"),
    ("patient_vaccines", "inventory_id", "INTEGER"),
    ("invoices", "payer_id", "INTEGER"),
    ("invoices", "coverage_card", "VARCHAR(60)"),
    ("invoices", "coverage_expiry", "DATE"),
    ("invoices", "is_tax", "BOOLEAN DEFAULT 0"),
    ("services", "eta_item_type", "VARCHAR(8) DEFAULT 'EGS'"),
    ("vaccines", "route", "VARCHAR(20)"),
    ("vaccines", "on_demand", "BOOLEAN DEFAULT 0"),
    # Default 1: every vaccine an existing clinic already has stays offered.
    ("vaccines", "is_offered", "BOOLEAN DEFAULT 1"),
    ("vaccines", "vaccine_type", "VARCHAR(40)"),
    ("vaccines", "min_interval_days", "INTEGER"),
    ("vaccines", "catch_up_notes", "TEXT"),
    ("vaccines", "coadministration_notes", "TEXT"),
    ("vaccines", "precautions", "TEXT"),
    ("vaccines", "reference", "VARCHAR(255)"),
    ("vaccines", "components", "VARCHAR(80)"),
    ("users", "photo", "VARCHAR(255)"),
    ("users", "job_title", "VARCHAR(120)"),
    ("users", "branch", "VARCHAR(120)"),
    ("users", "rx_display_name", "VARCHAR(160)"),
    ("users", "professional_title", "VARCHAR(40)"),
    ("users", "specialty", "VARCHAR(160)"),
    ("users", "sub_specialties", "VARCHAR(255)"),
    ("users", "license_no", "VARCHAR(60)"),
    ("users", "signature_file", "VARCHAR(255)"),
    ("users", "stamp_file", "VARCHAR(255)"),
    ("users", "signature_scale", "INTEGER DEFAULT 100"),
    ("users", "stamp_scale", "INTEGER DEFAULT 100"),
    ("users", "language", "VARCHAR(5)"),
    ("users", "personal_logo", "VARCHAR(255)"),
    ("users", "accent_color", "VARCHAR(20)"),
    ("users", "rx_template_id", "INTEGER"),
    ("users", "theme", "VARCHAR(10)"),
    ("users", "sidebar", "VARCHAR(10)"),
    ("users", "font_scale", "VARCHAR(4)"),
    ("users", "default_landing", "VARCHAR(30)"),
    ("users", "is_practitioner", "BOOLEAN DEFAULT 0"),
    ("appointments", "appt_type", "VARCHAR(20) DEFAULT 'new'"),
    ("appointments", "is_walk_in", "BOOLEAN DEFAULT 0"),
    ("appointments", "vitals_at", "DATETIME"),
    ("store_items", "item_type", "VARCHAR(40)"),
    ("patients", "family_auto", "BOOLEAN DEFAULT 0"),
    ("users", "visit_complaint_chips", "TEXT"),
    ("users", "visit_exam_chips", "TEXT"),
    ("users", "visit_plan_chips", "TEXT"),
    ("message_logs", "vaccine_brand_id", "INTEGER"),
    ("prescriptions", "share_token", "VARCHAR(48)"),
    ("visits", "nurse_instructions", "TEXT"),
    ("visits", "referred_at", "DATETIME"),
    ("visits", "referred_to", "VARCHAR(120)"),
    ("visits", "referral_note", "TEXT"),
    ("prescriptions", "diagnosis_stage", "VARCHAR(16)"),
    ("prescriptions", "complaint", "VARCHAR(255)"),
    ("prescription_items", "printed", "BOOLEAN DEFAULT 1"),
    ("appointments", "cancel_reason", "VARCHAR(200)"),
    ("appointments", "rescheduled_from", "VARCHAR(120)"),
    ("vaccines", "diseases_covered", "VARCHAR(255)"),
    ("vaccines", "min_age_months", "INTEGER"),
    ("vaccines", "max_age_months", "INTEGER"),
    ("vaccines", "scope_max_age_days", "INTEGER"),
    # A lab result that is a number, so it can be a point on a curve.
    ("visit_investigations", "result_value", "FLOAT"),
    ("visit_investigations", "result_unit", "VARCHAR(20)"),
    ("visit_investigations", "result_low", "FLOAT"),
    ("visit_investigations", "result_high", "FLOAT"),
    # The bench: the sample, who drew it, who ran it, and the line that paid.
    # Every one of them nullable, because an order written before the lab
    # module existed went from the doctor's hand to the doctor's keyboard and
    # never passed through anybody else's.
    ("visit_investigations", "sample_code", "VARCHAR(24)"),
    ("visit_investigations", "collected_at", "DATETIME"),
    ("visit_investigations", "collected_by", "INTEGER"),
    ("visit_investigations", "resulted_by", "INTEGER"),
    ("visit_investigations", "invoice_item_id", "INTEGER"),
    # `ICD.17` — مين طلب، ومين أكّد لو غيره، وأنهي ناحية للأشعة. الصفوف
    # القديمة بتاخدهم فاضيين، والفراغ معناه «محدّش سجّل» — مش «ناقص».
    ("visit_investigations", "ordered_by", "INTEGER"),
    ("visit_investigations", "confirmed_by", "INTEGER"),
    ("visit_investigations", "confirmed_at", "DATETIME"),
    ("visit_investigations", "laterality", "VARCHAR(8)"),
    # The stay a test was ordered from. Empty on every older order, which is
    # what they are: ordered at a visit, for no stay.
    ("visit_investigations", "admission_id", "INTEGER"),
    # The laboratory's facts about a test (lab module import). Empty on every
    # clinic's catalogue, which is what they are: nobody has said.
    ("investigations", "aliases", "VARCHAR(400)"),
    ("investigations", "tube", "VARCHAR(60)"),
    ("investigations", "preparation", "VARCHAR(255)"),
    ("investigations", "tat_min", "INTEGER"),
    ("investigations", "tat_max", "INTEGER"),
    ("investigations", "tat_stat_min", "INTEGER"),
    ("investigations", "tat_stat_max", "INTEGER"),
    # A result written analyte by analyte (`models/lab_reference.LabResultValue`):
    # how many were written and how many fell outside the approved range, so
    # a list can say so without reading the values; and a critical value's
    # moment and who read it. Empty on every order written before, and on
    # every clinic's — a clinic never writes values this way.
    ("visit_investigations", "analytes_resulted", "INTEGER"),
    ("visit_investigations", "abnormal_count", "INTEGER"),
    ("visit_investigations", "critical_at", "DATETIME"),
    ("visit_investigations", "critical_seen_at", "DATETIME"),
    ("visit_investigations", "critical_seen_by", "INTEGER"),
    ("prescription_investigations", "laterality", "VARCHAR(8)"),
    # `PCC.12` — «اتسأل عن احتياجاته ولا لأ». فاضي في كل ملف موجود، وده
    # الصح: محدّش سأل لسه.
    ("patients", "needs_asked_at", "DATETIME"),
    ("patients", "needs_asked_by", "INTEGER"),
    # `IMT.05` دليل ٥ — إقرار السرّية اتوقّع امتى ومين سجّل. فاضي في كل
    # مستخدم موجود، وده الصح: محدّش سجّل لسه.
    ("users", "confidentiality_signed_on", "DATE"),
    ("users", "confidentiality_recorded_by", "INTEGER"),
    # The two dates a payer agreement is argued about: by when the claim must
    # be sent, and by when the money must come. Nullable, and that nullability
    # is the feature's switch — a clinic that types no term is warned about
    # nothing and sees exactly the screens it saw before.
    # How a doctor is settled — on what was billed, or on what came in.
    # Nullable: empty is "the default", which is what every figure in this
    # program has always meant.
    ("users", "settlement_basis", "VARCHAR(10)"),
    # And which statement a payout was made against, when it was made against
    # one. Nullable: every payout written before statements existed was made
    # against nothing in particular, which is the truth about it.
    ("doctor_payouts", "settlement_id", "INTEGER"),
    ("payer_contracts", "filing_days", "INTEGER"),
    ("payer_contracts", "payment_days", "INTEGER"),
    ("payer_contracts", "cycle_day", "INTEGER"),
    ("investigations", "sample_type", "VARCHAR(40)"),
    ("investigations", "service_id", "INTEGER"),
    # The pharmacy counter. Every one nullable: a clinic whose families fill
    # their prescriptions outside is the normal case and keeps working exactly
    # as it did — nothing on the line, nothing dispensed, nothing charged.
    ("prescription_items", "store_item_id", "INTEGER"),
    ("prescription_items", "quantity", "INTEGER"),
    ("prescription_items", "dispensed_at", "DATETIME"),
    ("prescription_items", "dispensed_by", "INTEGER"),
    ("prescription_items", "invoice_item_id", "INTEGER"),
    ("prescription_items", "stock_movement_id", "INTEGER"),
    ("prescription_items", "query_note", "VARCHAR(255)"),
    ("prescription_items", "queried_at", "DATETIME"),
    ("prescription_items", "queried_by", "INTEGER"),
    ("prescription_items", "form", "VARCHAR(20)"),
    ("prescription_items", "strength", "VARCHAR(60)"),
    ("prescription_items", "route", "VARCHAR(20)"),
    ("prescription_items", "prn_reason", "VARCHAR(160)"),
    ("prescription_items", "prn_min_hours", "INTEGER"),
    ("prescription_items", "prn_max_per_day", "INTEGER"),
    # The clinical pharmacist's question on a ward order, and the doctor's
    # answer to it. Nullable: an order written before the ward pharmacy
    # existed was never asked about, which is not the same as being approved.
    ("medication_orders", "query_note", "VARCHAR(255)"),
    ("medication_orders", "queried_at", "DATETIME"),
    ("medication_orders", "queried_by", "INTEGER"),
    ("medication_orders", "answer_note", "VARCHAR(255)"),
    ("medication_orders", "answered_at", "DATETIME"),
    ("medication_orders", "answered_by", "INTEGER"),
    # A pharmacist checked this order before it was dispensed. Nullable: an
    # order written before the ward pharmacy existed was never checked, which
    # is not the same as having been approved.
    ("medication_orders", "verified_at", "DATETIME"),
    ("medication_orders", "verified_by", "INTEGER"),
    ("investigations", "unit", "VARCHAR(20)"),
    ("investigations", "code", "VARCHAR(40)"),
    # The per-specialty case history: a whole table, created by `create_all`
    # on upgrade like every other new one, so nothing is listed here for it.
    # Blood pressure is a vital sign, not a cardiology field: three specialties
    # asked for it, which is the argument against giving it to any of them.
    ("vital_signs", "bp_systolic", "INTEGER"),
    ("vital_signs", "bp_diastolic", "INTEGER"),
    ("vital_signs", "bp_arm", "VARCHAR(10)"),
    # Which specialty panel a visit was recorded under, and a doctor's default.
    ("visits", "specialty_panel", "VARCHAR(40)"),
    ("users", "specialty_panel", "VARCHAR(40)"),
    # An echo's EF as a number, and the range it was judged against, so a
    # device reading can be a point on a curve like a lab result.
    ("device_study_values", "value_num", "FLOAT"),
    ("device_study_values", "normal_low", "FLOAT"),
    ("device_study_values", "normal_high", "FLOAT"),
    # What the child arrived with — and the gestation is what makes a
    # corrected age possible for a premature child on a growth chart.
    ("patients", "birth_weight_kg", "FLOAT"),
    ("patients", "gestation_weeks", "INTEGER"),
    ("patients", "gestation_days", "INTEGER"),
    # The hour of birth. Jaundice thresholds move by the hour in the first
    # days, and a Date alone leaves the program working ±24 hours out.
    ("patients", "birth_time", "TIME"),
    # A consent is withdrawn, never deleted — the statement itself promises
    # the guardian may withdraw, and a deleted row cannot record that.
    ("consents", "withdrawn_at", "DATETIME"),
    ("consents", "withdrawn_reason", "VARCHAR(255)"),
    ("consents", "withdrawn_by", "INTEGER"),
    # Evidence that the guardian actually saw it: the scanned paper, or a
    # signature drawn on the screen. Kind and file, because which of the two
    # it is *is* the question a reader is asking.
    ("consents", "signature_file", "VARCHAR(255)"),
    ("consents", "signature_kind", "VARCHAR(10)"),
    ("consents", "signature_at", "DATETIME"),
    # This child's own usual saturation. Never softens a triage rule — it says
    # where they normally sit, beside the rule's own answer.
    ("patients", "baseline_spo2", "INTEGER"),
    # Every panel a doctor works, not just the one that opens first.
    ("users", "specialty_panels", "VARCHAR(255)"),
    ("vaccines", "booster_required", "BOOLEAN DEFAULT 0"),
    ("vaccines", "is_seasonal", "BOOLEAN DEFAULT 0"),
    ("vaccines", "pregnancy_recommendation", "VARCHAR(120)"),
    ("vaccines", "risk_groups", "VARCHAR(255)"),
    ("vaccines", "contraindications", "TEXT"),
    ("vaccines", "adverse_events_info", "TEXT"),
    ("patient_vaccines", "event_type", "VARCHAR(20) DEFAULT 'given'"),
    ("patient_vaccines", "adverse_events", "TEXT"),
    ("patient_vaccines", "refusal_reason", "VARCHAR(200)"),
    # Which appointment a bill was raised for. The board used to match a
    # patient's invoices by date, and a family who pays on Thursday for a
    # Saturday appointment made that guess wrong — the Saturday row read
    # "بدون فاتورة" and offered to collect money already taken.
    ("invoices", "appointment_id", "INTEGER"),
    # **Which stay a bill belongs to**, so a stay's nights all land on one
    # account instead of eleven bills for eleven days.
    ("invoices", "admission_id", "INTEGER"),
    # What a stay costs, at all three levels a clinic may price at: the
    # department, the room (a single and a double are two prices for the same
    # bed) and the bed itself (a bay holding a cot, an incubator and a
    # capsule). Plus whether the department sells nights or hours — emergency
    # sells hours, and billing a three-hour trolley as a night is a bill for
    # something that did not happen.
    #
    # These three are here even though `care_units` and `care_beds` are newer
    # than the baseline the migration test compares against, and so would not
    # be demanded by it. The test cannot see them; a clinic can. Anybody
    # already running the version that added the beds has those tables
    # **without** these columns, and `create_all` adds tables, never columns
    # to a table that exists. Left off this list, the bed board would open on
    # their machine with "no such column: care_units.daily_service_id" — the
    # exact failure this list was written for, arriving through the one door
    # the test does not watch.
    ("care_units", "rate_service_id", "INTEGER"),
    ("care_units", "billing_basis", "VARCHAR(8) DEFAULT 'night'"),
    ("care_spaces", "rate_service_id", "INTEGER"),
    ("care_beds", "rate_service_id", "INTEGER"),
    # What a dose takes off the shelf and how many units of it, and where a
    # given dose landed on the bill and in the store. The four tables these
    # sit on shipped in the release that added the wards, so a clinic already
    # running it has them **without** these columns — and `create_all` adds
    # tables, never columns to a table that exists.
    ("medication_orders", "store_item_id", "INTEGER"),
    ("medication_orders", "units_per_dose", "INTEGER DEFAULT 1"),
    ("medication_doses", "invoice_item_id", "INTEGER"),
    ("medication_doses", "stock_movement_id", "INTEGER"),
    ("patients", "qr_token", "VARCHAR(32)"),
    ("vaccines", "is_discontinued", "BOOLEAN DEFAULT 0"),
    ("vaccines", "replaced_by_id", "INTEGER"),
    ("vaccine_brands", "is_discontinued", "BOOLEAN DEFAULT 0"),
    ("rx_print_templates", "page_size", "VARCHAR(4) DEFAULT 'A4'"),
    ("rx_print_templates", "show_investigations", "BOOLEAN DEFAULT 1"),
    ("rx_print_templates", "margin_top_mm", "INTEGER"),
    ("rx_print_templates", "margin_right_mm", "INTEGER"),
    ("rx_print_templates", "margin_bottom_mm", "INTEGER"),
    ("rx_print_templates", "margin_left_mm", "INTEGER"),
    ("rx_print_templates", "show_weight", "BOOLEAN DEFAULT 1"),
    ("rx_print_templates", "show_allergies", "BOOLEAN DEFAULT 1"),
    ("rx_print_templates", "show_conditions", "BOOLEAN DEFAULT 1"),
    ("rx_print_templates", "show_vaccines", "BOOLEAN DEFAULT 1"),
    ("rx_print_templates", "show_growth", "BOOLEAN DEFAULT 0"),
    ("rx_print_templates", "show_next_appointment", "BOOLEAN DEFAULT 1"),
    ("rx_print_templates", "show_complaint", "BOOLEAN DEFAULT 1"),
    ("rx_print_templates", "show_coverage", "BOOLEAN DEFAULT 0"),
    ("rx_print_templates", "fit_page", "BOOLEAN DEFAULT 0"),
    # The program's credit line at the foot of the page. Defaults to 1 so an
    # existing clinic's paper comes out of the upgrade looking the same.
    # A role's own capabilities. Empty on every existing row, and `User.can`
    # unions this with the built-in table for exactly that reason — nobody
    # loses a capability on the morning of an upgrade.
    ("roles", "capabilities", "TEXT DEFAULT ''"),
    ("users", "nursing_station_id", "INTEGER"),
    ("rx_print_templates", "show_program_line", "BOOLEAN DEFAULT 1"),
    # Whose template it is. NULL — which is what every existing row gets — is
    # the clinic's, so nothing that already worked changes owner on upgrade.
    ("rx_print_templates", "doctor_id", "INTEGER"),
    # The standing words at the end of every prescription, and the order
    # the blocks print in. NULL on every existing row: no words, and the
    # order the page always had.
    ("rx_print_templates", "general_note_ar", "TEXT"),
    ("rx_print_templates", "general_note_en", "TEXT"),
    ("rx_print_templates", "block_order", "VARCHAR(255)"),
    # The complaints book, made whole (COMPLAINTS_PLAN.md ش-١ … ش-٤). NULL on
    # every existing case: nobody said who brought it, which visit, what
    # category or cause — and no suggestion was decided on its own road.
    ("complaints", "by_who", "VARCHAR(10)"),
    ("complaints", "by_staff_id", "INTEGER"),
    ("complaints", "phone_note", "VARCHAR(14)"),
    ("complaints", "visit_id", "INTEGER"),
    ("complaints", "category", "VARCHAR(16)"),
    ("complaints", "root_cause", "VARCHAR(16)"),
    ("complaints", "decision", "VARCHAR(10)"),
    ("complaints", "decided_at", "DATETIME"),
    ("complaints", "plan", "TEXT"),
    ("complaints", "target_date", "DATE"),
    ("complaints", "done_at", "DATETIME"),
    ("complaints", "done_text", "TEXT"),
    ("drugs", "dose_per_kg", "FLOAT"),
    ("drugs", "max_per_kg", "FLOAT"),
    ("drugs", "conc_mg_per_ml", "FLOAT"),
    ("prescriptions", "diagnosis_code", "VARCHAR(20)"),
    ("invoices", "discount_id", "INTEGER"),
    ("invoices", "discount_name", "VARCHAR(120)"),
    ("parents", "nationality", "VARCHAR(60)"),
    ("users", "print_title_ar", "TEXT"),
    ("users", "print_title_en", "TEXT"),
    ("message_templates", "image_url", "VARCHAR(300)"),
    ("message_templates", "body_female", "TEXT"),
    ("message_templates", "send_mode", "VARCHAR(10) DEFAULT 'manual'"),
    ("message_templates", "is_system", "BOOLEAN DEFAULT 0"),
    ("message_logs", "image_url", "VARCHAR(300)"),
    ("message_logs", "template_type", "VARCHAR(30)"),
    ("message_logs", "scheduled_at", "DATETIME"),
    # ب-٦: the visit an after-care message belongs to.
    ("message_logs", "visit_id", "INTEGER"),
    # ب-٨: referral to a doctor (inside the clinic or outside it).
    ("referrals", "to_doctor_id", "INTEGER"),
    ("referrals", "external_doctor_id", "INTEGER"),
    ("referrals", "on_rx", "BOOLEAN DEFAULT 0"),
    ("message_logs", "sent_at", "DATETIME"),
    ("message_logs", "direction", "VARCHAR(3) DEFAULT 'out'"),
    ("patients", "wa_opt_out", "BOOLEAN DEFAULT 0"),
    ("patients", "own_phone", "VARCHAR(20)"),
    ("visit_services", "invoice_id", "INTEGER"),
    ("payments", "shift_id", "INTEGER"),
    ("vaccine_brands", "barcode", "VARCHAR(60)"),
    ("vaccine_brands", "item_code", "VARCHAR(40)"),
    ("vaccine_brands", "min_stock", "INTEGER"),
    ("vaccine_brands", "purchase_unit", "VARCHAR(30)"),
    ("vaccine_brands", "dispense_unit", "VARCHAR(30)"),
    ("vaccine_inventory", "mfg_date", "DATE"),
    ("vaccine_inventory", "receipt_reason", "VARCHAR(20) DEFAULT 'opening'"),
    ("purchase_order_items", "vaccine_brand_id", "INTEGER"),
    ("services", "service_type", "VARCHAR(20) DEFAULT 'other'"),
    ("services", "visit_type", "VARCHAR(30)"),
    ("services", "duration_minutes", "INTEGER"),
    ("services", "cost", "FLOAT"),
    ("services", "needs_doctor", "BOOLEAN DEFAULT 1"),
    ("services", "needs_device", "BOOLEAN DEFAULT 0"),
    ("services", "needs_report", "BOOLEAN DEFAULT 0"),
    ("services", "needs_consumables", "BOOLEAN DEFAULT 0"),
    # A department's own «too long here» figure, in minutes. Empty on every
    # unit: no limit, nothing flagged.
    ("care_units", "max_stay_minutes", "INTEGER"),
    # Whether a service's price includes the drug and supplies used to give
    # it. Empty on every service: «not said yet», charged separately.
    ("services", "supplies_mode", "VARCHAR(10)"),
    # The emergency line's drug or supply, once charged — its own line when
    # the service does not include it — and the stock it took.
    ("emergency_orders", "item_invoice_item_id", "INTEGER"),
    ("emergency_orders", "stock_movement_id", "INTEGER"),
    ("services", "needs_booking", "BOOLEAN DEFAULT 0"),
    ("services", "needs_approval", "BOOLEAN DEFAULT 0"),
    ("services", "can_standalone", "BOOLEAN DEFAULT 1"),
    ("services", "can_add_during_visit", "BOOLEAN DEFAULT 1"),
    # Which part of the bill a service is totalled under. Nullable on purpose:
    # every existing row answers from its category (`Service.section_key`), so
    # a working clinic gets a correct summary the day it upgrades without
    # anybody labelling three hundred services first.
    ("services", "invoice_section", "VARCHAR(30)"),
    ("services", "device_id", "INTEGER"),
    ("store_items", "purchase_unit", "VARCHAR(40)"),
    ("store_items", "units_per_purchase", "INTEGER DEFAULT 1"),
    ("message_templates", "delay_days", "INTEGER DEFAULT 0"),
    ("message_templates", "delay_hours", "INTEGER DEFAULT 0"),
    ("message_templates", "send_hour", "INTEGER"),
    # The age band a schedule applies to, as numbers the program chooses by.
    ("vaccine_schedule_templates", "brand_id", "INTEGER"),
    ("vaccine_schedule_templates", "requires_previous_doses", "VARCHAR(10)"),
    ("vaccine_schedule_templates", "first_gap_min_days", "INTEGER"),
    ("vaccine_schedule_templates", "first_gap_max_days", "INTEGER"),
    # Bexsero by the Egyptian leaflet (26 Nov 2026): intervals and the gap
    # between the first two doses in calendar months, and the booster's last
    # day. Blank on every other schedule, which therefore reads as before.
    ("vaccine_schedule_templates", "first_gap_min_months", "INTEGER"),
    ("vaccine_schedule_templates", "first_gap_max_months", "INTEGER"),
    ("vaccine_schedule_doses", "min_interval_months", "INTEGER"),
    ("vaccine_schedule_doses", "latest_age_months", "INTEGER"),
    ("vaccine_schedule_doses", "latest_after_months", "INTEGER"),
    ("vaccine_schedule_templates", "previous_doses_min", "INTEGER"),
    ("vaccine_schedule_templates", "previous_doses_max", "INTEGER"),
    ("vaccine_schedule_templates", "match_age_on", "VARCHAR(8) DEFAULT 'start'"),
    ("vaccine_schedule_templates", "starts_fresh", "BOOLEAN DEFAULT 0 NOT NULL"),
    ("vaccine_schedule_templates", "needs_review", "BOOLEAN DEFAULT 0 NOT NULL"),
    ("vaccine_schedule_templates", "start_age_min_months", "INTEGER"),
    ("vaccine_schedule_templates", "start_age_max_months", "INTEGER"),
    ("vaccine_schedule_templates", "source", "VARCHAR(20) DEFAULT 'custom'"),
    ("vaccine_schedule_templates", "is_seeded", "BOOLEAN DEFAULT 0"),
    ("patients", "archived_at", "DATETIME"),
    ("patients", "archive_reason", "VARCHAR(20)"),
    ("expenses", "recur_start", "DATE"),
    ("expenses", "recur_end", "DATE"),
    ("users", "is_super_admin", "BOOLEAN DEFAULT 0"),
    ("store_documents", "supplier_ref", "VARCHAR(60)"),
    ("store_documents", "due_date", "DATE"),
    ("store_documents", "payment_terms", "VARCHAR(12)"),
    ("named_discounts", "scope", "VARCHAR(20) DEFAULT 'all'"),
    ("vaccine_brands", "catch_up_notes", "TEXT"),
    ("vaccine_brands", "price_policy", "VARCHAR(10) DEFAULT 'manual'"),
    ("vaccine_brands", "margin_percent", "FLOAT"),
    ("store_items", "price_policy", "VARCHAR(10) DEFAULT 'manual'"),
    ("store_items", "margin_percent", "FLOAT"),
    ("store_items", "item_code", "VARCHAR(40)"),
    ("message_templates", "occasion_date", "DATE"),
    ("message_templates", "repeat_rule", "VARCHAR(10) DEFAULT 'once'"),
    ("message_templates", "last_enqueued_on", "DATE"),
    ("message_logs", "template_id", "INTEGER"),
    # Delivery receipts are matched to their message by this id.
    ("message_logs", "provider_msg_id", "VARCHAR(120)"),
    # Links a retry back to the failure it is a second attempt at.
    ("message_logs", "retry_of", "INTEGER"),
    # Whether an import's money may appear in the clinic's money screens.
    ("import_batches", "count_money", "BOOLEAN DEFAULT 0"),
    ("named_discounts", "service_id", "INTEGER"),
    ("named_discounts", "same_doctor", "BOOLEAN DEFAULT 1"),
    ("named_discounts", "family_wide", "BOOLEAN DEFAULT 1"),
    ("named_discounts", "auto_apply", "BOOLEAN DEFAULT 1"),
    # Whether a discount's named member list replaces its rule or tops it up.
    # 0 is the safe default and the same one the model carries: an existing
    # clinic's discounts keep reaching exactly who they reached before.
    ("named_discounts", "members_only", "BOOLEAN DEFAULT 0"),
    ("vaccine_brand_doses", "is_booster", "BOOLEAN DEFAULT 0"),
    ("patient_vaccines", "outside_place", "VARCHAR(160)"),
    ("patient_attachments", "investigation_id", "INTEGER"),
    ("patient_attachments", "source", "VARCHAR(20) DEFAULT 'upload'"),
    ("patient_attachments", "linked_by", "INTEGER"),
    ("patient_attachments", "linked_at", "DATETIME"),
    ("patient_attachments", "remote_key", "VARCHAR(80)"),
    ("parent_requests", "booking_request_id", "INTEGER"),
    ("parent_requests", "vaccine_id", "INTEGER"),
    ("parent_requests", "lead_id", "INTEGER"),
    ("parent_requests", "pay_method", "VARCHAR(10)"),
    ("parent_requests", "pay_ref", "VARCHAR(40)"),
    ("parent_requests", "pay_amount", "FLOAT"),
    ("parent_requests", "pay_state", "VARCHAR(8)"),
    ("parent_requests", "pay_at", "DATETIME"),
    ("parent_requests", "pay_by", "INTEGER"),
    ("parent_requests", "pay_decided_at", "DATETIME"),
    ("patient_credits", "booking_request_id", "INTEGER"),
    ("parent_readings", "spo2", "INTEGER"),
    ("parent_readings", "symptoms", "VARCHAR(400)"),
    ("parent_readings", "glucose", "VARCHAR(120)"),
    ("parent_readings", "seizures", "VARCHAR(60)"),
    ("drugs", "needs_review", "BOOLEAN DEFAULT 0"),
    ("drugs", "added_by_id", "INTEGER"),
    ("drugs", "reviewed_by_id", "INTEGER"),
    ("drugs", "reviewed_at", "DATETIME"),
    ("drugs", "details_source", "TEXT"),
    ("visits", "channel", "VARCHAR(12) DEFAULT 'clinic'"),
    ("visits", "decision", "VARCHAR(16)"),
    ("visits", "based_on_id", "INTEGER"),
    # What the family was told on the way out — GAHAR ICD.05 evidence 5.
    # Two columns because «تعالى بعد أسبوعين» and «تعالى فوراً لو سخن» are two
    # instructions and only one has a date. Both nullable with no default:
    # every consultation recorded before this existed truthfully said nothing,
    # and a default would put a follow-up in a child's record nobody asked for.
    # The bag a reading was taken to watch — GAHAR ICD.21 evidence 4. On the
    # observations table, which every ward already has rows in, so it must
    # reach an existing clinic rather than only a fresh install. Nullable and
    # null for every reading ever taken: almost no observation is a
    # transfusion's.
    ("observations", "transfusion_id", "INTEGER"),
    ("visits", "followup_due", "DATE"),
    ("visits", "followup_instructions", "TEXT"),
    ("conversations", "topic", "VARCHAR(16)"),
    # Who takes a conversation (CONNECTHUB_PLAN.md م٥). NULL on every
    # existing thread: nothing suggested, handed over by a person, never
    # escalated — exactly as before.
    ("conversations", "suggested_to", "INTEGER"),
    ("conversations", "assigned_by", "VARCHAR(10)"),
    ("conversations", "escalated_at", "DATETIME"),
    ("drugs", "trade_name_ar", "VARCHAR(160)"),
    ("drugs", "route", "VARCHAR(20)"),
    # Which granularity a period is. Existing rows are months, and the default
    # says so — a clinic that already closed January must not find it
    # unlabelled after an upgrade.
    ("accounting_periods", "kind", "VARCHAR(10) DEFAULT 'month'"),
    # Which import created this vaccination record, so an import can be undone
    # exactly and a doctor can see which doses came from the old program.
    ("patient_vaccines", "import_batch_id", "INTEGER"),
    # A face on the About page. The table shipped one version before the
    # column did, so a clinic that already upgraded once has the table and
    # not this.
    ("about_people", "photo", "VARCHAR(255)"),
    ("about_people", "user_id", "INTEGER"),
    # The day a line's work was done, which an eleven-night stay needs and a
    # walk-in does not. NULL on every line written before it, and that is the
    # honest answer for them: nobody recorded a date, and the display falls
    # back to the invoice's without claiming otherwise.
    ("invoice_items", "service_date", "DATE"),
    # Private, hospital or emergency — a price and a fee, not a label. NULL
    # on every case booked before it, which is the true answer: nobody said,
    # and they price at the doctor's ordinary rate exactly as they did.
    ("operations", "case_type", "VARCHAR(30)"),
    # The anaesthesia line, when the clinic bills it separately. Its own
    # column because the two lines are owed to two different people.
    ("operations", "anaesthesia_item_id", "INTEGER"),
    # Recovery and going home. Stamps rather than statuses, so ``status``
    # keeps meaning what the billing query already reads it to mean.
    ("operations", "recovery_at", "DATETIME"),
    ("operations", "discharged_at", "DATETIME"),
    ("operations", "discharged_by", "INTEGER"),
    ("operations", "discharge_note", "TEXT"),
    ("operations", "followup_needed", "BOOLEAN"),
    ("operations", "followup_on", "DATE"),
    ("operations", "instructions_sent_at", "DATETIME"),
    ("services", "post_op_instructions", "TEXT"),
    ("services", "followup_days", "INTEGER"),
    # Which consent covers this operation, and how long a consent stands.
    # Both NULL on everything already recorded, and both mean "nobody said" —
    # an unlinked case is one nobody linked, not one with no consent, and a
    # consent with no expiry is one whose clinic never set one.
    ("operations", "consent_id", "INTEGER"),
    ("consents", "valid_until", "DATE"),
    # Which care rule wrote a line, so the next posting corrects it instead
    # of adding a second one. NULL on every line ever written, which is right:
    # none of them was written by a rule.
    ("invoice_items", "care_charge_id", "INTEGER"),
    # Which rota a duty is on, and whether the person was in the building.
    # ``role`` is NULL on every duty already rostered — general cover, which
    # is what they were — and ``cover`` defaults to being here, because
    # on-call did not exist when they were written.
    ("duties", "role", "VARCHAR(30)"),
    ("duties", "cover", "VARCHAR(10) DEFAULT 'present'"),
    # What a night at home pays. NULL is "nobody decided", never "the same as
    # being here".
    ("duty_slots", "on_call_rate", "FLOAT"),
    ("duty_rates", "on_call_amount", "FLOAT"),
    # Which side, marked by whom — the never-event one. NULL on every case
    # booked before it, and the checklist box for it is then unticked, which
    # is the true reading: nobody recorded a site.
    ("operations", "site_side", "VARCHAR(16)"),
    ("operations", "site_note", "VARCHAR(160)"),
    ("operations", "site_marked_by", "INTEGER"),
    ("operations", "site_marked_at", "DATETIME"),
    # Blood: whether it is needed, and whether it is actually reserved. Two
    # facts, because "nobody asked" and "none needed" must not be one column.
    ("operations", "blood_needed", "BOOLEAN"),
    ("operations", "blood_units", "INTEGER"),
    ("operations", "blood_reserved_at", "DATETIME"),
    ("operations", "blood_reserved_by", "INTEGER"),
    # Who confirmed this child is this child, and who from the family stood
    # there. NULL on every case booked before it — and the true reading is
    # then "nobody recorded it", which is what the checklist box now says
    # instead of whatever somebody ticked.
    ("operations", "identity_checked_by", "INTEGER"),
    ("operations", "identity_checked_at", "DATETIME"),
    ("operations", "identity_with", "VARCHAR(20)"),
    ("operations", "identity_with_name", "VARCHAR(120)"),
    ("operations", "identity_matched", "VARCHAR(120)"),
    # Whether this case waits on investigations, and which ones. NULL is
    # "nobody has said" and never "none needed" — the same pair the blood
    # columns keep apart, on a question where the difference is a child
    # anaesthetised before somebody read the result.
    ("operations", "workup_needed", "BOOLEAN"),
    ("visit_investigations", "operation_id", "INTEGER"),
    # What this case needs beyond what every case gets (SAS.06 ح). NULL is
    # "nobody asked"; "standard" is somebody deciding this case needs nothing
    # extra, which is a different answer and the commonest one.
    ("operations", "infection_precautions", "VARCHAR(60)"),
    ("operations", "infection_note", "VARCHAR(160)"),
    ("operations", "infection_empiric", "BOOLEAN"),
    ("operations", "infection_noted_by", "INTEGER"),
    ("operations", "infection_noted_at", "DATETIME"),
    # Whether this case needs anything beyond what the room always has, and
    # who checked (SAS.06 ب). NULL is "nobody asked". The items themselves are
    # a new table — `operation_equipment` — which `db.create_all` creates and
    # which therefore needs no entry here.
    ("operations", "equipment_needed", "BOOLEAN"),
    ("operations", "equipment_checked_by", "INTEGER"),
    ("operations", "equipment_checked_at", "DATETIME"),
    # What a procedure needs in the room, written once against the service.
    ("services", "equipment_list", "TEXT"),
    # Whether this case implants anything (SAS.06 ز / SAS.11). NULL is
    # "nobody asked"; False is "this case implants nothing", which is nearly
    # every case on a children's list. The implants themselves are a new
    # table — `operation_implants` — which `db.create_all` creates.
    ("operations", "implants_needed", "BOOLEAN"),
    # Who accepted a booking outside the surgeon's privileges, and why
    # (SAS.02 أ). The *check* is derived and needs no column; only the
    # exception is a fact the program cannot work out for itself.
    ("operations", "privilege_ack_by", "INTEGER"),
    ("operations", "privilege_ack_at", "DATETIME"),
    ("operations", "privilege_ack_reason", "VARCHAR(200)"),
    # The two ends of the clock the standard names (SAS.02 هـ, evidence 5):
    # "starting with the patient's call and ending with the room being
    # cleaned". The middle of the chain was already here.
    ("operations", "called_at", "DATETIME"),
    ("operations", "called_by", "INTEGER"),
    ("operations", "called_to", "VARCHAR(120)"),
    ("operations", "cleaned_at", "DATETIME"),
    ("operations", "cleaned_by", "INTEGER"),
    # Postponed is not cancelled (SAS.02, evidence 4). Derived from this link
    # rather than a fifth status, because `status` is read by name across the
    # codebase and a new word there would change what every one of those
    # places means.
    ("operations", "postponed_to_id", "INTEGER"),
    # The physician's signature on the count sheet (SAS.09 evidence 3). The
    # counts are a new table and need no entry; these two sit on an old one.
    ("operations", "counts_signed_by", "INTEGER"),
    ("operations", "counts_signed_at", "DATETIME"),
    # What the booking expects of the anaesthetic — the scheduling fact that
    # decides whether the case needs an anaesthetist at all. Not the plan's
    # own `kind`, which is what the anaesthetist intends to do.
    ("operations", "anaesthesia_kind", "VARCHAR(12)"),
    # When the scan was actually done, and by whom. Imaging shares the order
    # table with the lab and shared its *state*, but never had its own event:
    # the only way to move an echo along was to stamp it as a drawn sample.
    ("visit_investigations", "performed_at", "DATETIME"),
    ("visit_investigations", "performed_by", "INTEGER"),
    # **Where a test is being done**, and the default that makes an upgrade
    # change nothing: every catalogue entry reads «we do it here» and every
    # order already written reads «here», which is exactly how they behave
    # today. A clinic says «ما عندناش إيكو» once, on its own screen.
    ("investigations", "in_house", "BOOLEAN DEFAULT 1"),
    ("visit_investigations", "done_outside", "BOOLEAN DEFAULT 0"),
    ("visit_investigations", "outside_place", "VARCHAR(160)"),
    ("prescription_investigations", "done_outside", "BOOLEAN DEFAULT 0"),
    # **Who explained it, and that they signed.** GAHAR PCC.08's third item of
    # evidence. NULL on every consent already on file, which reads as «nobody
    # has signed as the doctor» — true of them, and deliberately not a reason
    # to stop trusting a document that was correct when it was taken.
    ("consents", "physician_id", "INTEGER"),
    ("consents", "physician_signed_at", "DATETIME"),
    ("consents", "physician_signature_file", "VARCHAR(255)"),
    # **Whether accounts have been through the bill**, which is a different
    # question from whether the money arrived — see `app.utils.invoice_signoff`.
    # NULL on every invoice already raised, and NULL reads as «draft», which
    # is what they have always been.
    ("invoices", "review_state", "VARCHAR(10)"),
    ("invoices", "review_by", "INTEGER"),
    ("invoices", "review_at", "DATETIME"),
    ("invoices", "review_note", "VARCHAR(255)"),
    # «ما يتأرشفش» — استثناء ملف بعينه من الأرشفة. فاضي على كل ملف قديم،
    # وده الصح: محدّش قال عنه حاجة.
    ("patients", "archive_exempt", "BOOLEAN"),
    ("patients", "archive_exempt_by", "INTEGER"),
    ("patients", "archive_exempt_at", "DATETIME"),
    # `SAS.20` — الإفاقة بعد تخدير: الأدوية والسوايل والدم **اللي اتدّوا في
    # الإفاقة**، والمعايير اتحقّقت ولا لأ. فاضيين على كل سجل قديم، وده
    # الصح: محدّش سأل السؤال ده لسه.
    ("sedation_records", "recovery_drugs", "TEXT"),
    ("sedation_records", "recovery_fluids_in_ml", "INTEGER"),
    ("sedation_records", "recovery_fluids_out_ml", "INTEGER"),
    ("sedation_records", "recovery_blood", "VARCHAR(200)"),
    ("sedation_records", "recovery_criteria_met", "BOOLEAN"),
    # `SAS.05` — مين كان مع الطفل وهو بيتعلّم، والعلامة الموحّدة، والإجراءات
    # المعفاة. فاضيين على كل عملية وخدمة قديمة: محدّش سأل لسه.
    ("operations", "site_with", "VARCHAR(20)"),
    ("operations", "site_unified", "BOOLEAN"),
    ("services", "site_mark_exempt", "BOOLEAN"),
    # The anaesthetist's privilege (SAS.16, evidence 3): a privilege scoped
    # to a kind of anaesthetic rather than to a procedure. NULL on every row
    # already written, which is what those rows are — a surgeon's scope.
    ("clinical_privileges", "anaesthesia_kind", "VARCHAR(12)"),
    # Who accepted an anaesthetic given outside the anaesthetist's
    # privileges, and why. The check itself is derived and needs no column,
    # exactly as the surgeon's is.
    ("operations", "anaesthesia_ack_by", "INTEGER"),
    ("operations", "anaesthesia_ack_at", "DATETIME"),
    ("operations", "anaesthesia_ack_reason", "VARCHAR(200)"),
    # `SAS.11` — the implant's entry on the hospital's list (a), who fitted
    # it (c), and the discharge instructions given (h). Empty on every
    # implant already recorded: nobody was asked.
    ("operation_implants", "device_id", "INTEGER"),
    ("operation_implants", "technician", "VARCHAR(120)"),
    ("operation_implants", "technician_external", "BOOLEAN"),
    ("operation_implants", "instructions_given_at", "DATETIME"),
    ("operation_implants", "instructions_given_by", "INTEGER"),
    # The developer's account (a door the owner opens). False on every user
    # already there: nobody is a support account until the owner makes one.
    ("users", "is_vendor", "BOOLEAN DEFAULT 0"),
    # Whether this doctor approves booking requests too, or leaves them to
    # the desk. Empty on every doctor already there: the clinic's rule
    # (`booking_requests.policy_for`) until they say otherwise.
    ("users", "booking_approval", "VARCHAR(10)"),
    # A booking request's emergency mark and the conversation it came from.
    # Empty on every request already there: nobody said, and the program's
    # guess from the family's words stands; none came from the inbox.
    ("booking_requests", "urgent_mark", "VARCHAR(4)"),
    ("booking_requests", "urgent_by", "INTEGER"),
    ("booking_requests", "urgent_at", "DATETIME"),
    ("booking_requests", "conversation_key", "VARCHAR(64)"),
    # What the program suggested when a request was booked, and what the desk
    # did with it (stage five's measure). Empty on every request booked
    # before: nothing was recorded then, and nothing is made up now.
    ("booking_requests", "suggested_doctor_id", "INTEGER"),
    ("booking_requests", "suggested_date", "DATE"),
    ("booking_requests", "suggested_time", "VARCHAR(5)"),
    ("booking_requests", "suggestion_outcome", "VARCHAR(8)"),
    # ConnectHub, stage one: the lead a request was made from, and the
    # campaign that brought the family. Old requests had neither.
    ("booking_requests", "lead_id", "INTEGER"),
    ("booking_requests", "campaign", "VARCHAR(80)"),
    # ConnectHub, stage two: one log for every channel. Old rows have no
    # channel and are WhatsApp; they have no contact, event or reply either.
    ("message_logs", "channel", "VARCHAR(16)"),
    ("message_logs", "contact_id", "INTEGER"),
    ("message_logs", "event", "VARCHAR(16)"),
    ("message_logs", "reply_to", "VARCHAR(120)"),
    # Cost centres. Empty on every row already there: a journal line posted
    # before centres existed belongs to none, and the report says so rather
    # than guessing; an expense, a service and an invoice line likewise.
    ("journal_lines", "cost_centre_id", "INTEGER"),
    ("invoice_items", "cost_centre_id", "INTEGER"),
    ("expenses", "cost_centre_id", "INTEGER"),
    ("services", "cost_centre_id", "INTEGER"),
    ("stock_movements", "cost_centre_id", "INTEGER"),
    # GAHAR MMS.04 / GSR.19 — the lot and expiry of a medicine's box, at
    # receipt (optional) and on an issue when a lot was picked. Empty on every
    # movement recorded before.
    ("stock_movements", "lot_number", "VARCHAR(60)"),
    ("stock_movements", "expiry_date", "DATE"),
    ("prescription_items", "lot_number", "VARCHAR(60)"),
    # GAHAR ICD.10 دليل ٤ — فرز السقوط في العيادة: الزيارة اللي اتعمل فيها،
    # والمعايير اللي انطبقت بكلام المستشفى. فاضيين على كل تقييم داخلي.
    ("risk_assessments", "visit_id", "INTEGER"),
    ("risk_assessments", "criteria", "TEXT"),
    # The survey after a stay, and its money side; and why a family left
    # against advice. Empty on every row already there: nobody was asked.
    ("feedback", "finance_rating", "INTEGER"),
    ("feedback", "concerns", "VARCHAR(255)"),
    # The clinic's own survey questions' answers. Empty on every survey sent
    # before there were any — which is what they are.
    ("feedback", "answers", "TEXT"),
    # «الاستبيان حسب الخدمة» (WEBSITE_PLAN م-٢٢): which kinds of service a
    # question of the clinic's own is asked after. Empty on every question
    # already there — asked after every visit, as it was.
    ("survey_questions", "service_keys", "VARCHAR(255)"),
    ("feedback", "outside_state", "VARCHAR(12)"),
    ("feedback", "admission_id", "INTEGER"),
    ("feedback", "emergency_visit_id", "INTEGER"),
    ("feedback", "cost_centre_id", "INTEGER"),
    # «إدارة موقعك» (WEBSITE_PLAN م-٢): the family's consent to publish their
    # comment, the name they chose to show, and the clinic's «اعرضه». False
    # and empty on every rating already there — nobody was asked yet.
    ("feedback", "publish_ok", "BOOLEAN DEFAULT 0"),
    ("feedback", "publish_name", "VARCHAR(30)"),
    ("feedback", "site_shown", "BOOLEAN DEFAULT 0"),
    ("admissions", "leave_reason", "VARCHAR(40)"),
    ("admissions", "leave_note", "VARCHAR(255)"),
    ("emergency_visits", "leave_reason", "VARCHAR(40)"),
    ("emergency_visits", "leave_note", "VARCHAR(255)"),
    # الـ walk-in: جاي ينفّذ علاج بس. فاضي في كل حضور قديم.
    ("emergency_visits", "treatment_only", "BOOLEAN"),
    # «ليه العربي فى الشاشة الانجليزي» — the place's name in English, beside
    # the one it has. Empty everywhere until the program's own names are
    # filled (`ward_plan.fill_english_names`) or somebody types one.
    ("care_units", "name_en", "VARCHAR(80)"),
    ("care_spaces", "name_en", "VARCHAR(60)"),
    ("care_beds", "name_en", "VARCHAR(40)"),
    # The stay an admission consent was signed for (bed map, the guardian's
    # signature at the bedside). Empty on every consent written before.
    ("consents", "admission_id", "INTEGER"),
    # What the payer pays on each line, kept apart from the cashier's own
    # discounts (`InvoiceItem.payer_amount`). Empty on every line billed
    # before; those read as they always did.
    ("invoice_items", "payer_amount", "FLOAT"),
    # Prior approvals (`utils/approvals.py`): which rule asks for one, and on
    # each bill line the approval it is covered under or the flag that it has
    # none. Empty on everything before.
    ("payer_contract_rules", "needs_approval", "BOOLEAN"),
    ("invoice_items", "approval_id", "INTEGER"),
    ("invoice_items", "approval_needed", "BOOLEAN"),
    # What the family carries on a contract, and why a line is theirs
    # (`utils/contract_terms`). Empty is «no limit» and «covered as the rule
    # says» — every bill already written reads as it did.
    ("payer_contracts", "deductible_year", "FLOAT"),
    ("payer_contracts", "ceiling_year", "FLOAT"),
    ("invoice_items", "cover_note", "VARCHAR(16)"),
    ("invoice_items", "cover_cut", "FLOAT"),
    ("invoices", "deductible_taken", "FLOAT"),
    # Why a file is on hold: the account, or the family (`models/patient_flag`).
    # Empty on every flag raised before, which read as account ones.
    ("patient_flags", "kind", "VARCHAR(10)"),
    # The lab's critical-value acts, and what a scan gave the child
    # (`utils/lab_critical`, `utils/radiation`). All empty until written.
    ("visit_investigations", "critical_manual", "VARCHAR(200)"),
    ("visit_investigations", "critical_called_at", "DATETIME"),
    ("visit_investigations", "critical_called_by", "INTEGER"),
    ("visit_investigations", "critical_called_to", "VARCHAR(120)"),
    ("visit_investigations", "critical_call_method", "VARCHAR(12)"),
    ("visit_investigations", "critical_read_back", "BOOLEAN"),
    ("visit_investigations", "dose_kind", "VARCHAR(10)"),
    ("visit_investigations", "dose_value", "FLOAT"),
    ("visit_investigations", "contrast_agent", "VARCHAR(80)"),
    ("visit_investigations", "contrast_route", "VARCHAR(10)"),
    ("visit_investigations", "contrast_ml", "FLOAT"),
    ("visit_investigations", "contrast_reaction", "VARCHAR(10)"),
    ("visit_investigations", "contrast_note", "VARCHAR(200)"),
    ("visit_investigations", "exposure_by", "INTEGER"),
    ("investigations", "modality", "VARCHAR(10)"),
    ("investigations", "dose_ref_kind", "VARCHAR(10)"),
    ("investigations", "dose_ref_value", "FLOAT"),
    ("investigations", "dose_ref_unit", "VARCHAR(12)"),
    ("visit_investigations", "dose_unit", "VARCHAR(12)"),
    # «Paid, go ahead» on a non-urgent emergency child (`utils/er_pay_first`).
    ("emergency_visits", "pay_cleared_at", "DATETIME"),
    ("emergency_visits", "pay_cleared_by", "INTEGER"),
    # A claim sending again what a payer refused (`utils/claims_desk`).
    ("claims", "resubmission_of_id", "INTEGER"),
    # The approval letter, the waiting policy, the suggested deposit.
    ("insurance_approvals", "letter_file", "VARCHAR(80)"),
    ("payer_contracts", "approval_policy", "VARCHAR(10)"),
    ("payer_contract_terms", "deposit_amount", "FLOAT"),
    # «رسم المخ الى بيحتاج حجز ونوم» — a device study booked for a day and an
    # hour, with what the family must do before it. Empty on every order.
    ("visit_investigations", "booked_for", "DATETIME"),
    ("visit_investigations", "booking_note", "VARCHAR(160)"),
    ("visit_investigations", "booked_by", "INTEGER"),
    # Which device performs a diagnostic test, and whether it is booked
    # rather than done on the spot. Empty on every test until the clinic says.
    ("investigations", "device_id", "INTEGER"),
    ("investigations", "needs_booking", "BOOLEAN"),
    # The order a device study answers, and the stay it was done on — a study
    # at a bedside is not a clinic visit. Empty on every study already kept.
    ("device_studies", "order_id", "INTEGER"),
    ("device_studies", "admission_id", "INTEGER"),
    # «مش مفتوح ان المعمل يدخلها او يغيراها بايده» — a range typed on the
    # test's own page, and the approved row a hand correction stands in for.
    # Empty on every imported row; see `utils/lab_hand.py`.
    ("lab_ranges", "manual", "BOOLEAN DEFAULT 0"),
    ("lab_ranges", "replaces_id", "INTEGER"),
    ("lab_ranges", "entered_by", "INTEGER"),
    # «توقيف تحليل» said in words: why, when and by whom. Empty on every
    # test stopped before by unticking «شغّال».
    ("investigations", "stopped_reason", "VARCHAR(200)"),
    ("investigations", "stopped_at", "DATETIME"),
    ("investigations", "stopped_by", "INTEGER"),
    # What one run of a test costs the lab, typed by the lab — beside the
    # price it is charged at. And when an order's consumables left the lab's
    # store, so a result typed, cleared and typed again takes them once.
    ("investigations", "cost", "FLOAT"),
    ("visit_investigations", "consumed_at", "DATETIME"),
    # GAHAR DAS.14/15/22 — the urgent mark on an order, and the sample's
    # reception at the lab. Empty on every order already written: nobody
    # said urgent, and nobody recorded the reception.
    ("visit_investigations", "urgent", "BOOLEAN"),
    ("visit_investigations", "received_at", "DATETIME"),
    ("visit_investigations", "received_by", "INTEGER"),
    ("visit_investigations", "received_note", "VARCHAR(200)"),
    # GAHAR DAS.20 — who reviewed and released a lab result, and when. Empty
    # on every result already written, and asked for only where the hospital
    # switches verification on.
    ("visit_investigations", "verified_at", "DATETIME"),
    ("visit_investigations", "verified_by", "INTEGER"),
    # GAHAR DAS.13/15 (د) — a sample sent to a referral laboratory, and the
    # laboratory a test is sent to. Empty on everything already written.
    ("visit_investigations", "sent_lab_id", "INTEGER"),
    ("visit_investigations", "sent_at", "DATETIME"),
    ("visit_investigations", "sent_by", "INTEGER"),
    ("visit_investigations", "sent_batch", "VARCHAR(24)"),
    ("visit_investigations", "returned_at", "DATETIME"),
    ("investigations", "referral_lab_id", "INTEGER"),
    # GAHAR DAS.21/22 — a late result: who was told of the delay, and why
    # it was late. Empty on everything already written.
    ("visit_investigations", "delay_told_at", "DATETIME"),
    ("visit_investigations", "delay_told_to", "VARCHAR(120)"),
    ("visit_investigations", "delay_told_by", "INTEGER"),
    ("visit_investigations", "delay_reason", "VARCHAR(200)"),
    # GAHAR DAS.24 — the point-of-care meter a bedside reading was taken on.
    # Empty on every reading already charted.
    ("observations", "poct_device_id", "INTEGER"),
    # GAHAR ICD.19 (ج-٦) — difficulties met telling a doctor of a critical
    # result. Empty on every call already recorded.
    ("visit_investigations", "critical_difficulty", "VARCHAR(200)"),
    # GAHAR ACT.03 (و) — a child received before they were identified, and a
    # birth date worked out from an estimated age. Empty on every child
    # registered the usual way.
    ("patients", "identity_provisional", "BOOLEAN"),
    ("patients", "dob_estimated", "BOOLEAN"),
    # GAHAR DAS.20 (هـ) — how long the laboratory keeps a test's tube. Empty
    # on every test already defined: no date until the laboratory writes one.
    ("investigations", "keep_days", "INTEGER"),
    # What a referral laboratory charged for a sample, copied from its price
    # list when the sample was sent. Empty on everything already sent.
    ("visit_investigations", "sent_cost", "FLOAT"),
    # The line of a test a specialty's lab alert watches, where the test is
    # answered line by line. Empty on every alert already set.
    ("panel_alert_rules", "analyte_id", "INTEGER"),
    # A child sent from a clinic visit to the hospital's own emergency
    # department, and why. Empty on every attendance already open or closed.
    ("emergency_visits", "from_visit_id", "INTEGER"),
    ("emergency_visits", "sent_reason", "TEXT"),
    # **The delta check** — how far a result may move from the child's last
    # one before somebody looks twice (`utils/lab_delta`). The laboratory's
    # own figures; empty, nothing is compared — an upgraded clinic sees no
    # flag until it writes one.
    ("lab_analytes", "delta_abs", "FLOAT"),
    ("lab_analytes", "delta_pct", "FLOAT"),
    ("lab_analytes", "delta_days", "INTEGER"),
    # What the result was compared with, kept on it like its range is.
    ("lab_result_values", "delta_prev", "FLOAT"),
    ("lab_result_values", "delta_prev_at", "DATETIME"),
    ("lab_result_values", "delta_hit", "BOOLEAN"),
    # **Calculated results** (`utils/lab_calc`): the formula the laboratory
    # chose for an analyte and which of the test's analytes feed it; and on
    # the value, that it was worked out rather than typed.
    ("lab_analytes", "formula", "VARCHAR(30)"),
    ("lab_analytes", "formula_inputs", "TEXT"),
    ("lab_result_values", "calculated", "BOOLEAN"),
    # The order the laboratory's reflex rule wrote (`utils/lab_reflex`).
    ("visit_investigations", "reflex_of", "INTEGER"),
    # A culture, answered with what grew (`models/micro`) — the lab's tick.
    ("investigations", "is_culture", "BOOLEAN"),
    # What infection control advises when an alert organism grows (`ipc`).
    ("micro_organisms", "precaution", "VARCHAR(20)"),
    # GAHAR IPC.12 — the airborne isolation room, and the precautions in
    # force on a stay.
    ("care_spaces", "is_aiir", "BOOLEAN"),
    # GAHAR IPC.07 — respiratory symptoms at triage, and the designated area.
    ("emergency_visits", "resp_symptoms", "BOOLEAN"),
    ("emergency_visits", "resp_mask", "BOOLEAN"),
    ("care_spaces", "is_respiratory", "BOOLEAN"),
    ("admissions", "precautions", "VARCHAR(60)"),
    ("admissions", "precautions_empiric", "BOOLEAN"),
    ("admissions", "precautions_note", "VARCHAR(160)"),
    ("admissions", "precautions_by", "INTEGER"),
    ("admissions", "precautions_at", "DATETIME"),
    # The file a merged file's history went to (`models/patient_merge`).
    ("patients", "merged_into", "INTEGER"),
    # GAHAR MMS.13 — the prepared dose's label: the diluent, the beyond-use
    # time and any caution, as the preparer wrote them.
    ("dose_preps", "diluent", "VARCHAR(120)"),
    ("dose_preps", "beyond_use", "DATETIME"),
    ("dose_preps", "caution", "VARCHAR(160)"),
    # GAHAR MMS.11 (e) — a ward order's indication, the most a "when needed"
    # may be given in a day, an infusion's rate, and how many days it runs,
    # each as the doctor wrote it.
    ("medication_orders", "indication", "VARCHAR(160)"),
    ("medication_orders", "max_per_day", "VARCHAR(60)"),
    ("medication_orders", "rate", "VARCHAR(60)"),
    ("medication_orders", "course_days", "INTEGER"),
    # GAHAR MMS.17 (a–e) — whom a medication error was reported to, and the
    # authority's reference.
    ("medication_errors", "informed", "VARCHAR(80)"),
    ("medication_errors", "authority_ref", "VARCHAR(80)"),
    # GAHAR CSS.01 (b) — a critical unit's admission and discharge criteria,
    # in the hospital's words.
    ("care_units", "admit_criteria", "TEXT"),
    ("care_units", "discharge_criteria", "TEXT"),
    # GAHAR ICD.21 — a transfusion reaction reported to the blood bank and
    # quality, to whom and when.
    ("transfusions", "reported_to", "VARCHAR(160)"),
    ("transfusions", "reported_at", "DATETIME"),
    ("transfusions", "reported_by", "INTEGER"),
    # GAHAR PCC.01 — the patient-centred culture committee keeps its minutes
    # beside the quality committee's; which one a meeting belongs to.
    ("quality_meetings", "committee", "VARCHAR(20) DEFAULT 'quality'"),
    # GAHAR DAS.04 (e) — a substituted or additional scan, and who was told.
    ("visit_investigations", "substituted_with", "VARCHAR(160)"),
    ("visit_investigations", "substitution_told", "VARCHAR(160)"),
    ("visit_investigations", "substituted_at", "DATETIME"),
    # GAHAR DAS.14 (h) / ICD.17 ev. 5 — the minimal retesting interval, and
    # why a test was repeated inside it.
    ("investigations", "retest_hours", "INTEGER"),
    ("investigations", "section", "VARCHAR(20)"),
    ("visit_investigations", "repeat_reason", "VARCHAR(200)"),
    ("visit_investigations", "repeat_reason_by", "INTEGER"),
    # Leaving against advice (DAMA / LAMA): the doctor's assessment, the risk
    # and safeguarding judgement and its escalation, the follow-up arranged,
    # and a refusal to sign recorded with a witness.
    ("refusals", "doctor_assessment", "TEXT"),
    ("refusals", "serious_risk", "BOOLEAN"),
    ("refusals", "safeguarding", "BOOLEAN"),
    ("refusals", "escalated_to", "VARCHAR(160)"),
    ("refusals", "escalated_at", "DATETIME"),
    ("refusals", "escalated_by", "INTEGER"),
    ("refusals", "followup_plan", "TEXT"),
    ("refusals", "signature_refused", "BOOLEAN"),
    ("refusals", "witness_name", "VARCHAR(120)"),
    # EFS.09 / EFS.13 — the abduction and disaster drills on the drill record;
    # EFS.06–13 — training by topic; OGM.05 — minutes circulated.
    ("fire_drills", "kind", "VARCHAR(12) DEFAULT 'fire'"),
    ("fire_drills", "scenario", "TEXT"),
    ("fire_drills", "observations", "TEXT"),
    ("fire_drills", "debrief", "TEXT"),
    ("fire_drills", "committee_told_on", "DATE"),
    ("fire_training", "topic", "VARCHAR(12) DEFAULT 'fire'"),
    ("quality_meetings", "circulated_to", "VARCHAR(255)"),
    # CONTRACTS_PLAN.md ع-١ — the card's details and pictures, its renewals,
    # and the decision when an expired card's bill went cash.
    ("patient_coverages", "issue_date", "DATE"),
    ("patient_coverages", "plan_name", "VARCHAR(80)"),
    ("patient_coverages", "holder_name", "VARCHAR(120)"),
    ("patient_coverages", "holder_relation", "VARCHAR(30)"),
    ("patient_coverages", "card_front", "VARCHAR(80)"),
    ("patient_coverages", "card_back", "VARCHAR(80)"),
    ("patient_coverages", "renewed_from_id", "INTEGER"),
    ("patient_coverages", "renewed_by", "INTEGER"),
    ("invoices", "coverage_decision", "VARCHAR(12)"),
    ("invoices", "coverage_decided_by", "INTEGER"),
    ("invoices", "coverage_decided_at", "DATETIME"),
    # Groups inside a contract (CONTRACTS_PLAN.md ع-٦): a rule may be about a
    # group, and may give the family a discount on its own share; a bill line
    # says which group decided it and what that discount came to.
    ("payer_contract_rules", "group_id", "INTEGER"),
    ("payer_contract_rules", "family_discount", "FLOAT"),
    ("invoice_items", "contract_group_id", "INTEGER"),
    ("invoice_items", "group_discount", "FLOAT"),
    ("payer_contracts", "share_before_discount", "BOOLEAN"),
    # The doctor first saw the child (HOSPITAL_PLAN.md ٥‑د).
    ("emergency_visits", "seen_at", "DATETIME"),
    ("emergency_visits", "seen_by_id", "INTEGER"),
    # The research ethics committee allowed a review of past records — the
    # research export reads the whole cohort then (ت-٧). Off on every existing
    # protocol: none was ever approved for it.
    ("research_protocols", "record_review", "BOOLEAN DEFAULT 0"),
    # Where a tube was drawn — the lab, the incubators, intensive care, the
    # emergency procedure room or the ward (LAB_GLAB360_PLAN.md م-٣). Empty on
    # every tube drawn before: it reads as the lab, which is where they were.
    ("visit_investigations", "collected_where", "VARCHAR(16)"),
    # The result to the family after the doctor saw it, and — for a critical
    # result or a sensitive test — after the doctor spoke to them (م-٤).
    ("visit_investigations", "doctor_seen_at", "DATETIME"),
    ("visit_investigations", "doctor_seen_by", "INTEGER"),
    ("visit_investigations", "family_called_at", "DATETIME"),
    ("visit_investigations", "family_called_by", "INTEGER"),
    ("visit_investigations", "family_called_note", "VARCHAR(200)"),
    ("investigations", "sensitive", "BOOLEAN DEFAULT 0"),
    # The partition a child in emergency sits in for a session (a nebuliser,
    # an injection) without being admitted — counted as taken by every screen.
    ("emergency_visits", "place_bed_id", "INTEGER"),
    ("emergency_visits", "placed_at", "DATETIME"),
    # The ER examination sheet: «Admitted» to where, and the doctor whose
    # discharge order the child left on. Empty on every attendance before it,
    # which is true — nobody had said.
    # A claim form's «Policy/Group no» and «Group/Company name» on the card.
    ("patient_coverages", "policy_number", "VARCHAR(60)"),
    ("patient_coverages", "group_name", "VARCHAR(120)"),
    ("emergency_visits", "admitted_to", "VARCHAR(12)"),
    ("emergency_visits", "discharge_doctor_id", "INTEGER"),
    # «تحليل الأسباب» (RCA_PLAN.md): the head of each part of the hospital,
    # and the bone of the fishbone an incident's cause sits on.
    ("cost_centres", "head_id", "INTEGER"),
    ("incidents", "cause_category", "VARCHAR(16)"),
    # The rest of the ready visit (DOCTOR_EASE_PLAN.md ب-١): tests, the
    # family's instructions, the follow-up in days, the panel's template.
    ("visit_templates", "tests", "TEXT"),
    ("visit_templates", "family_instructions", "TEXT"),
    ("visit_templates", "followup_days", "INTEGER"),
    ("visit_templates", "panel_template_id", "INTEGER"),
    # CONTRACTS_PLAN.md ع-٤ / ع-٥: an approval asked for from a visit or a
    # booking, and sent to the payer's approvals desk.
    ("payer_entities", "approvals_email", "VARCHAR(120)"),
    ("payer_entities", "approvals_whatsapp", "VARCHAR(40)"),
    ("insurance_approvals", "visit_id", "INTEGER"),
    ("insurance_approvals", "appointment_id", "INTEGER"),
    ("insurance_approvals", "sent_at", "DATETIME"),
    ("insurance_approvals", "sent_via", "VARCHAR(10)"),
    ("insurance_approvals", "sent_to", "VARCHAR(120)"),
    ("insurance_approvals", "sent_by", "INTEGER"),
    # REPORTS_PLAN.md ت-٤: a saved report that sends itself every week or
    # month (``utils/report_schedule``).
    ("saved_reports", "send_every", "VARCHAR(8)"),
    ("saved_reports", "send_via", "VARCHAR(10)"),
    ("saved_reports", "send_to", "VARCHAR(160)"),
    ("saved_reports", "last_sent_for", "DATE"),
    ("saved_reports", "send_error", "VARCHAR(40)"),
    # A rabies course keeps the protocol it was opened on — the clinic can
    # now edit its protocols (``utils/vaccine_protocols.course_protocol``).
    ("vaccine_courses", "protocol_data", "TEXT"),
    # LAB_GLAB360_PLAN م-٦: a child who came for a test only, on an outside
    # doctor's paper (``utils/lab_walkin``).
    ("visits", "outside_doctor_id", "INTEGER"),
    # The skin test before an antibiotic injection in emergency
    # (``utils/skin_test``).
    ("emergency_orders", "skin_test_result", "VARCHAR(10)"),
    ("emergency_orders", "skin_test_at", "DATETIME"),
    ("emergency_orders", "skin_test_by", "INTEGER"),
    # …and on the ward, once per drug in the stay (DOCTOR_EASE د-٢).
    ("medication_orders", "skin_test_result", "VARCHAR(10)"),
    ("medication_orders", "skin_test_at", "DATETIME"),
    ("medication_orders", "skin_test_by", "INTEGER"),
    # «Scan the wristband» — whether the band was scanned with the act (د-٨).
    ("medication_doses", "band_scanned", "BOOLEAN"),
    ("transfusions", "band_scanned", "BOOLEAN"),
    ("visit_investigations", "band_scanned", "BOOLEAN"),
    # LAB_GLAB360_PLAN م-١ — released on the laboratory's auto-validation rules.
    ("visit_investigations", "verified_by_rules", "BOOLEAN"),
    # LAB_GLAB360_PLAN م-٢ أ — the folder an analyser drops its files into.
    ("lab_devices", "folder", "VARCHAR(400)"),
    # SMART_PATTERNS ج-٤ — a doctor's habits by department, and the usual
    # route of a drug given in emergency. Every row before was the clinics'.
    ("order_patterns", "dept", "VARCHAR(12) DEFAULT 'clinic'"),
    ("order_patterns", "route", "VARCHAR(16)"),
    # SMART_PATTERNS ج-٤ هـ — a rehabilitation plan's diagnosis and planned
    # sessions, what the therapist's habits are counted by.
    ("program_enrollments", "dx_code", "VARCHAR(12)"),
    ("program_enrollments", "planned_sessions", "INTEGER"),
    # «عادتك» learns (the owner, 28 Nov 2026): the last visits weigh more,
    # what the doctor does with a suggestion counts, and each age group its
    # own. The rows are counted again every day, so blank is only until then.
    # The cardiology review (28 Nov 2026): an INR outside a band takes a high
    # as well as a low.
    ("panel_alert_rules", "threshold_high", "FLOAT"),
    ("order_patterns", "share_all", "FLOAT"),
    ("order_patterns", "recent_n", "INTEGER"),
    ("order_patterns", "recent_seen", "INTEGER"),
    ("order_patterns", "offered", "INTEGER"),
    ("order_patterns", "used", "INTEGER"),
    ("order_patterns", "age_band", "VARCHAR(8)"),
    # HOSPITAL_PLAN ت-٦ب — the owner's routing (26 Nov 2026): a score is for
    # one kind of unit, says who it applies to, and a unit runs several each
    # on its own. severity_records.score_key and its unique key are moved by
    # migration 0002 (SQLite cannot drop the old constraint in place).
    ("severity_scores", "unit_kind", "VARCHAR(12)"),
    ("severity_scores", "applies_if", "JSON"),
    ("severity_unit_choices", "score_key", "VARCHAR(40)"),
    # Lactose and gluten in a product (the owner, 2 Dec 2026): empty is «not
    # known / not reviewed»; a status needs the source it was read from.
    ("drugs", "lactose", "VARCHAR(12)"),
    ("drugs", "gluten", "VARCHAR(12)"),
    ("drugs", "excipient_source", "VARCHAR(160)"),
    # Cow's milk protein apart from lactose, the lactose's source and the
    # maker's confirmation (the owner, 9 Dec 2026).
    ("drugs", "milk_protein", "VARCHAR(12)"),
    ("drugs", "lactose_source", "VARCHAR(12)"),
    ("drugs", "maker_verified", "VARCHAR(3)"),
    # The clinic's «potent topical steroid» mark (9 Dec 2026).
    ("drugs", "potent_topical_steroid", "BOOLEAN DEFAULT 0"),
    ("message_logs", "template_params", "TEXT"),
    ("doctor_schedules", "online_patients", "INTEGER"),
    ("booking_requests", "wanted_time", "VARCHAR(5)"),
    ("doctor_schedules", "online_from", "VARCHAR(5)"),
]

SPLIT_IMAGING_KEY = "split_done:imaging"


def split_imaging_from_labs():
    """Radiology out of the lab, once. Returns whether anything ran.

    Where the lab was on, radiology is switched on; every role whose modules
    list the lab gains radiology. Never run twice — a clinic that later
    switches radiology off has said so, and an upgrade must not undo it.
    """
    from app.models import Setting
    from app.models.role import Role

    if Setting.get(SPLIT_IMAGING_KEY) == "1":
        return False
    if Setting.get("mod_enabled:labs") == "1":
        Setting.set("mod_enabled:imaging", "1")
    for role in Role.query.all():
        mods = [m.strip() for m in (role.modules or "").split(",") if m.strip()]
        if "labs" in mods and "imaging" not in mods:
            mods.insert(mods.index("labs") + 1, "imaging")
            role.modules = ",".join(mods)
    Setting.set(SPLIT_IMAGING_KEY, "1")
    return True


def apply_schema(report=None):
    """Create missing tables and add missing columns. Returns the count added.

    ``report`` is an optional callable for progress — the CLI passes
    ``click.echo``; the restore path passes nothing, because there is nobody
    watching a terminal when a restore runs.
    """
    from sqlalchemy import inspect, text

    from app.extensions import db

    # A database with no tables at all is being built now, from the models —
    # already the newest shape, so no numbered migration has anything to do
    # on it (``app/utils/migrations``).
    fresh = not (set(inspect(db.engine).get_table_names()) - {"alembic_version"})
    db.create_all()                 # brand-new tables
    inspector = inspect(db.engine)
    existing_tables = set(inspector.get_table_names())

    applied = 0
    for table, column, ddl in ADDITIONS:
        if table not in existing_tables:
            continue
        cols = {c["name"] for c in inspector.get_columns(table)}
        if column in cols:
            continue
        db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
        applied += 1
        if report:
            report(f"  + {table}.{column}")
        if (table, column) == ("named_discounts", "auto_apply"):
            # A campaign a clinic already created was always chosen by hand —
            # turning it on for everybody is not an upgrade. New campaigns
            # default to automatic; existing ones do not.
            db.session.execute(text(
                "UPDATE named_discounts SET auto_apply = 0 "
                "WHERE dtype = 'campaign'"))

    # …and then everything the list forgot.
    #
    # ADDITIONS is hand-maintained, and a hand-maintained list of migrations
    # gets forgotten exactly once per person who touches the models. It already
    # has: `named_discounts.members_only` was added to the model, left out of
    # the list, and every clinic that updated opened the discounts screen and
    # got "no such column". The tests could not feel it either, because they
    # build their database from the models and therefore always have every
    # column.
    #
    # The program knows the answer without being told. SQLAlchemy holds every
    # column the code expects; the database holds every column it has; the
    # difference is precisely what has to be added. So the list stays — it
    # carries deliberate DDL and the backfills above, which cannot be derived —
    # and this catches whatever was left out of it.
    #
    # Asked with a **fresh** inspector, and that word is the whole of a bug
    # reported from a clinic mid-upgrade:
    #
    #     + vaccines.scope_max_age_days
    #     ! vaccines.scope_max_age_days: duplicate column name
    #
    # An `Inspector` caches what it reflected. The one built at the top of this
    # function read the table before the loop above altered it, so every column
    # the explicit list had just added still looked missing here and was added
    # a second time. The database was fine — SQLite refused the duplicate and
    # the error was caught — but a doctor watching their clinic upgrade was
    # shown a red line about their own patient database, which is a thing to
    # be sure about at that particular moment.
    #
    # Committed first so the fresh inspector cannot be looking at a different
    # connection from the one that ran the ALTERs.
    db.session.commit()
    applied += _add_columns_the_models_expect(
        inspect(db.engine), existing_tables, report)
    db.session.commit()
    # And the indexes: a column that arrived through the list or the loop
    # above came without the index its model asks for, and so did an index
    # added to a column that was already there. Not counted in ``applied`` —
    # an index changes how fast a question is answered, never the answer.
    _add_indexes_the_models_expect(inspect(db.engine), existing_tables, report)

    # A new table can hold what an old settings key used to. The About page
    # kept one "medical supervisor" in three settings; it now keeps a list of
    # people in ``about_people``, and the person a clinic already credited is
    # theirs, not ours to drop on the floor during an upgrade.
    #
    # Deliberately after the commit above and in its own transaction: moving a
    # credit line is the least important thing this function does, and it must
    # not be able to roll back the columns the program needs to start.
    try:
        from app.utils.project import carry_over_supervisor
        moved = carry_over_supervisor()
        db.session.commit()
        if moved and report:
            report("  + about_people: carried over the medical supervisor")
    except Exception:  # noqa: BLE001 — a credit line never blocks an upgrade
        db.session.rollback()

    # The columns above are added empty, and the facts that belong in them
    # live in the bundled catalogue. Nothing filled them until somebody
    # re-seeded, which a clinic that pulls the new code and restarts never
    # does — so rotavirus kept no finish ceiling and children of ten sat in
    # the reminder list for a course that cannot be given. A column a
    # migration adds is a column that migration should fill.
    try:
        from app.utils.vaccines import backfill_brand_facts

        filled = backfill_brand_facts()
        db.session.commit()
        if filled and report:
            report(f"  ~ vaccine_brands: filled the facts on {filled}")
    except Exception:  # noqa: BLE001 — never blocks an upgrade
        db.session.rollback()

    # «ليه العربي فى الشاشة الانجليزي» — the names the ward wizard wrote,
    # in English beside them. Only a name that is exactly the program's own
    # («العناية المركزة», «سرير 3») and only where no English is set: a
    # name somebody typed is theirs, and the program does not translate it.
    try:
        from app.utils.ward_plan import fill_english_names

        filled = fill_english_names()
        db.session.commit()
        if filled and report:
            report(f"  ~ places: gave {filled} the English of the program's own name")
    except Exception:  # noqa: BLE001 — never blocks an upgrade
        db.session.rollback()

    # The studies that are not radiology. `diagnostic` arrived after these
    # rows existed, so every sonar, echo and ECG a clinic already had sits
    # under `imaging` and would land on the radiology list — the same category
    # error that put an echo on the lab bench, one room along. Its own
    # transaction, like the rest: refiling seeded data must never be able to
    # stop the program starting.
    try:
        from app.utils.investigations import move_diagnostics_out_of_radiology

        moved = move_diagnostics_out_of_radiology()
        if moved and report:
            report(f"  ~ investigations: moved {moved} out of radiology")
    except Exception:  # noqa: BLE001 — never blocks an upgrade
        db.session.rollback()

    # «المعمل مديول لواحده والاشعة مديول». Radiology lived under `labs` and
    # is a module of its own now; once, every copy with the lab on gets it
    # on, and every role that held the lab holds it too — the films a clinic
    # saw yesterday must still be there today.
    # The device board's door, for a clinic that already does these studies:
    # it said so in the wizard, or one has been ordered.
    try:
        from app.utils import device_board
        from app.utils.facility import offers

        if (any(offers(c) for c in device_board.CAPABILITIES)
                or device_board.waiting_count()):
            device_board.mark_used()
            db.session.commit()
    except Exception:  # noqa: BLE001 — never blocks an upgrade
        db.session.rollback()

    try:
        if split_imaging_from_labs():
            db.session.commit()
            if report:
                report("  ~ modules: radiology split out of the lab")
    except Exception:  # noqa: BLE001 — never blocks an upgrade
        db.session.rollback()

    # A schedule band that was tagged with the wrong reference. Seeding only
    # ever adds — it keys on (vaccine, code, source) — so correcting a tag in
    # the catalogue leaves the old row in place on every install that already
    # has it, and the pneumococcal ceiling would have gone on being a rule
    # every clinic got no matter which guideline it had chosen. Its own
    # transaction for the same reason as the rest: a correction to seeded data
    # must never be able to stop the program starting.
    try:
        from app.utils.vaccines import retag_moved_bands

        moved = retag_moved_bands()
        db.session.commit()
        if moved and report:
            report(f"  ~ vaccine schedules: retired {moved} band(s) that moved "
                   f"to the guideline that states them")
    except Exception:  # noqa: BLE001 — never blocks an upgrade
        db.session.rollback()

    # An invoice that came to nothing — a 100% staff discount, or one whose
    # last line was deleted — used to be written as "unpaid" and stayed in the
    # till's *who still owes* list for ever. Fixing the rule does nothing for
    # the rows already stored, so they are asked again here. Its own
    # transaction, after the commit, for the same reason as the credit line
    # above: a bookkeeping tidy-up must not be able to roll back the columns
    # the program needs in order to start.
    try:
        from app.models.invoice import settle_what_has_nothing_left_to_collect

        settled = settle_what_has_nothing_left_to_collect()
        db.session.commit()
        if settled and report:
            report(f"  ~ invoices: settled {settled} with nothing left to collect")
    except Exception:  # noqa: BLE001 — never blocks an upgrade
        db.session.rollback()

    # A till with no account in the chart moves money on every treasury
    # screen and posts none of it to the ledger, because ``post_entry`` looks
    # its lines up by code and skips quietly when a code is not there. Tills
    # created from here on get their account with them; this is for any that
    # a clinic already has without one. Same shape as the repair above, and
    # its own transaction for the same reason.
    try:
        from app.utils.accounting import repair_till_accounts

        linked = repair_till_accounts()
        db.session.commit()
        if linked and report:
            report(f"  ~ tills: gave {linked} an account in the chart")
    except Exception:  # noqa: BLE001 — never blocks an upgrade
        db.session.rollback()

    # The numbered migrations (UPGRADE_PLAN ٧): what the additive step above
    # cannot do — a rename, a drop, a change of type, data moved between
    # shapes. A database never numbered is stamped at the baseline first.
    # Not swallowed: a migration that fails is an upgrade that failed, and
    # the update stops and says so.
    from app.utils.migrations import bring_forward

    applied += len(bring_forward(fresh=fresh, report=report))

    # What was looked at, when nothing had to change.
    #
    # "Database upgraded (0 column(s) added)" is the right answer for a
    # database that is already current *and* the symptom of new code that
    # never arrived — and a clinic asked which of the two it was, because
    # nothing on the screen told them apart. Answering it took opening folders
    # and pasting commands.
    #
    # Zero is now zero out of a number. A clinic that reads "every one of 240
    # columns the program expects is already there" knows the shape matched;
    # if the count looks wrong for the version they think they installed, that
    # is a question worth having, and they could not ask it before.
    if not applied and report:
        report(f"  ~ nothing missing: {_columns_the_models_expect()} column(s) "
               f"across {len(db.metadata.tables)} table(s) checked")

    return applied


def _columns_the_models_expect():
    """How many columns the loaded models declare, in total."""
    from app.extensions import db

    return sum(len(table.columns) for table in db.metadata.tables.values())


def _add_columns_the_models_expect(inspector, existing_tables, report=None):
    """Add any model column the database is missing, typed from the model.

    Deliberately conservative about two things.

    **Never NOT NULL.** SQLite refuses to add a non-null column to a table that
    already has rows unless it carries a default, and inventing a default for
    somebody's data is worse than a nullable column. The model still treats it
    as required for everything written from here on.

    **Never a foreign key or a unique constraint.** SQLite cannot add either to
    an existing table, and a migration that fails halfway is worse than one
    that adds a plain column and lets the application layer keep the promise.
    """
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError

    from app.extensions import db

    added = 0
    for table_name, table in db.metadata.tables.items():
        if table_name not in existing_tables:
            continue                    # create_all just made it, in full
        have = {c["name"] for c in inspector.get_columns(table_name)}
        for column in table.columns:
            if column.name in have:
                continue
            try:
                ddl = column.type.compile(db.engine.dialect)
            except Exception:           # noqa: BLE001 - an exotic type
                ddl = "TEXT"
            default = _literal_default(column)
            if default is not None:
                ddl = f"{ddl} DEFAULT {default}"
            try:
                db.session.execute(text(
                    f"ALTER TABLE {table_name} ADD COLUMN {column.name} {ddl}"))
            except SQLAlchemyError as exc:
                db.session.rollback()
                if report:
                    report(f"  ! {table_name}.{column.name}: {exc}")
                continue
            added += 1
            if report:
                report(f"  + {table_name}.{column.name} (from the model)")
    return added


def _add_indexes_the_models_expect(inspector, existing_tables, report=None):
    """Create any plain index a model declares that the database lacks.

    ``create_all`` makes a table's indexes only when it makes the table, so a
    clinic whose ``invoices`` table is two years old never got an index added
    to the model since — and a hospital's month of invoices was being found
    by reading all of them.

    **Never a unique one.** A unique index on a table that already holds a
    duplicate fails, and a start-up that fails over a speed-up is the wrong
    trade; the model's unique rules stay where they were. Each index on its
    own, so one that cannot be built leaves the rest to be.
    """
    from sqlalchemy.exc import SQLAlchemyError

    from app.extensions import db

    made = 0
    for table_name, table in db.metadata.tables.items():
        if table_name not in existing_tables:
            continue                    # create_all just made it, in full
        have = {ix["name"] for ix in inspector.get_indexes(table_name)}
        columns = {c["name"] for c in inspector.get_columns(table_name)}
        for index in table.indexes:
            if index.unique or index.name in have:
                continue
            if any(c.name not in columns for c in index.columns):
                continue                # the column itself could not be added
            try:
                index.create(db.engine, checkfirst=True)
            except SQLAlchemyError as exc:
                if report:
                    report(f"  ! {index.name}: {exc}")
                continue
            made += 1
            if report:
                report(f"  + {index.name}")
    return made


def _literal_default(column):
    """The column's Python-side default as SQL, when it is a plain value.

    Only literals. A default that is a function — ``datetime.utcnow`` — is one
    the application supplies on every insert anyway, and freezing the moment
    of the upgrade into it would be worse than leaving the old rows NULL.
    """
    default = getattr(column, "default", None)
    if default is None or getattr(default, "is_callable", False):
        return None
    value = getattr(default, "arg", None)
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("'", "''")
        return f"'{escaped}'"
    return None
