"""Drug catalogue & prescriptions (clinic, not a pharmacy/stock system).

A ``Drug`` is a reference entry doctors pick from while writing a
``Prescription``; search works on both trade and generic names. Basic safety
checks are supported: editable drug-drug ``DrugInteraction`` pairs, and an
optional per-drug max daily dose for guidance/over-dose flags.
"""
from datetime import datetime

from app.extensions import db
from app.utils.clock import local_today

DRUG_FORMS = ["tablet", "capsule", "syrup", "suspension", "drops",
              "injection", "cream", "ointment", "suppository", "inhaler", "other"]

# Investigation kinds: lab tests (تحاليل) and radiology / imaging (أشعة).
# What a doctor can order, and **where it gets done**.
#
# ``diagnostic`` arrived third and it is a *room*, not a refinement: a chest
# film is taken in radiology and reported by a radiologist, while an echo, a
# sonar, an ECG and an EEG are done by the treating team — cardiology, the
# clinic room, neurophysiology. Asked for exactly that way:
# «الاشعة العادية غير الايكو واللترا سونت وال eeg و ال ECG».
#
# **A third value is not free, and the note above INVESTIGATION_STATUSES says
# why.** Everything that asked ``kind == "imaging"`` to mean *not a lab test*
# had to be found and widened, or an order would simply have stopped
# appearing: `Prescription.imaging()` prints the studies on the paper the
# family walks out with, and four order boxes offered two kinds where a
# doctor now needs three.
INVESTIGATION_KINDS = ["lab", "imaging", "diagnostic"]

#: Everything that is not a lab sample — the two rooms together. The predicate
#: most of the program actually wants, and the one that stops a new kind from
#: making an order vanish off a screen that never asked about rooms.
NOT_A_SAMPLE = ["imaging", "diagnostic"]

# Supported print paper sizes, and what they measure. The millimetres are
# here rather than in the page because the fit-to-page pass has to know the
# height of the sheet it is fitting to, and a second copy of "A5 is 148x210"
# somewhere else is a second copy that can drift.
RX_PAGE_MM = {"A4": (210, 297), "A5": (148, 210)}
RX_PAGE_SIZES = list(RX_PAGE_MM)


class RxPrintTemplate(db.Model):
    """A configurable prescription print layout (white paper or pre-printed)."""
    __tablename__ = "rx_print_templates"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    mode = db.Column(db.String(12), default="white")        # white | preprinted
    logo_source = db.Column(db.String(12), default="clinic")  # clinic | personal | none
    page_size = db.Column(db.String(4), default="A4")       # A4 | A5
    font_size = db.Column(db.Integer, default=14)
    margin_mm = db.Column(db.Integer, default=12)           # uniform fallback
    # Per-side margins (mm). When NULL they fall back to ``margin_mm`` so old
    # templates keep working; setting them gives fine control to line content up
    # with pre-printed letterhead paper.
    margin_top_mm = db.Column(db.Integer)
    margin_right_mm = db.Column(db.Integer)
    margin_bottom_mm = db.Column(db.Integer)
    margin_left_mm = db.Column(db.Integer)
    top_offset_mm = db.Column(db.Integer, default=0)        # clear letterhead

    show_doctor = db.Column(db.Boolean, default=True, nullable=False)
    show_specialty = db.Column(db.Boolean, default=True, nullable=False)
    show_contact = db.Column(db.Boolean, default=True, nullable=False)
    show_license = db.Column(db.Boolean, default=True, nullable=False)
    show_patient = db.Column(db.Boolean, default=True, nullable=False)
    show_diagnosis = db.Column(db.Boolean, default=True, nullable=False)
    show_signature = db.Column(db.Boolean, default=True, nullable=False)
    show_stamp = db.Column(db.Boolean, default=True, nullable=False)
    show_investigations = db.Column(db.Boolean, default=True, nullable=False)
    # The child's weight, and what they are allergic to. Both default on, and
    # both for the same reason: a paediatric dose is mg/kg, so a prescription
    # that carries the age but not the weight is missing the number the dose
    # was computed from — and the pharmacist handing over the bottle has no
    # way to notice it is wrong. See the paper template for the allergy line,
    # which prints even when the file is empty.
    show_weight = db.Column(db.Boolean, default=True, nullable=False)
    show_allergies = db.Column(db.Boolean, default=True, nullable=False)
    # Asthma, epilepsy, diabetes — the other half of what the profile already
    # calls an alert. On by default like the allergy, but it prints only when
    # there is something to print; see the paper template for why the two
    # differ there.
    show_conditions = db.Column(db.Boolean, default=True, nullable=False)
    # Vaccinations given at this visit and when the next dose is due. It was
    # the only block on the page with no switch — it simply appeared whenever
    # a vaccine had been given. Defensible, and inconsistent with everything
    # around it, which is the kind of thing a clinic reports as a bug.
    show_vaccines = db.Column(db.Boolean, default=True, nullable=False)
    # The growth picture: height, head circumference, BMI, each with the
    # percentile it sits on. **Off unless a clinic asks for it**, which is the
    # opposite of everything above — see OFF_BY_DEFAULT.
    show_growth = db.Column(db.Boolean, default=False, nullable=False)
    # The next appointment, when the doctor has already booked one. A parent
    # walks out holding this piece of paper and nothing else, and the date
    # they were told out loud is the first thing to go. It is per template,
    # and a template is per doctor (``User.rx_template_id``), so a doctor who
    # books follow-ups prints them and one who does not never sees the line.
    show_next_appointment = db.Column(db.Boolean, default=True, nullable=False)
    # The complaint in the family's own words. It was the one block on the
    # page with no switch — it simply printed whenever it was filled in.
    show_complaint = db.Column(db.Boolean, default=True, nullable=False)
    # Insurance or club membership: the payer's name and the member's number,
    # off ``Patient.active_coverage``. A pharmacy or a payer's desk asks for
    # exactly these two things, and they were in the file the whole time.
    # Off unless asked for — most clinics are cash and would be printing an
    # empty concept on every prescription. See OFF_BY_DEFAULT.
    show_coverage = db.Column(db.Boolean, default=False, nullable=False)
    # Shrink the type until the whole prescription fits one sheet.
    #
    # One switch and no second number: the floor is fixed in the page itself,
    # because "how small is too small" is not a decision to hand a clinic on a
    # form — it is the point where a pharmacist misreads a dose. Off by
    # default, because turning it on changes what every existing template puts
    # on paper, and a medical document is not something to resize unasked.
    fit_page = db.Column(db.Boolean, default=False, nullable=False)

    # The program's own credit line at the foot of every printed page. On by
    # default, because it is how the clinic's own copy says where it came
    # from — and a switch, because a prescription is the clinic's document
    # and a doctor who wants their paper carrying nothing but their name is
    # not making an unreasonable request.
    show_program_line = db.Column(db.Boolean, default=True, nullable=False)

    # Whose template this is. NULL means the clinic's — built by an admin and
    # offered to everybody, which is every template that existed before this
    # column. Set, it belongs to one doctor: theirs to edit from their own
    # profile without reaching the settings screen, and nobody else's to
    # change. A doctor asked for exactly this, and the alternative was handing
    # them the whole settings module to get at one form.
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"),
                          nullable=True, index=True)

    # The clinic's standing words, printed at the end of **every**
    # prescription on this template — «لو الحرارة فوق ٣٩ توجّه للطوارئ»,
    # the hours the phone is answered. ``Prescription.notes`` is this one
    # child's; this is everybody's, typed once. Arabic and English, because
    # the paper prints in either; an English page with no English text falls
    # back to the Arabic rather than printing nothing.
    general_note_ar = db.Column(db.Text, nullable=True)
    general_note_en = db.Column(db.Text, nullable=True)

    # The order the blocks print in, as a comma list of ``BLOCKS`` keys.
    # NULL — every template that predates the column — is ``BLOCKS`` itself,
    # which is the order the page always had, so nothing moves on upgrade.
    # The letterhead stays first and the signature last: those are where a
    # pharmacist looks for them, not a layout preference.
    block_order = db.Column(db.String(255), nullable=True)

    is_default = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    BLOCKS = ["patient", "complaint", "alerts", "growth", "meds",
              "investigations", "glasses", "vaccines", "next_appointment", "referrals",
              "notes", "general_note"]
    GENERAL_NOTE_MAX = 1000

    @classmethod
    def clean_order(cls, raw):
        """``raw`` (a comma list, or a list) as a full order of ``BLOCKS``:
        unknown keys and repeats dropped, any block left out put back where
        the default order has it relative to the others — a block is moved,
        never lost."""
        if isinstance(raw, str):
            raw = raw.split(",")
        seen = []
        for key in raw or []:
            key = (key or "").strip()
            if key in cls.BLOCKS and key not in seen:
                seen.append(key)
        for i, key in enumerate(cls.BLOCKS):
            if key not in seen:
                after = [k for k in cls.BLOCKS[:i] if k in seen]
                seen.insert(seen.index(after[-1]) + 1 if after else 0, key)
        return seen

    @property
    def block_order_list(self):
        return self.clean_order(self.block_order)

    def general_note(self, lang):
        """The standing words in ``lang``, the Arabic when there is no other."""
        text = (self.general_note_en if lang == "en" else None) or self.general_note_ar
        return (text or "").strip()

    BOOLS = ["show_doctor", "show_specialty", "show_contact", "show_license",
             "show_patient", "show_diagnosis", "show_signature", "show_stamp",
             "show_investigations", "show_weight", "show_allergies",
             "show_conditions", "show_vaccines", "show_growth",
             "show_next_appointment", "show_complaint", "show_coverage",
             "fit_page", "show_program_line"]

    def editable_by(self, user):
        """Whether ``user`` may change this template.

        An admin may change any. A doctor may change only one that is theirs —
        a shared clinic template edited by one doctor would silently reshape
        every other doctor's paper, which is the failure this ownership column
        exists to prevent.
        """
        if user is None or not user.is_authenticated:
            return False
        if user.is_admin:
            return True
        return self.doctor_id is not None and self.doctor_id == user.id

    # In BOOLS so the template form saves them, but **not** switched on for a
    # clinic that has expressed no opinion.
    #
    # The weight and the allergy are on for everybody because leaving them off
    # can hurt a child. Percentiles cannot: they are what an endocrinologist
    # reads and what a general paediatrician writing an antibiotic does not,
    # and every block added to this page competes for room with the drugs. So
    # a clinic builds a template with growth on, names it, and hands it to the
    # doctors who want it — the per-doctor template already exists
    # (``User.rx_template_id``), which is why no new concept is needed here.
    OFF_BY_DEFAULT = ["show_growth", "show_coverage", "fit_page"]

    def _side(self, value):
        return value if value is not None else (self.margin_mm or 0)

    @property
    def m_top(self):
        return self._side(self.margin_top_mm)

    @property
    def m_right(self):
        return self._side(self.margin_right_mm)

    @property
    def m_bottom(self):
        return self._side(self.margin_bottom_mm)

    @property
    def m_left(self):
        return self._side(self.margin_left_mm)

    @property
    def page_mm(self):
        """(width, height) of this template's paper, in millimetres."""
        return RX_PAGE_MM.get(self.page_size or "A4", RX_PAGE_MM["A4"])

    @classmethod
    def default_instance(cls):
        """A transient, fully-on white template used when none is configured.

        The flags have to be set here in so many words. ``default=True`` on a
        Column is applied by the *database*, at INSERT — and this object is
        never inserted. So every ``show_*`` on it read ``None``, and a clinic
        that had not built a print template printed prescriptions with no
        doctor's name, no specialty, no licence, **no patient block**, no
        diagnosis, no signature and no stamp. Only the drug table survived,
        because nothing guards it.

        That is the reported symptom exactly — *"I didn't see the doctor's
        name … where is the signature, there's no stamp"* — and it looked like
        a dozen separate holes in the printout rather than one line here. The
        docstring said "fully-on" the whole time, which is the part worth
        remembering: it described the intention, and nothing checked it.

        The same sentence applies to the numbers, and they were still missing:
        ``font_size`` came out ``None``, so the page carried
        ``font-size:Nonepx`` — invalid, ignored by the browser, and printed at
        whatever size the surrounding page happened to be. ``margin_mm`` came
        out ``None`` too, which ``_side`` reads as a **zero** margin: a
        prescription printed hard against the edge of the paper. Anything with
        a Column default has to be repeated here.
        """
        return cls(name="default", mode="white", logo_source="clinic",
                   page_size="A4", font_size=14, margin_mm=12, top_offset_mm=0,
                   **{flag: flag not in cls.OFF_BY_DEFAULT
                      for flag in cls.BOOLS})

    def __repr__(self):
        return f"<RxPrintTemplate {self.name}>"


# A combination product is genuinely several substances. Hanging it off one
# ``generic_id`` was enough for dosing — you dose Augmentin on its amoxicillin —
# but not for safety: a child allergic to clavulanic acid would sail past the
# allergy check, because the second ingredient was nowhere in the data.
drug_ingredients = db.Table(
    "drug_ingredients",
    db.Column("drug_id", db.Integer, db.ForeignKey("drugs.id"),
              primary_key=True),
    db.Column("generic_id", db.Integer, db.ForeignKey("generic_drugs.id"),
              primary_key=True),
)


class Drug(db.Model):
    __tablename__ = "drugs"

    id = db.Column(db.Integer, primary_key=True)
    trade_name = db.Column(db.String(160), nullable=False, index=True)
    # The name printed on the box in Arabic — what a parent reads back to you
    # over the phone, and what they search for.
    trade_name_ar = db.Column(db.String(160), index=True)
    generic_name = db.Column(db.String(160), index=True)
    # Link to the drug reference (المرجع الدوائي): the active ingredient this
    # brand carries. Optional — a brand typed in a hurry still works, it just
    # doesn't get the paediatric dosing and the safety flags.
    generic_id = db.Column(db.Integer, db.ForeignKey("generic_drugs.id"),
                           nullable=True, index=True)
    form = db.Column(db.String(20))
    route = db.Column(db.String(20))               # oral / topical / injection…
    strength = db.Column(db.String(60))            # e.g. "250 mg/5 ml"
    default_dose = db.Column(db.String(120))       # suggested dose text
    default_frequency = db.Column(db.String(80))   # e.g. "كل 8 ساعات"
    default_instructions = db.Column(db.String(200))
    max_daily_dose = db.Column(db.String(120))     # guidance text
    # Weight-based dosing (paediatric): mg per kg per dose, max mg/kg/day, and
    # the liquid concentration (mg per ml) to convert a computed mg dose to ml.
    dose_per_kg = db.Column(db.Float)
    max_per_kg = db.Column(db.Float)
    conc_mg_per_ml = db.Column(db.Float)
    # Commercial data (EDA / pharmacy): pack, price and barcode.
    pack_size = db.Column(db.String(60))
    price = db.Column(db.Float)
    price_updated_at = db.Column(db.DateTime)     # when the price was last set
    barcode = db.Column(db.String(60), index=True)
    manufacturer = db.Column(db.String(120))
    # What kind of medicine this is, as the Egyptian register classifies it
    # ("ANTIBIOTICS", "COLD PRODUCTS", "SKIN CARE"…). It was in the register
    # file all along and was dropped when the catalogue was compressed, so
    # 24,634 drugs arrived with no way to group them at all.
    drug_class = db.Column(db.String(80), index=True)
    # …and which of the clinic's own fourteen shelves that lands it on. The
    # register's label is a supplier's inventory category; this is the class
    # the drug reference is already organised by, so the catalogue and the
    # reference speak the same language instead of two.
    class_id = db.Column(db.Integer, db.ForeignKey("drug_classes.id"),
                         nullable=True, index=True)
    # Catalogue media: the package photo the parent recognises on the shelf,
    # and the leaflet/SPC to read before prescribing.
    image = db.Column(db.String(255))
    leaflet = db.Column(db.String(255))
    # Lactose and gluten in this product (the owner, 2 Dec 2026): written
    # only after someone has read its composition — empty means «not known /
    # not reviewed», never «free». ``free`` (per the maker's data),
    # ``excipient`` (an inactive ingredient) or ``active`` (the active
    # substance). The source is required with any of the three.
    lactose = db.Column(db.String(12))
    gluten = db.Column(db.String(12))
    excipient_source = db.Column(db.String(160))
    # Cow's milk protein, kept apart from lactose (the owner, 9 Dec 2026):
    # the same three statuses, empty «not known». Where the lactose comes
    # from (bovine / non_bovine / unknown) and whether the maker confirmed
    # the composition (yes / no) — empty when nobody wrote it.
    milk_protein = db.Column(db.String(12))
    lactose_source = db.Column(db.String(12))
    maker_verified = db.Column(db.String(3))
    # The clinic's own mark (the dermatology review, 9 Dec 2026): «كورتيزون
    # موضعي قوي» — which products count for the «potent topical steroid for
    # a long time» alert is the clinic's choice, nothing shipped decides it.
    potent_topical_steroid = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # Added by a doctor from the prescription line because it was not in the
    # guide (ب-١٤, utils/drug_quickadd): «محتاج مراجعة» until the pharmacist
    # or the manager has read it. ``details_source`` keeps, as JSON, the page
    # each field the doctor accepted from «هات بياناته» came from.
    needs_review = db.Column(db.Boolean, default=False)
    added_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_at = db.Column(db.DateTime)
    details_source = db.Column(db.Text)

    generic = db.relationship("GenericDrug", back_populates="brands")
    added_by = db.relationship("User", foreign_keys=[added_by_id])
    # Every active ingredient, ``generic`` being the one dosing is read from.
    ingredients = db.relationship("GenericDrug", secondary=drug_ingredients,
                                  lazy="selectin")

    def label(self, lang="ar"):
        parts = [self.trade_name]
        if self.strength:
            parts.append(self.strength)
        return " ".join(parts)

    def display_name(self, lang="ar"):
        """The name to show: Arabic when we have it and Arabic is being read."""
        if lang == "ar" and (self.trade_name_ar or "").strip():
            return self.trade_name_ar
        return self.trade_name

    def all_ingredients(self):
        """Every ingredient behind this product, primary first, deduplicated.

        Falls back to ``generic`` alone for the products imported before the
        combination link existed — a single-ingredient product is the same
        answer either way."""
        out, seen = [], set()
        for gen in [self.generic] + list(self.ingredients or []):
            if gen is not None and gen.id not in seen:
                seen.add(gen.id)
                out.append(gen)
        return out

    @property
    def price_per_unit(self):
        """Price per millilitre (or per unit of pack) — what makes two brands
        of the same ingredient actually comparable."""
        if not self.price or not self.pack_size:
            return None
        digits = "".join(c for c in str(self.pack_size)
                         if c.isdigit() or c == ".").strip(".")
        try:
            size = float(digits)
        except ValueError:
            return None
        return round(self.price / size, 3) if size > 0 else None

    def alternatives(self, limit=12):
        """Other products carrying the same active ingredient, cheapest first
        (products with no price last) — the answer to "is there a cheaper one?"."""
        if not self.generic_id:
            return []
        rows = [d for d in Drug.query.filter(Drug.generic_id == self.generic_id,
                                             Drug.id != self.id,
                                             Drug.is_active.is_(True)).all()]
        return sorted(rows, key=lambda d: (d.price is None, d.price or 0))[:limit]

    def __repr__(self):
        return f"<Drug {self.trade_name}>"


class Investigation(db.Model):
    """Reference catalogue of lab tests / imaging studies for autocomplete."""
    __tablename__ = "investigations"

    id = db.Column(db.Integer, primary_key=True)

    # A stable key for the tests the program itself has to be able to name.
    #
    # A specialty panel says which tests it follows, and it has to say so by
    # something that does not move. The Arabic name moves: a clinic renames
    # "مخزون الحديد (فيريتين)" to "فيريتين" and every reference to it by name
    # quietly stops matching. The survey review made the same point about its
    # own answer sheet — *"لا تعتمد على matching بالنص فقط"* — after finding
    # the workbook stored labels where it should have stored ids.
    #
    # Null for anything a clinic adds itself. A code is only needed where the
    # program refers to a test from code or from a data file; a clinic's own
    # entry is referred to by the doctor, who is looking at the name.
    code = db.Column(db.String(40), unique=True, index=True)

    name_ar = db.Column(db.String(160), nullable=False, index=True)
    name_en = db.Column(db.String(160), index=True)
    kind = db.Column(db.String(12), default="lab", nullable=False)  # lab | imaging
    category = db.Column(db.String(80))     # grouping (e.g. Hematology, X-ray)
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    # **Does this clinic do it here?**
    #
    # A fact about the place, said once, and a different question from both
    # of the two it sits between. `is_active` means "offer it in the search";
    # a clinic that sends every echo out still wants «إيكو» in the list,
    # because the *order* is written here whoever performs it. And
    # `service_id` means "charge for it": a clinic that does echoes and does
    # not bill them separately has no service either, so reading capability
    # off the price would be one empty value standing for two facts.
    #
    # Default true, which is exactly what every existing row behaves like
    # today — a clinic that upgrades sees nothing change until it says «ما
    # عندناش إيكو» on this screen, once.
    #
    # What it decides: an order for a test the clinic does not do is written
    # `done_outside` from the start, so it prints, stays on the file, and
    # never joins a rack nobody in this building is going to work through.
    in_house = db.Column(db.Boolean, default=True, nullable=False)
    # For a diagnostic test: the device it is done on, so recording it opens
    # that device's template; and whether it is booked rather than done on
    # the spot (a sleep EEG). Empty until the clinic says.
    device_id = db.Column(db.Integer, db.ForeignKey("medical_devices.id"))
    needs_booking = db.Column(db.Boolean)
    device = db.relationship("MedicalDevice")
    # «توقيف تحليل» — why it was stopped, when, by whom. Only written by the
    # stop button on the test's page; ``is_active`` stays the one switch the
    # rest of the program reads.
    stopped_reason = db.Column(db.String(200))
    stopped_at = db.Column(db.DateTime)
    stopped_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    # What one run costs the lab (reagents, strips, its share of the
    # machine), typed by the lab. The price is the service it is charged as.
    cost = db.Column(db.Float)
    # For a scan: what kind of machine — whether it gives the child ionising
    # radiation is read from this (`utils/radiation.IONISING`) — and the
    # hospital's own reference level for the dose it should not usually
    # pass, in the dose measure it names. Empty: no reference, no alert.
    modality = db.Column(db.String(10))
    dose_ref_kind = db.Column(db.String(10))
    dose_ref_value = db.Column(db.Float)
    dose_ref_unit = db.Column(db.String(12))

    # The unit this test is reported in, so nobody types "%" beside every
    # HbA1c for the rest of the clinic's life. A unit is a fact about the
    # measurement and is safe to hold centrally — which is exactly why the
    # *reference range* is not here. That moves with the child's age and with
    # the assay the lab ran, and one number shown for every child would be
    # this program inventing a clinical fact.
    unit = db.Column(db.String(20))

    # What a sample of this is: blood, urine, a swab. Held here because it is a
    # fact about the test rather than about the child — every CBC is drawn the
    # same way — and because the person carrying a rack of tubes sorts by it.
    #
    # Free text and nullable, not a fixed list: a clinic that sends sputum,
    # CSF and stool should not have to wait for a release, and imaging has no
    # sample at all.
    sample_type = db.Column(db.String(40))

    # What this test is charged as, when the clinic charges for it.
    #
    # **The price is the switch**, the same rule the beds and the theatre run
    # on: a `Service`, so the price list, the payer contracts, the discounts
    # and the tax code all work on a lab test with nothing added — and a test
    # with no service on it is ordered, run and resulted and never reaches a
    # bill, which is how a hospital whose lab is not billed separately says so.
    service_id = db.Column(db.Integer, db.ForeignKey("services.id"),
                           nullable=True, index=True)
    service = db.relationship("Service")

    # ---- the laboratory's own facts about the test ----------------------
    # Filled by the lab module's import (``utils/lab_import``) or by hand on
    # the lab's list, and by nothing else: the starter catalogue a clinic is
    # given never writes them, so a clinic's list is exactly as it was.
    #
    # Other names the test goes by — «CBC; FBC; Full Blood Count» — so the
    # search finds it whichever one a doctor types.
    aliases = db.Column(db.String(400))
    # The tube it is drawn into, as the laboratory names it.
    tube = db.Column(db.String(60))
    # What the family is told beforehand — «صيام ٨ ساعات».
    preparation = db.Column(db.String(255))
    # How long the laboratory says a result takes, in minutes, from the
    # sample being drawn: routine and urgent, each as the range the
    # laboratory agreed («30 to 60»). Empty until the laboratory says; a
    # late-result alert needs the figure and never guesses one.
    tat_min = db.Column(db.Integer)
    tat_max = db.Column(db.Integer)
    tat_stat_min = db.Column(db.Integer)
    tat_stat_max = db.Column(db.Integer)
    #: GAHAR DAS.14 (h) — the laboratory's minimal retesting interval, in
    #: hours: the same test asked again for the same child sooner than this
    #: is flagged, and needs the reason. Empty — the program judges nothing.
    retest_hours = db.Column(db.Integer)
    # The referral laboratory this test is sent to (GAHAR DAS.13). Set, the
    # test is drawn here and shipped by the lab — on the bench's worklist,
    # not handed to the family (`labs.goes_outside`).
    referral_lab_id = db.Column(db.Integer, db.ForeignKey("referral_labs.id"))
    # How many days the laboratory keeps this test's tube after the result
    # (GAHAR DAS.20 هـ). Empty: the laboratory's general figure, and with
    # none of either the tube has no date to be thrown away on.
    keep_days = db.Column(db.Integer)
    # A test whose result the family must hear from the doctor before it is
    # sent to them (م-٤) — the laboratory marks which; none is by default.
    sensitive = db.Column(db.Boolean, default=False)
    #: A culture — answered with what grew and its susceptibility
    #: (`models/micro`), not with a number. The laboratory's tick.
    is_culture = db.Column(db.Boolean)
    #: **The laboratory section** — one of a fixed list (`utils/lab_sections`),
    #: the way a medicine belongs to a family. Not ``category``: that is the
    #: clinic's own grouping for the doctor («كبد», «كلى»), free text, and
    #: what insurance coverage and staff competency already read. A CRP is
    #: «التهابات» to the doctor and chemistry to the bench. Empty until a
    #: person sorts it.
    section = db.Column(db.String(20), index=True)

    def display_name(self, lang="ar"):
        return self.name_en if (lang == "en" and self.name_en) else self.name_ar

    def __repr__(self):
        return f"<Investigation {self.kind}:{self.name_ar}>"


class DrugInteraction(db.Model):
    """An editable drug-drug interaction warning (symmetric pair).

    Pairs may be given as brands (the legacy rows) or — better — as the two
    **active ingredients**, so every brand of them is covered by one rule.
    ``alternative`` is what to prescribe instead, which is the part a doctor
    actually needs at the moment of the warning.
    """
    __tablename__ = "drug_interactions"

    id = db.Column(db.Integer, primary_key=True)
    drug_a_id = db.Column(db.Integer, db.ForeignKey("drugs.id"), nullable=True, index=True)
    drug_b_id = db.Column(db.Integer, db.ForeignKey("drugs.id"), nullable=True, index=True)
    generic_a_id = db.Column(db.Integer, db.ForeignKey("generic_drugs.id"),
                             nullable=True, index=True)
    generic_b_id = db.Column(db.Integer, db.ForeignKey("generic_drugs.id"),
                             nullable=True, index=True)
    severity = db.Column(db.String(12), default="moderate")  # mild|moderate|severe
    note = db.Column(db.String(255))
    alternative = db.Column(db.String(200))     # ما البديل الآمن
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    drug_a = db.relationship("Drug", foreign_keys=[drug_a_id])
    drug_b = db.relationship("Drug", foreign_keys=[drug_b_id])
    generic_a = db.relationship("GenericDrug", foreign_keys=[generic_a_id])
    generic_b = db.relationship("GenericDrug", foreign_keys=[generic_b_id])

    def pair_names(self, lang="ar"):
        a = (self.generic_a.display_name(lang) if self.generic_a
             else (self.drug_a.trade_name if self.drug_a else ""))
        b = (self.generic_b.display_name(lang) if self.generic_b
             else (self.drug_b.trade_name if self.drug_b else ""))
        return a, b


class Prescription(db.Model):
    __tablename__ = "prescriptions"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    visit_id = db.Column(db.Integer, db.ForeignKey("visits.id"), nullable=True)
    rx_date = db.Column(db.Date, default=local_today, nullable=False)
    diagnosis = db.Column(db.String(255))
    diagnosis_code = db.Column(db.String(20))   # ICD-10 code snapshot
    # How settled the diagnosis is. A guardian reading "التهاب رئوي" cannot
    # tell whether the doctor is sure or still working it out, and the two
    # mean very different things to the next doctor who sees the child.
    diagnosis_stage = db.Column(db.String(16))  # provisional | working | final
    # The complaint in the family's own words, kept apart from the diagnosis.
    complaint = db.Column(db.String(255))
    notes = db.Column(db.Text)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # The unguessable address of the copy the family opens. Only set when a
    # copy is actually sent: a token that exists for every prescription ever
    # written is a bigger surface than one that exists for the ones somebody
    # chose to share.
    share_token = db.Column(db.String(48), unique=True, index=True)

    def share_link_token(self):
        """The token for this prescription, minted on first use."""
        import secrets

        if not self.share_token:
            self.share_token = secrets.token_urlsafe(24)
        return self.share_token

    patient = db.relationship("Patient")
    doctor = db.relationship("User", foreign_keys=[doctor_id])
    visit = db.relationship("Visit", backref="prescriptions")
    items = db.relationship("PrescriptionItem", back_populates="prescription",
                            cascade="all, delete-orphan")
    investigations = db.relationship(
        "PrescriptionInvestigation", back_populates="prescription",
        cascade="all, delete-orphan",
    )

    #: The stages a diagnosis can be at, in the order they progress.
    DIAGNOSIS_STAGES = ["provisional", "working", "final"]

    def labs(self):
        return [x for x in self.investigations if x.kind == "lab"]

    def imaging(self):
        """Everything on this prescription that is not a blood test.

        **Both rooms, deliberately.** This is what gets printed on the paper
        the family carries out, and the family does not care which department
        does it. Narrowing this to radiology when ``diagnostic`` was added
        would have quietly dropped every ECG and echo off the printout.
        """
        return [x for x in self.investigations if x.kind in NOT_A_SAMPLE]

    def __repr__(self):
        return f"<Prescription {self.id} p={self.patient_id}>"


class PrescriptionItem(db.Model):
    __tablename__ = "prescription_items"

    id = db.Column(db.Integer, primary_key=True)
    prescription_id = db.Column(db.Integer, db.ForeignKey("prescriptions.id"), nullable=False, index=True)
    drug_id = db.Column(db.Integer, db.ForeignKey("drugs.id"), nullable=True)
    drug_name = db.Column(db.String(200), nullable=False)  # snapshot
    dose = db.Column(db.String(120))
    frequency = db.Column(db.String(120))
    duration = db.Column(db.String(120))
    instructions = db.Column(db.String(255))
    # A doctor writes a line for the record that the family should not carry
    # out of the room — a medicine they are stopping, a note to themselves.
    # Default true, so nothing a doctor wrote disappears from the paper by
    # accident: leaving something *off* has to be a deliberate press.
    printed = db.Column(db.Boolean, default=True, nullable=False)

    # ---- what GAHAR `MMS.11` (هـ) asks a complete line to carry ----------
    # The form, the strength and the way in were in the catalogue all along
    # and never reached the line, so the paper said "Augmentin" and left the
    # pharmacist to guess which of four. **Copied from the drug when it is
    # picked, never typed**: the doctor writes what they wrote before, and a
    # drug edited in the catalogue next year does not rewrite a prescription
    # that already left the building. A name typed with no catalogue entry
    # behind it has none of the three, and says so rather than guessing.
    form = db.Column(db.String(20))
    strength = db.Column(db.String(60))
    route = db.Column(db.String(20))
    # A "when needed" line (the frequency reads «عند اللزوم») is not complete
    # without **what for**, and how often at most — (هـ)(٩). Asked only on
    # such a line: two boxes on every line would be two boxes on every line.
    prn_reason = db.Column(db.String(160))
    prn_min_hours = db.Column(db.Integer)      # not sooner than every … hours
    prn_max_per_day = db.Column(db.Integer)    # and no more than … a day

    # ---- the counter ----------------------------------------------------
    # **What the pharmacy actually hands over**, which the program had no row
    # for: a prescription was written, printed, and that was the end of it as
    # far as this software was concerned. The box left the shelf and the
    # clinic's own stock did not know, and nobody was charged.
    #
    # Nullable, all of it. A clinic that writes prescriptions for the family
    # to fill outside is the normal case and is untouched: no store item on
    # the line, nothing dispensed, nothing charged — the same rule as an
    # inpatient order with no shelf behind it and a bed with no rate on it.
    store_item_id = db.Column(db.Integer, db.ForeignKey("store_items.id"),
                              nullable=True, index=True)
    # How many boxes. Not derived from the dose and the duration: "three times
    # a day for a week" is 21 doses and one bottle, and a program that worked
    # the number out would be confidently wrong about a syrup.
    quantity = db.Column(db.Integer)

    dispensed_at = db.Column(db.DateTime)
    dispensed_by = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    invoice_item_id = db.Column(db.Integer, db.ForeignKey("invoice_items.id"),
                                nullable=True, index=True)
    # GAHAR MMS.04 — the lot the pharmacy handed over, when it picked one on
    # the shelf (optional; left empty, the issue is counted against the
    # earliest-expiring lot as before).
    lot_number = db.Column(db.String(60))
    stock_movement_id = db.Column(db.Integer,
                                  db.ForeignKey("stock_movements.id"),
                                  nullable=True, index=True)

    # What the pharmacist asked the doctor about, and never a block.
    #
    # A pharmacist who reads a dose they think is wrong has one job: to say
    # so, to the person who wrote it. Recording it as a **question** rather
    # than a refusal is the honest shape — the doctor may have meant it, the
    # child may be on something the file does not carry, and a pharmacy that
    # can veto a prescription is a pharmacy prescriptions get written around.
    query_note = db.Column(db.String(255))
    queried_at = db.Column(db.DateTime)
    queried_by = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)

    store_item = db.relationship("StoreItem")
    dispenser = db.relationship("User", foreign_keys=[dispensed_by])
    querier = db.relationship("User", foreign_keys=[queried_by])
    invoice_item = db.relationship("InvoiceItem")

    @property
    def is_dispensed(self):
        return self.dispensed_at is not None

    prescription = db.relationship("Prescription", back_populates="items")
    drug = db.relationship("Drug")


class PrescriptionInvestigation(db.Model):
    """A requested lab test or imaging study on a prescription."""
    __tablename__ = "prescription_investigations"

    id = db.Column(db.Integer, primary_key=True)
    prescription_id = db.Column(
        db.Integer, db.ForeignKey("prescriptions.id"), nullable=False, index=True
    )
    investigation_id = db.Column(db.Integer, db.ForeignKey("investigations.id"), nullable=True)
    kind = db.Column(db.String(12), default="lab", nullable=False)  # lab | imaging
    name = db.Column(db.String(200), nullable=False)  # Arabic / primary snapshot
    name_en = db.Column(db.String(200))               # English snapshot (bilingual)
    notes = db.Column(db.String(255))
    # Carried from the order so the paper says where it is going. A snapshot
    # like the name and the kind beside it: the family walks out holding this
    # sheet, and «(بره العيادة)» beside a line is the difference between a
    # request they take somewhere and one they bring back here.
    done_outside = db.Column(db.Boolean, default=False, nullable=False)
    #: `ICD.17` (هـ) — **الورقة دي هي اللي بتروح مركز الأشعة.** الناحية لو
    #: اتكتبت على الطلب في الزيارة بس، الورقة اللي في إيد الأهل بتقول «أشعة
    #: ساعد» ومفيش حد هناك يسأل أنهي واحد.
    laterality = db.Column(db.String(8))

    prescription = db.relationship("Prescription", back_populates="investigations")
    investigation = db.relationship("Investigation")

    def display_name(self, lang="ar"):
        if lang == "en" and (self.name_en or "").strip():
            return self.name_en
        return self.name


class RxPreset(db.Model):
    """A prescription the doctor writes over and over, saved once.

    Half a paediatric clinic's day is four or five familiar pictures — a cold,
    a sore throat, gastroenteritis, a chest infection. The medicines barely
    change; only the child does. Saving the set means writing it once and then
    adjusting a dose, instead of retyping four lines every time.

    A preset belongs to the doctor who made it unless they share it: two
    doctors in one clinic rarely treat a cold identically, and one quietly
    overwriting the other's habits is worse than a little duplication.
    """
    __tablename__ = "rx_presets"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    note = db.Column(db.String(255))                # when to reach for it
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True,
                          index=True)
    is_shared = db.Column(db.Boolean, default=False, nullable=False)
    diagnosis = db.Column(db.String(200))           # pre-fills the visit's Dx
    use_count = db.Column(db.Integer, default=0, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    doctor = db.relationship("User")
    items = db.relationship("RxPresetItem", back_populates="preset",
                            cascade="all, delete-orphan",
                            order_by="RxPresetItem.id")

    def visible_to(self, user):
        """Theirs, shared, or the clinic's (no owner)."""
        if user is None:
            return self.is_shared or self.doctor_id is None
        return (self.is_shared or self.doctor_id is None
                or self.doctor_id == user.id)

    def __repr__(self):
        return f"<RxPreset {self.name}>"


class RxPresetItem(db.Model):
    """One medicine inside a saved set — the same shape as a written line."""
    __tablename__ = "rx_preset_items"

    id = db.Column(db.Integer, primary_key=True)
    preset_id = db.Column(db.Integer, db.ForeignKey("rx_presets.id"),
                          nullable=False, index=True)
    drug_id = db.Column(db.Integer, db.ForeignKey("drugs.id"), nullable=True)
    drug_name = db.Column(db.String(200), nullable=False)
    dose = db.Column(db.String(120))
    frequency = db.Column(db.String(120))
    duration = db.Column(db.String(120))
    instructions = db.Column(db.String(255))

    preset = db.relationship("RxPreset", back_populates="items")
    drug = db.relationship("Drug")
