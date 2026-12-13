"""The beds, and the children in them.

أساس ٢ of ``HOSPITAL_PLAN.md``: a stay is not a visit. ``Visit.visit_date`` is
a single day, which is right for an outpatient and cannot hold a child who is
here until Thursday.

**One module for four departments.** Emergency, the incubators, intensive care
and the ward are not four systems — they are four *kinds of unit* over the same
three levels, which is what the person who runs the place described: partitions
in emergency, rooms on the ward, an open bay with one or two isolation
partitions in intensive care, and cots, incubators and transport capsules in
the nursery. A module each would have been the same screen written four times.

**Opt-in, and absent when off.** A single-doctor clinic has no beds. Every
address here answers 404 for them — not an empty ward screen.

**Who does what.** Admitting, moving and discharging are clinical acts:
doctors, nursing, and whoever runs the clinic. Building the place itself —
adding a unit, a room, a bed — is the owner's, because it is configuration and
not care.
"""
from datetime import datetime
from functools import partial

from flask import (abort, flash, g, redirect, render_template, request,
                   url_for)
from flask_login import current_user
from werkzeug.routing import BuildError

from app.blueprints.beds import beds_bp
from app.extensions import db
from app.i18n import t
from app.models import PAYMENT_METHODS, Patient, Visit
from app.models.admission import OUTCOMES, Admission
from app.models.blood import PRODUCTS as BLOOD_PRODUCTS
from app.models.blood import URGENCIES as BLOOD_URGENCIES
from app.models.discharge_summary import DischargeSummary
from app.models.medical_assessment import SYSTEMS as _HISTORY_SYSTEMS
from app.models.medication import (DOSE_OUTCOMES, ROUTES, MedicationOrder)
from app.models.place import BED_KINDS, SPACE_KINDS, UNIT_KINDS, Bed, Space, Unit
from app.models.prescription import Drug
from app.models.round_note import ROUND_TRENDS
from app.utils import against_advice as ama
from app.utils import beds as ward
from app.utils import pain as _pain_utils
from app.utils import nursing as _nursing_utils
from app.utils import bed_billing
from app.utils import blood
from app.utils import drug_round
from app.utils.clock import local_today
from app.utils import discharge_summary as summary
from app.utils import risks
from app.utils import round_billing
from app.utils import rounds as ward_round
from app.utils.clock import to_local, to_utc
from app.utils.decorators import capability_required, module_required
from app.utils import stay_orders
from app.models.prescription import INVESTIGATION_KINDS
from app.models.visit import SIDES
from app.utils.sequences import retry_on_number_clash

MODULE = "beds"


@beds_bp.route("/")
@module_required(MODULE)
def index():
    """The map: every unit, every space, every bed and who is in it — drawn
    by the shape of the bed, with how long each child has been there, how
    full each unit is now and has been, and the case one tap away. Retired
    units nobody is in are left off (``utils/bed_map``)."""
    from app.utils import bed_map

    units = bed_map.board(ward.board())
    admissions = [cell["stay"].admission for row in units
                  for block in row["spaces"] for cell in block["beds"]
                  if cell["stay"] is not None]
    return render_template("beds/index.html",
                           units=units,
                           counts=ward.counts(),
                           occupancy=bed_map.occupancy(),
                           period_days=bed_map.PERIOD_DAYS,
                           diagnoses=bed_map.diagnoses_by_admission(admissions),
                           signed=bed_map.signed_admissions(admissions),
                           open_units=_open_units(units),
                           may_build=current_user.is_admin,
                           may_admit=current_user.can_access(MODULE),
                           # Whoever may let a file on hold be admitted.
                           may_override_hold=_may_override_hold())


def _may_override_hold():
    from app.utils import patient_flags as flags

    return flags.can_clear(current_user)


def _open_units(units):
    """The units whose children this person sees by name on the map."""
    from app.utils import unit_access
    all_teams = unit_access.teams()
    return {row["unit"].id for row in units
            if unit_access.is_open_to(current_user, row["unit"].id, all_teams)}


@beds_bp.route("/panel/<int:admission_id>")
@module_required(MODULE)
def panel(admission_id):
    """The case behind a bed, for the map's side panel."""
    from app.utils import bed_map

    row = Admission.query.get_or_404(admission_id)
    from app.utils import unit_access
    if not unit_access.may_read(current_user, row):
        return render_template("beds/_panel_closed.html", admission=row)
    return render_template("beds/_panel.html", p=bed_map.panel(row))


def _glass(row):
    """The stay's own team only — anybody else says why first. ``None`` when
    this person may read it; the page that asks for a reason otherwise."""
    from app.utils import unit_access
    if unit_access.may_read(current_user, row):
        return None
    return render_template("beds/break_glass.html", admission=row,
                           unit=unit_access.unit_of(row)), 403


@beds_bp.route("/admission/<int:admission_id>/break-glass", methods=["POST"])
@module_required(MODULE)
def break_glass(admission_id):
    """Open a stay in a unit that is not yours, by saying why. Written down
    with the name, and good for a shift."""
    from app.utils import unit_access

    row = Admission.query.get_or_404(admission_id)
    try:
        unit_access.break_glass(current_user, row, request.form.get("reason"))
    except ValueError:
        flash(t("beds.glass_need_reason"), "error")
        return redirect(url_for("beds.admission", admission_id=row.id))
    db.session.commit()
    return redirect(url_for("beds.admission", admission_id=row.id))


@beds_bp.route("/unit/<int:unit_id>/team", methods=["POST"])
@module_required(MODULE)
def unit_team(unit_id):
    """Who works in this unit. Nobody listed is the old way: open to all."""
    from app.models import User
    from app.utils import unit_access

    _admin_only()
    unit = db.get_or_404(Unit, unit_id)
    ids = [i for i in request.form.getlist("user_id", type=int)
           if db.session.get(User, i) is not None]
    unit_access.set_team(unit, ids, by=current_user)
    db.session.commit()
    flash(t("beds.team_saved"), "success")
    return redirect(url_for("beds.setup", _anchor=f"unit-{unit.id}"))


@beds_bp.route("/admit-here", methods=["POST"])
@module_required(MODULE)
def admit_here():
    """Admit from the map: the bed that was tapped and the child — picked from
    the search (``patient_id``) or, as before, typed as a file number. Finds
    the child, then admits exactly as ``admit`` does."""
    picked = request.form.get("patient_id", type=int)
    number = (request.form.get("patient_number") or "").strip()
    patient = db.session.get(Patient, picked) if picked else None
    if patient is None and number:
        patient = Patient.query.filter_by(patient_number=number).first()
    if patient is None:
        flash(t("beds.map_no_patient", number=number), "error")
        return redirect(url_for("beds.index"))
    return admit(patient.id)


@beds_bp.route("/patient-search")
@module_required(MODULE)
def patient_search():
    """The admit box's search: name, file number, national id, or any phone on
    record — the child's own or a guardian's (``apply_patient_search``, the
    same rule every patient list uses).

    Its own address rather than the theatre's or the booking's, for the reason
    theirs are their own: those sit behind other modules, and a ward whose
    admit box stops finding children because somebody switched an unrelated
    module off is a bug waiting to happen.
    """
    from flask import jsonify
    from sqlalchemy.orm import selectinload

    from app.models import Family
    from app.utils import patient_basics as basics
    from app.utils.patients import apply_patient_search

    query = (request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify([])
    rows = (apply_patient_search(Patient.query.filter(Patient.is_active.is_(True)), query)
            .options(selectinload(Patient.family).selectinload(Family.parents))
            .limit(10).all())
    lang = getattr(g, "lang", "ar")
    wanted = basics.required()
    inside = {a.patient_id for a in Admission.query.filter(
        Admission.patient_id.in_([p.id for p in rows] or [0]),
        Admission.discharged_at.is_(None)).all()}
    return jsonify([{"id": p.id, "name": p.display_name(lang), "file": p.patient_number,
                     "phone": p.contact_phone or "",
                     # A child already in a bed is shown, and said so: admitting
                     # them twice is what the admit itself refuses, and saying it
                     # before the press saves the round trip.
                     "inside": p.id in inside,
                     "missing": basics.missing(p, keys=wanted),
                     "hint": _patient_hint(p, lang)} for p in rows])


def _patient_hint(patient, lang):
    from app.utils.patients import patient_hint

    return patient_hint(patient, lang)


@beds_bp.route("/patient-quick", methods=["POST"])
@module_required(MODULE)
@retry_on_number_clash
def patient_quick():
    """Register the child in front of you from the admit box, in three fields —
    the theatre's quick add, the same ``quick_create``. What the three fields
    leave out is flagged on every screen until somebody finishes the file
    (``patient_basics``)."""
    from flask import jsonify

    from app.models import ActivityLog
    from app.utils.decorators import client_ip
    from app.utils.patients import QUICK_REASONS, quick_create

    data = request.get_json(silent=True) or {}
    patient, why = quick_create(data.get("full_name"), data.get("gender"),
                                data.get("date_of_birth"))
    if patient is None:
        return jsonify({"ok": False, "error": t(QUICK_REASONS[why])}), 400
    ActivityLog.record("patient.create", user_id=current_user.id, entity="patient",
                       entity_id=patient.id, detail=patient.patient_number,
                       ip_address=client_ip())
    db.session.commit()
    return jsonify({"ok": True, "patient": {
        "id": patient.id, "name": patient.display_name(getattr(g, "lang", "ar")),
        "file": patient.patient_number}})


# ------------------------------------------------------------ building it ---
@beds_bp.route("/setup")
@module_required(MODULE)
def setup():
    """Where a hospital grows: add a unit, a space, a bed.

    From the screen, never from a release. A clinic adding incubator number
    seven, or turning a room into intensive care, is a Tuesday afternoon — the
    same principle that let nine specialties arrive as a JSON edit.
    """
    if not current_user.is_admin:
        abort(403, description=t("auth.no_permission"))
    from app.models.service import Service

    from app.utils import facility
    from app.utils import ward_plan

    from app.models.closure import REASON_DOMAIN
    from app.utils import closures, lookups

    # الأسباب بتتحط أول مرة الشاشة دي تتفتح — نفس ما قوايم المخزن
    # بتتحط أول ما شاشتها تتفتح. ومفيش حاجة بتتكتب فوق تعديل العيادة.
    # **وقبل ما القايمة تتقري**، وإلا أول فتحة بتلاقيها فاضية.
    if closures.ensure_reasons():
        db.session.commit()

    used = ward_plan.used_bed_ids()
    lang = g.get("lang", "ar")
    reasons = lookups.options(REASON_DOMAIN)
    labels = {row.key: row.display_name(lang) for row in reasons}

    from app.models import User
    from app.utils import bed_map, unit_access
    staff = [u for u in User.query.filter_by(is_active=True)
             .order_by(User.full_name).all() if u.can_access(MODULE)]
    # A unit closed as "no longer used" with nobody in it goes to the foot
    # of the page, folded to one line: it cannot be deleted (children stayed
    # there, and their stays point at its beds), and at full size it buries
    # the units that are in use. One with a child still in it stays up top —
    # the child is what somebody has to act on.
    all_units = ward.board()
    retired_ids = bed_map.retired_unit_ids()
    retired = [row for row in all_units
               if row["unit"].id in retired_ids and not row["taken"]]
    live_units = [row for row in all_units if row not in retired]
    return render_template("beds/setup.html",
                           teams=unit_access.teams(), staff=staff,
                           glass=unit_access.recent(),
                           # استعلام واحد للشاشة كلها، مش واحد لكل سرير.
                           closing=lambda place, _open=closures.open_by_place(): (
                               _open.get((closures.level(place), place.id))),
                           reasons=reasons,
                           # من القايمة اللي اتحمّلت فعلاً؛ والسؤال بيتسأل
                           # بس لسبب اتشال من القايمة بعد ما اتستعمل.
                           reason_label=lambda key: labels.get(key) or (
                               lookups.label(REASON_DOMAIN, key, lang)),
                           stranded=closures.stranded(),
                           overdue=closures.overdue(),
                           bases=bed_billing.BASES,
                           # الأسئلة بتيجي من اللي المنشأة علّمته — قسم
                           # عمره ما هيتعمل مش بياخد خانة على الشاشة.
                           plans=ward_plan.plans_for(facility.capabilities()),
                           # «نام فيه طفل؟» مرة واحدة للشاشة، مش مرة لكل
                           # سرير — والمسح نفسه بيسأل من جديد.
                           deletable=partial(ward_plan.deletable, used=used),
                           space_deletable=partial(ward_plan.space_deletable,
                                                   used=used),
                           bed_used=partial(ward_plan.bed_used, used=used),
                           units=live_units + retired,
                           retired_ids={row["unit"].id for row in retired},
                           unit_kinds=UNIT_KINDS, space_kinds=SPACE_KINDS,
                           bed_kinds=BED_KINDS,
                           taken=ward.occupied_bed_ids(),
                           # What a night may be priced at. The clinic's own
                           # services, because a night is a service.
                           services=(Service.query
                                     .filter(Service.is_active.is_(True))
                                     .order_by(Service.name).all()))


def _leave_reason_options():
    from app.utils import leave_reasons

    return leave_reasons.options()


def _leave_label(key):
    from app.utils import leave_reasons

    return leave_reasons.label(key, g.get("lang", "ar"))


def _admin_only():
    if not current_user.is_admin:
        abort(403, description=t("auth.no_permission"))


@beds_bp.route("/unit", methods=["POST"])
@module_required(MODULE)
def add_unit():
    _admin_only()
    name = (request.form.get("name") or "").strip()[:80]
    kind = (request.form.get("kind") or "").strip()
    if not name or kind not in UNIT_KINDS:
        flash(t("beds.name_and_kind"), "error")
        return redirect(url_for("beds.setup"))
    db.session.add(Unit(name=name, kind=kind,
                        name_en=(request.form.get("name_en") or "").strip()[:80]
                        or None,
                        # Emergency is charged by the hour and a ward by the
                        # night. A preset, editable from this same screen —
                        # what it buys is that nobody has to know that before
                        # their first emergency bill comes out wrong.
                        billing_basis=bed_billing.default_basis(kind),
                        sort_order=Unit.query.count()))
    db.session.commit()
    flash(t("beds.unit_added"), "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/unit/<int:unit_id>/space", methods=["POST"])
@module_required(MODULE)
def add_space(unit_id):
    _admin_only()
    unit = Unit.query.get_or_404(unit_id)
    name = (request.form.get("name") or "").strip()[:60]
    kind = (request.form.get("kind") or "").strip()
    if not name or kind not in SPACE_KINDS:
        flash(t("beds.name_and_kind"), "error")
        return redirect(url_for("beds.setup"))
    db.session.add(Space(
        unit_id=unit.id, name=name, kind=kind,
        # Isolation is asked here and stored here, never on the bed: what
        # isolates a child is the walls around them, not the bed frame.
        is_isolation=bool(request.form.get("is_isolation")),
        sort_order=len(unit.spaces)))
    db.session.commit()
    flash(t("beds.space_added"), "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/space/<int:space_id>/bed", methods=["POST"])
@module_required(MODULE)
def add_bed(space_id):
    _admin_only()
    space = Space.query.get_or_404(space_id)
    name = (request.form.get("name") or "").strip()[:40]
    kind = (request.form.get("kind") or "").strip()
    if not name or kind not in BED_KINDS:
        flash(t("beds.name_and_kind"), "error")
        return redirect(url_for("beds.setup"))
    db.session.add(Bed(space_id=space.id, name=name, kind=kind,
                       sort_order=len(space.beds)))
    db.session.commit()
    flash(t("beds.bed_added"), "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/rate", methods=["POST"])
@module_required(MODULE)
def set_rate():
    """What a night here costs — on a unit, or on one bed inside it.

    **The door to the daily bed charge, and its switch.** A clinic that never
    sets a rate is never charged for a night and never shown a figure: the
    feature is absent for them the way a module that is off is absent. Which
    means it has to be reachable, or it is a feature nobody can turn on —
    the failure this project has walked into six times.

    A service and not a number, so the night sits in the one price list where
    the discounts, the payer rules, the commission and the tax code already
    work.
    """
    _admin_only()
    service_id = request.form.get("service_id", type=int) or None
    unit_id = request.form.get("unit_id", type=int)
    space_id = request.form.get("space_id", type=int)
    bed_id = request.form.get("bed_id", type=int)
    # Bed, room or department — the three levels a clinic may price at. Which
    # one it uses is its own business; the charge reads the nearest one set.
    if unit_id:
        target = Unit.query.get_or_404(unit_id)
    elif space_id:
        target = Space.query.get_or_404(space_id)
    else:
        target = Bed.query.get_or_404(bed_id)
    target.rate_service_id = service_id
    if unit_id:
        basis = (request.form.get("billing_basis") or "").strip()
        if basis in bed_billing.BASES:
            target.billing_basis = basis
    db.session.commit()
    flash(t("beds.rate_saved"), "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/unit/<int:unit_id>/max-stay", methods=["POST"])
@module_required(MODULE)
def unit_max_stay(unit_id):
    """How long a child should be in this department before the screen asks
    why — the department's own figure, in hours and minutes. Blank clears it:
    no limit, nothing flagged."""
    _admin_only()
    unit = Unit.query.get_or_404(unit_id)
    hours = request.form.get("hours", type=int) or 0
    minutes = request.form.get("minutes", type=int) or 0
    total = max(0, hours) * 60 + max(0, minutes)
    unit.max_stay_minutes = total or None
    db.session.commit()
    flash(t("waiting.limit_saved"), "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/unit/<int:unit_id>/criteria", methods=["POST"])
@module_required(MODULE)
def unit_criteria(unit_id):
    """GAHAR CSS.01 (b) — a critical unit's admission and discharge criteria,
    the hospital's own words. Blank clears them."""
    _admin_only()
    unit = Unit.query.get_or_404(unit_id)
    unit.admit_criteria = (request.form.get("admit_criteria") or "").strip() or None
    unit.discharge_criteria = (request.form.get("discharge_criteria") or "").strip() or None
    db.session.commit()
    flash(t("crit.saved"), "success")
    return redirect(url_for("beds.setup"))


# ------------------------------------------------- closing for maintenance --
#: القسم والحيّز والسرير — نفس الفورم للتلاتة، والمستوى جاي مع الطلب.
_LEVELS = {"unit": Unit, "space": Space, "bed": Bed}


def _place():
    model = _LEVELS.get((request.form.get("level") or "").strip())
    target_id = request.form.get("target_id", type=int)
    return db.session.get(model, target_id) if model and target_id else None


@beds_bp.route("/close", methods=["POST"])
@module_required(MODULE)
def close_place():
    """يقفل قسم أو حيّز أو سرير للصيانة — **فترة بسبب، مش مفتاح**.

    والسبب إجباري: إغلاق من غير سبب هو الصف اللي حد هيبصّ عليه بعد شهر
    ومش هيعرف يفتحه. والميعاد اختياري، لأن «مش عارفين هيخلص امتى» إجابة
    حقيقية. شوف ``utils/closures``.
    """
    from app.utils import closures
    from app.utils.export import parse_date

    _admin_only()
    place = _place()
    if place is None:
        flash(t("closures.not_found"), "error")
        return redirect(url_for("beds.setup"))
    try:
        closures.close(place, request.form.get("reason"),
                       until=parse_date(request.form.get("until")),
                       note=(request.form.get("note") or "")[:200],
                       user=current_user)
    except closures.Occupied:
        # القاعدة القديمة زي ما هي: سرير فيه طفل مش متاح أصلاً، وإخراجه
        # من الخدمة بيخفيه هو والطفل اللي فيه.
        flash(t("beds.occupied_bed"), "error")
        return redirect(url_for("beds.setup"))
    except ValueError:
        flash(t("closures.need_reason"), "error")
        return redirect(url_for("beds.setup"))
    db.session.commit()
    flash(t("closures.closed_done"), "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/reopen", methods=["POST"])
@module_required(MODULE)
def reopen_place():
    """يفتح اللي اتقفل — **وبيرفض لو اللي فوقه لسه مقفول**، لأن سرير
    بيبان فاضي في عنبر داخل صيانة زرار بيكدب."""
    from app.utils import closures

    _admin_only()
    place = _place()
    if place is None:
        flash(t("closures.not_found"), "error")
        return redirect(url_for("beds.setup"))
    try:
        closures.reopen(place, user=current_user)
    except closures.Stuck:
        flash(t("closures.stuck"), "error")
        return redirect(url_for("beds.setup"))
    db.session.commit()
    flash(t("closures.reopened_done"), "success")
    return redirect(url_for("beds.setup"))


# ------------------------------------------------------------ renaming it --
@beds_bp.route("/rename", methods=["POST"])
@module_required(MODULE)
def rename_place():
    """اسم ونوع لقسم أو حيّز أو سرير — **حتى لو نام فيه أطفال**.

    المسح بيترفض لسرير نام فيه طفل، وده صح: الإقامة بتشاور عليه. بس الاسم
    مش تاريخ — الإقامة بتشاور على السرير نفسه مش على اسمه، فتغيير الاسم
    بيبان في كل مكان من غير ما يغيّر إقامة. وقبل كده ماكانش فيه أي طريقة،
    فاللي اتكتب غلط (Patrions) كان بيفضل غلط.

    نوع القسم ما بيتغيّرش من هنا: هو اللي بيحدد الحساب بالساعة ولا
    بالليلة ومركز التكلفة، وتغييره قرار أكبر من تصحيح اسم.
    """
    from app.models import ActivityLog, CostCentre
    from app.utils.decorators import client_ip

    _admin_only()
    place = _place()
    name = (request.form.get("name") or "").strip()
    if place is None or not name:
        flash(t("places.need_name"), "error")
        return redirect(url_for("beds.setup"))
    limit = {Unit: 80, Space: 60, Bed: 40}[type(place)]
    old = place.name
    place.name = name[:limit]
    # The English name beside it, when the form sends one: blank clears it,
    # and the screen in English then shows the one name there is.
    if "name_en" in request.form:
        place.name_en = (request.form.get("name_en") or "").strip()[:limit] or None
    kind = (request.form.get("kind") or "").strip()
    kinds = {Space: SPACE_KINDS, Bed: BED_KINDS}.get(type(place), ())
    if kind in kinds:
        place.kind = kind
    if isinstance(place, Unit):
        # The unit's cost centre carries its name unless the clinic renamed
        # the centre on its own screen — then it keeps the clinic's name.
        centre = CostCentre.query.filter_by(unit_id=place.id).first()
        if centre is not None and centre.name_ar == old:
            centre.name_ar = place.name
            if centre.name_en in (None, old):
                centre.name_en = place.name_en or place.name
    ActivityLog.record("place.rename", user_id=current_user.id,
                       entity=type(place).__name__.lower(), entity_id=place.id,
                       detail=f"{old} -> {place.name}"[:250],
                       ip_address=client_ip())
    db.session.commit()
    flash(t("places.renamed"), "success")
    return redirect(url_for("beds.setup"))


# --------------------------------------------------------- the stay itself --
@beds_bp.route("/admit/<int:patient_id>", methods=["POST"])
@module_required(MODULE)
def admit(patient_id):
    """Put a child in a bed.

    The bed is re-checked here even though the screen only offered free ones:
    the list was drawn seconds ago, and a ward fills up between a page loading
    and a button being pressed.
    """
    patient = Patient.query.get_or_404(patient_id)
    # **A file on hold waits for a manager — a planned admission only.** The
    # finance manager or the manager on duty says go ahead on this admission,
    # and that is recorded with their name. A child coming up from the
    # emergency is never held: the hold shows on the stay, and the care goes
    # on (`patient_flags.blocks_admission`).
    from app.models import ActivityLog
    from app.utils import patient_flags as flags
    from app.utils.decorators import client_ip

    if flags.blocks_admission(patient.id):
        if not (request.form.get("flag_override") == "1"
                and flags.can_clear(current_user)):
            flash(t("flags.blocked_admission"), "error")
            return redirect(request.referrer or url_for("beds.index"))
        ActivityLog.record("admission.flag_override", user_id=current_user.id,
                           entity="patient", entity_id=patient.id,
                           ip_address=client_ip())
    bed = Bed.query.get(request.form.get("bed_id", type=int))
    visit = (Visit.query
             .filter(Visit.patient_id == patient.id, Visit.status == "open")
             .order_by(Visit.created_at.desc(), Visit.id.desc()).first())
    try:
        admission = ward.admit(patient, bed, user=current_user, visit=visit,
                               doctor_id=(current_user.id
                                          if current_user.role == "doctor"
                                          else None),
                               reason=request.form.get("reason"))
    except ward.BedTaken as why:
        db.session.rollback()
        # Each refusal says which one it was. "The bed is taken" and "this
        # child is already admitted" send whoever is standing at the desk to
        # two completely different next steps, and one message for both wastes
        # the trip.
        reasons = {"occupied": "beds.refused_occupied",
                   "already admitted": "beds.refused_admitted",
                   "out of service": "beds.refused_service",
                   "no bed": "beds.refused_no_bed"}
        flash(t(reasons.get(str(why), "beds.refused_occupied")), "error")
        return redirect(request.referrer or url_for("beds.index"))
    db.session.commit()
    flash(t("beds.admitted"), "success")
    # From the map, straight on to the guardian's signature: they are at the
    # bedside now, and the admission is not complete until they have signed.
    if request.form.get("then") == "consent":
        return redirect(url_for("beds.admission_consent", admission_id=admission.id))
    return redirect(url_for("beds.admission", admission_id=admission.id))


def signed_admission_consent(admission_id):
    """The signed admission consent for a stay, or ``None``."""
    from app.models import Consent
    return (Consent.query.filter(Consent.admission_id == admission_id,
                                 Consent.consent_type == "admission",
                                 Consent.signature_file.isnot(None))
            .order_by(Consent.id.desc()).first())


@beds_bp.route("/admission/<int:admission_id>/consent", methods=["GET", "POST"])
@module_required(MODULE)
def admission_consent(admission_id):
    """The rules of the stay, read to the guardian and signed on the screen.

    The consent machinery is the patient file's own (``utils/consent``): the
    wording is the clinic's "admission" text (editable with the other
    consents), stored on the row as it was read, and the drawn signature goes
    through the same reader that decides from the bytes what it is. Nothing
    is signed without the words having been confirmed as read.
    """
    from app.models import PARENT_RELATIONS
    from app.utils import consent as consents
    from app.utils.clock import local_now

    row = Admission.query.get_or_404(admission_id)
    guard = _glass(row)
    if guard is not None:
        return guard
    back = url_for("beds.admission", admission_id=row.id)
    if request.method == "POST":
        name = (request.form.get("guardian_name") or "").strip()[:120]
        if not name or not request.form.get("read"):
            flash(t("beds.consent_need_read"), "error")
            return redirect(request.url)
        from app.blueprints.patients.routes import _a_signature
        stored, kind = _a_signature()
        if stored is None or kind != "drawn":
            flash(t("beds.consent_need_signature"), "error")
            return redirect(request.url)
        relation = request.form.get("guardian_relation")
        consent = consents.record(
            row.patient, "admission", name,
            relation=relation if relation in PARENT_RELATIONS else None,
            id_no=(request.form.get("guardian_id_no") or "").strip()[:20] or None,
            user_id=current_user.id)
        consent.admission_id = row.id
        consent.signature_file = stored
        consent.signature_kind = kind
        consent.signature_at = local_now().replace(tzinfo=None)
        db.session.commit()
        flash(t("beds.consent_signed"), "success")
        return redirect(back)
    return render_template(
        "beds/admission_consent.html", admission=row,
        signed=signed_admission_consent(row.id),
        statement=consents.statement_for("admission"),
        guardian=consents.default_guardian(row.patient),
        relations=PARENT_RELATIONS)


def _stay_money(row):
    """The family's deposit against what the stay has come to — for the
    people who take money; nothing for everybody else."""
    from app.utils import patient_credit

    if not getattr(current_user, "can_collect", False):
        return {"stay_money": None}
    money = patient_credit.for_stay(row)
    if not patient_credit.shown_for(row.patient_id, money["held"]):
        return {"stay_money": None}
    return {"stay_money": money, "pay_methods": PAYMENT_METHODS}


@beds_bp.route("/admission/<int:admission_id>")
@module_required(MODULE)
def admission(admission_id):
    """One stay: where they are, where they have been, and how it ended."""
    row = Admission.query.get_or_404(admission_id)
    guard = _glass(row)
    if guard is not None:
        return guard
    # Read once. The headline counts and the rows under them come off the same
    # list, so they cannot end up saying different things about one stay.
    risk_rows = risks.panel(row)
    blood_rows = blood.panel(row)
    from app.models import (LINE_HIGH_RISK, LINE_OFFERED, RESTRAINT_KINDS,
                            RESUS_OUTCOMES)
    from app.utils import lines as _lines
    from app.utils import nutrition as _food
    from app.utils import breast_milk as _milk
    from app.utils import own_medicine as _own
    from app.utils import adverse_reaction as _adr
    from app.utils import med_family as _fam
    from app.utils import palliative as _pall
    from app.utils import medical_assessment as _medass
    from app.utils import needs_screen as _needs
    from app.utils import stay_care as _care
    from app.utils import mental_health as _mh
    from app.utils import restraint as _tied
    from app.utils import resuscitation as _cpr
    # كام يوم في المستشفى — للرأس بس. من الختمين اللي متسجّلين، والإقامة
    # المفتوحة بتتعدّ لحد دلوقتي.
    end = row.discharged_at or datetime.utcnow()
    span_hours = max(int((end - row.admitted_at).total_seconds() // 3600), 0) \
        if row.admitted_at else None
    from app.utils import severity as _sev
    # «عادتك مع التشخيص ده» on a ward stay (SMART_PATTERNS ج-٤).
    from app.utils import doctor_patterns

    habits = doctor_patterns.for_stay(row, current_user)
    if habits:
        doctor_patterns.note_shown(row.visit, current_user, habits)
    return render_template(
        "beds/admission.html", admission=row, habits=habits,
        severity_units=[k for k in _sev.units_on() if _sev.entered(row, k)],
        admission_consent=signed_admission_consent(row.id),
        stay_days=(span_hours // 24) if span_hours is not None else None,
        stay_hours=(span_hours % 24) if span_hours is not None else None,
        # `ACT.07` — مين ينفع يبقى مسؤول، من اللي العيادة مشغّلاهم.
        doctors=_doctors(),
        # `ICD.09` — أدوات العيادة (فاضية لحد ما تكتبها)، وآخر فرز.
        pain_tools=_pain_utils.tool_list(),
        pain_latest=_pain_utils.latest_screen(row.patient_id),
        pain_gaps=_pain_utils.missing,
        # `ICD.07` — التقييم الأول، وآخر واحد، واللي الملف بيعرفه أصلاً.
        nursing_initial=_nursing_utils.initial_for(row.id),
        nursing_latest=_nursing_utils.latest_for(row.id),
        nursing_known=_nursing_utils.assembled(row),
        nursing_gaps=_nursing_utils.missing,
        free=ward.free_beds(), outcomes=OUTCOMES, trends=ROUND_TRENDS,
        leave_reasons=_leave_reason_options(),
        leave_label=_leave_label,
        rounds=sorted(row.round_notes, key=lambda n: (n.at, n.id),
                      reverse=True),
        # The chart, and what the clinic's own safety check makes of it. Not a
        # second check: `rx_safety` is the one the prescription screen uses,
        # and an inpatient order is handed to it unchanged.
        meds=drug_round.for_admissions([row.id]).get(row.id) or {},
        # The ward's own shelf, so an order can point at what it takes.
        store_items=_ward_items(),
        # The document the stay ends with (GAHAR ACT.15). Six of its nine
        # elements are written and three are read off the record, so the
        # screen can show a doctor which ones need them and which are already
        # answered — and can say «not written» about a stay that has none,
        # which is a different fact from one whose boxes are empty.
        # The three risks GAHAR requires a hospital to look for — ICD.10
        # falls, ICD.11 pressure ulcers, ICD.12 VTE. One row per risk the
        # clinic looks for, present whether or not anybody has assessed it:
        # an absence has no row of its own to find, and an unassessed risk is
        # the thing this panel is for.
        # GAHAR ICD.20/ICD.21 — what was ordered and why, and whether anybody
        # checked the bag and watched the child. The monitoring is ordinary
        # observations tied to the bag, so nothing here is a second copy of a
        # reading; see `utils/blood`.
        blood_panel=blood_rows,
        # Counted once, in the util the board reads too — so the badge on this
        # screen and the ward's safety board can never say different numbers.
        blood_unwatched=blood.unwatched(row),
        blood_products=BLOOD_PRODUCTS,
        blood_urgencies=BLOOD_URGENCIES,
        ward_people=_ward_people(),
        # التقييد والإنعاش على نفس الشاشة: الفعل بيتعمل جنب الطفل،
        # واللوحة بتقول اللي غلط. والقرايتين من نفس الدوال اللي اللوحة
        # بتقراها، فمستحيل الشاشتين يقولوا حاجتين.
        # **خريطة القساطر** — `CSS.03` (د) بيطلبها كجزء من التسليم،
        # وبتتحسب من الصفوف كل مرة بدل ما تتخزّن وتفرق عنها.
        # التغذية على شاشة الإقامة: اللي بيكتب الأكل واقف جنب الطفل،
        # والقايمة بتاعة العيادة مش بتاعتنا.
        diet_now=_food.current_diet(row.patient_id),
        diet_list=_food.diet_list(),
        food_assessment=_food.latest_assessment(row.patient_id),
        # `IPC.20` (h) — the baby's own bags of expressed milk, and whether
        # the hospital has written how long they keep.
        milk_bags=_milk.stored_for(row.patient_id),
        milk_now=datetime.utcnow(),
        # `MMS.09` ev. 5 — the bag of medicines the family brought in.
        own_meds=_own.for_stay(row.id),
        # `MMS.16` — adverse drug reactions in this child, every stay.
        reactions=_adr.for_patient(row.patient_id),
        # `MMS.15` / `MMS.16` ev. 2 — the family and the medicines.
        family_meds=_fam.for_stay(row),
        # `CSS.04` — end-of-life care: the plan and the symptom reviews.
        palliative=_pall.for_stay(row.id),
        # `ICD.06` — the initial medical assessment: what the record already
        # holds, what is still to write, and the standard's 24 hours.
        medical_known=_medass.assembled(row),
        medical_row=_medass.for_stay(row.id),
        history_review=_medass.review_for(row.id),
        history_systems=_HISTORY_SYSTEMS,
        medical_clock=_medass.clock(row),
        # `ICD.08` — functional, psychosocial, discharge and abuse screens.
        needs=_needs.for_stay(row),
        # `ACT.11`, `ACT.14`, `PCC.05`, `PCC.14`.
        mdt_rows=_care.mdt_for(row.patient_id),
        leaves=_care.leaves_for(row.id),
        leave_now=_care.open_leave(row),
        transports=_care.transports_for(row.id),
        family_q=_care.questions_for(row.id),
        belongings=_care.belongings_for(row.patient_id),
        # `CSS.11` — the risk of harm, and rapid tranquilization.
        mental=_mh.for_stay(row),
        milk_hours={s: _milk.hours_for(s) for s in _milk.HOURS_SETTINGS},
        line_map=_lines.map_for(row.patient_id),
        line_kinds=LINE_OFFERED,
        line_high_risk=LINE_HIGH_RISK,
        line_policy=_lines.policy(),
        tied_now=[r for r in _tied.for_patient(row.patient_id)
                  if r.ended_at is None],
        restraint_kinds=RESTRAINT_KINDS,
        arrests=_cpr.for_patient(row.patient_id, limit=10),
        resus_outcomes=RESUS_OUTCOMES,
        risk_panel=risk_rows,
        # الدفعة المقدّمة: اللي الأهل دفعوه مقدّم، قصاد اللي الإقامة وصلت له.
        # بس للي بيقبض فلوس — الممرضة مش محتاجاها على الشاشة.
        **_stay_money(row),
        risk_unassessed=risks.unassessed(risk_rows),
        risk_bare=risks.without_plan(risk_rows),
        discharge_summary=summary.for_admission(row),
        summary_state=summary.state(row),
        summary_missing=summary.missing(row),
        summary_elements=summary.assemble(row),
        summary_delay=summary.delay_hours(row),
        provisional=summary.provisional_diagnoses(row),
        # The second door into the theatres. A day case is booked from the
        # theatre list; a child already in a bed is booked from here, where
        # whoever is looking after them is standing. One door would have
        # hidden the other kind of case — the gap this program has now found
        # seven times. Empty when the module is off, and the screen draws
        # nothing: a module off is a module absent, not a dead button.
        theatre_rooms=_theatre_rooms(),
        # GAHAR MMS.10 — which of the stay's moments have their medicines
        # reconciled (`utils/med_reconciliation`).
        recon=_med_rec().status(row),
        stopped=[o for o in row.medication_orders if not o.is_running],
        **_skin_helpers(),
        # د-٣ — the weight a dose by weight is worked from, with its date.
        weighed=_weighed(row.patient), today_iso=local_today().isoformat(),
        # د-٤ — the readings of the stay, banded by age with their trend.
        vitals=_er_triage().readings_between(row.patient, row.admitted_at, row.discharged_at),
        may_chart=_module_on("observations"),
        # د-٥ — fluid balance: the last 24 hours, day by day, and the entries.
        fluid=_fluid().summary(row), fluid_days=_fluid().by_day(row),
        fluid_recent=_fluid().recent(row), fluid_in=_fluid().KINDS_IN,
        fluid_out=_fluid().KINDS_OUT, fluid_now=_local_now_input(),
        # ع-٢ — the breathing machine's settings, in the doctor's numbers.
        vent_rows=_vent().history(row), vent_now=_vent().current(row),
        vent_shown=_vent().shown(row),
        # ح-٢ — apnoea, bradycardia and desaturation episodes.
        abd_rows=_abd().recent(row), abd_shown=_abd().shown(row),
        abd_all=len(row.neonatal_events or []),
        # ح-٣ — phototherapy: on, off, the hours.
        photo_rows=_photo().sessions(row), photo_on=_photo().running(row),
        photo_hours=_photo().total_hours(row), photo_shown=_photo().shown(row),
        # The NICU review (12 Dec 2026) — kangaroo care: sessions and the
        # minutes per day of the clinic's calendar.
        kmc_rows=_kmc().sessions(row), kmc_on=_kmc().running(row),
        kmc_days=_kmc().by_day(row), kmc_shown=_kmc().shown(row),
        today_date=local_today(),
        # ت-١ — parenteral nutrition: the open order, its arithmetic, history.
        **_tpn_context(row),
        safety=drug_round.safety(row, lang=getattr(g, "lang", "ar")),
        routes=ROUTES, dose_outcomes=DOSE_OUTCOMES,
        may_order=current_user.can("medication_order"),
        # «ليه مش بتطلب من ملف الإقامة؟» — the tests and scans this stay owns,
        # by the same rule its bill uses, and the box to order another.
        stay_tests=stay_orders.for_stay(row),
        test_kinds=INVESTIGATION_KINDS, test_sides=SIDES,
        # Shown, never posted by opening a page. Money is written onto a
        # family's account by somebody pressing something.
        due_nights=bed_billing.outstanding(row),
        # The consultant's rounds nobody has billed yet, shown the same way
        # and for the same reason. Empty in every clinic that has not priced
        # a round, which is the switch — see `utils/round_billing`.
        due_rounds=round_billing.unbilled(admission_id=row.id),
        round_service=round_billing.round_service(),
        charged=sorted(row.bed_charges, key=lambda c: c.on_date),
        # What an hourly stay has run up so far. Shown while it is open and
        # never charged until it closes — the number is still moving.
        basis=bed_billing.basis_for(row.bed),
        running_hours=(bed_billing.hours_so_far(row)
                       if row.is_open
                       and bed_billing.basis_for(row.bed) == bed_billing.HOUR
                       else 0))


def _med_rec():
    from app.utils import med_reconciliation

    return med_reconciliation


@beds_bp.route("/admission/<int:admission_id>/reconcile/<interface>",
               methods=["GET", "POST"])
@module_required(MODULE)
def reconcile(admission_id, interface):
    """One moment's reconciliation (GAHAR MMS.10): every medicine on its list
    with continue, stop or change — saved together, or not at all."""
    rec = _med_rec()
    if interface not in rec.INTERFACES:
        abort(404)
    row = db.get_or_404(Admission, admission_id)
    guard = _glass(row)
    if guard is not None:
        return guard
    stay = None
    if interface == rec.TRANSFER:
        stay = next((s for s in rec.transfers(row)
                     if s.id == request.values.get("stay", type=int)), None)
        if stay is None:
            abort(404)
    chosen = {}
    if request.method == "POST":
        missing = rec.save(row, interface, request.form, user=current_user, stay=stay)
        if not missing:
            db.session.commit()
            flash(t("medrec.saved"), "success")
            return redirect(url_for("beds.admission", admission_id=row.id) + "#reconcile")
        db.session.rollback()
        flash(t("medrec.need_all", n=len(missing)), "error")
        chosen = request.form
    return render_template(
        "beds/reconcile.html", admission=row, interface=interface, stay=stay,
        items=rec.items(row, interface), label=rec.label, decisions=rec.DECISIONS,
        saved=rec.decisions(row, interface, stay), chosen=chosen)


@beds_bp.route("/admission/<int:admission_id>/nights", methods=["POST"])
@module_required(MODULE)
def post_nights(admission_id):
    """Charge the nights this stay owes and nobody has billed.

    Safe to press twice, and pressed by a person on purpose. There is no
    timer writing money onto a family's account overnight — the screen shows
    what is outstanding and somebody decides.
    """
    row = Admission.query.get_or_404(admission_id)
    # `charge`, not `post`: it commits the bill before journalling it, because
    # a ledger failure rolls the session back and would otherwise take the
    # invoice with it.
    result = bed_billing.charge(row, user=current_user,
                                lang=getattr(g, "lang", "ar"))
    if not result["periods"] and not result["doses"] \
            and not result["operations"] and not result["tests"] \
            and not result["rounds"]:
        flash(t("beds.nights_none"), "info")
        return redirect(url_for("beds.admission", admission_id=row.id))
    if result["periods"]:
        flash(t("beds.nights_posted", n=result["periods"],
                total=result["total"],
                number=result["invoice"].invoice_number), "success")
    if result["doses"]:
        # Said out loud rather than discovered on the bill: the drugs given
        # on the ward are money and stock, and both moved.
        flash(t("meds.n_doses_charged", n=result["doses"]), "success")
    if result["operations"]:
        flash(t("theatre.n_charged", n=result["operations"]), "success")
    if result["tests"]:
        flash(t("lab.n_charged", n=result["tests"]), "success")
    if result["rounds"]:
        flash(t("rounds.n_charged", n=result["rounds"]), "success")
    return redirect(url_for("beds.admission", admission_id=row.id))


@beds_bp.route("/admission/<int:admission_id>/move", methods=["POST"])
@module_required(MODULE)
def move(admission_id):
    row = Admission.query.get_or_404(admission_id)
    bed = Bed.query.get(request.form.get("bed_id", type=int))
    try:
        ward.move(row, bed, user=current_user, note=request.form.get("note"))
    except ward.BedTaken:
        db.session.rollback()
        flash(t("beds.refused_occupied"), "error")
        return redirect(url_for("beds.admission", admission_id=row.id))
    db.session.commit()
    flash(t("beds.moved"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id))


@beds_bp.route("/admission/<int:admission_id>/summary", methods=["POST"])
@module_required(MODULE)
def write_summary(admission_id):
    """Write or correct this stay's discharge summary (GAHAR ACT.15).

    Six boxes, because the other three of the standard's nine elements are
    already in the record and the program will not ask anybody to type them
    twice — see ``app/utils/discharge_summary.py``.
    """
    row = Admission.query.get_or_404(admission_id)
    summary.write(row, user=current_user,
                  **{name: request.form.get(name)
                     for name in DischargeSummary.WRITTEN})
    db.session.commit()
    # Which elements are still blank, said now rather than found by a surveyor
    # — and "signed short" is a state this program already names elsewhere.
    short = summary.missing(row)
    flash(t("summary.saved_short", n=len(short)) if short
          else t("summary.saved"), "warning" if short else "success")
    return redirect(url_for("beds.admission", admission_id=row.id))


@beds_bp.route("/admission/<int:admission_id>/summary/given", methods=["POST"])
@module_required(MODULE)
def summary_given(admission_id):
    """Record that a copy reached the family — ACT.15 evidence 4."""
    row = Admission.query.get_or_404(admission_id)
    if summary.hand_over(row, user=current_user) is None:
        flash(t("summary.nothing_to_give"), "warning")
        return redirect(url_for("beds.admission", admission_id=row.id))
    db.session.commit()
    flash(t("summary.given"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id))


@beds_bp.route("/admission/<int:admission_id>/summary/print")
@module_required(MODULE)
def summary_print(admission_id):
    """The copy. Evidence 3 keeps one in the record, evidence 4 hands one over.

    All nine elements on one sheet, the derived ones read off the record at
    the moment of printing — so a summary printed after somebody linked the
    missing operation carries it, without anybody rewriting the document.
    """
    row = Admission.query.get_or_404(admission_id)
    return render_template(
        "beds/summary_print.html", admission=row,
        summary=summary.for_admission(row),
        elements=summary.assemble(row),
        investigations=summary.investigations_during(row),
        procedures=summary.procedures_during(row),
        meds_during=summary.medicines_during(row),
        meds_before=summary.medicines_before(row),
        # د-٦ — «come back at once if…», the hospital's own words (the same
        # text as emergency's paper); none written, a blank for the doctor.
        return_signs=(_setting("er_return_signs") or "").strip(),
        today=local_today(), generated_by=current_user)


@beds_bp.route("/admission/<int:admission_id>/discharge", methods=["POST"])
@module_required(MODULE)
def discharge(admission_id):
    """End the stay. The bed is freed by the stay closing, not by a flag."""
    row = Admission.query.get_or_404(admission_id)
    outcome = (request.form.get("outcome") or "").strip()
    # Against advice is not a one-line exit: the doctor's assessment, what
    # the family was told, who signed or refused to, and any escalation are
    # written on their own form (``utils/against_advice``). The hospital's
    # policy says whether the form closes the stay or follows the one tap.
    against = outcome == "self_discharge" and row.is_open
    if against and ama.holds_the_exit():
        return redirect(url_for("beds.against_advice", kind="stay", episode_id=row.id))
    finish_stay(row, outcome, request.form.get("note"), request.form.get("leave_reason"),
                request.form.get("leave_note"))
    if against:
        ama.closed_by_one_tap("stay", row, current_user)
        db.session.commit()
        flash(t("ama.write_it_now"), "warning")
        return redirect(url_for("beds.against_advice", kind="stay", episode_id=row.id))
    return redirect(url_for("beds.admission", admission_id=row.id))


def finish_stay(row, outcome, note=None, leave_reason=None, leave_note=None):
    """Close a stay: the bed, the reason for leaving against advice, the
    nights on the bill and the family's survey — one path for every way a
    stay ends, the form against advice included."""
    from app.utils import leave_reasons
    from app.models import ActivityLog

    # The last unit the child was in, read before the stay closes — it is
    # the unit the family is asked about.
    from app.utils.cost_centres import unit_on
    last_unit = unit_on(row, None)
    ward.discharge(row, outcome, user=current_user, note=note)
    # Against advice: why, in one tap. Never a reason to hold the discharge
    # — an empty answer is saved as empty (``utils/leave_reasons``).
    leave_reasons.record(row, row.outcome, leave_reason, leave_note)
    ActivityLog.record("stay.discharge", user_id=current_user.id, entity="admission",
                       entity_id=row.id, detail=row.outcome)
    db.session.flush()
    # The nights, at the one moment the whole stay is finally known. A
    # discharge is already a deliberate act with a form in front of it, so
    # this is not money appearing behind anybody's back — and it is said out
    # loud in the flash rather than left to be discovered on the bill.
    billed = bed_billing.charge(row, user=current_user,
                                lang=getattr(g, "lang", "ar"))
    flash(t("beds.discharged"), "success")
    if billed["periods"]:
        flash(t("beds.nights_posted", n=billed["periods"],
                total=billed["total"],
                number=billed["invoice"].invoice_number), "info")
    if billed["doses"]:
        flash(t("meds.n_doses_charged", n=billed["doses"]), "info")
    if billed["operations"]:
        flash(t("theatre.n_charged", n=billed["operations"]), "info")
    if billed["tests"]:
        flash(t("lab.n_charged", n=billed["tests"]), "info")
    if billed["rounds"]:
        flash(t("rounds.n_charged", n=billed["rounds"]), "info")
    _survey_after(row.patient, row.outcome, admission=row, doctor=row.doctor,
                  unit=last_unit)


def _survey_after(patient, how_left, unit=None, centre_key=None, **episode):
    """Ask the family how it went, once the stay has closed and been billed.

    Best effort, after the commit that matters: a WhatsApp hiccup must never
    undo a discharge. The survey remembers the unit's cost centre, so the
    rating is read per unit (``utils/feedback.after_stay``).
    """
    from flask import current_app

    from app.utils import cost_centres, feedback

    try:
        centre = (cost_centres.for_unit(unit) if unit is not None
                  else cost_centres.centre(centre_key) if centre_key else None)
        feedback.after_stay(patient, how_left,
                            centre_id=getattr(centre, "id", None),
                            user=current_user, lang=getattr(g, "lang", "ar"),
                            **episode)
        db.session.commit()
    except Exception:  # noqa: BLE001 — the discharge is already saved
        db.session.rollback()
        current_app.logger.exception("survey after the stay was not sent")


# ------------------------------------------------------------ the round -----
@beds_bp.route("/admission/<int:admission_id>/round", methods=["POST"])
@module_required(MODULE)
def round_note(admission_id):
    """One stop on the ward round.

    **Here and not on the ward blueprint**, although the ward is where it is
    used most. Three department screens post to this address — the wards,
    intensive care and the incubators — and a clinic may run any one of them
    without the others. Hanging the action off `ward` would have meant a
    nursery with no wards getting 404 on the round it walks every morning:
    the same "a module off is a module absent" rule, aimed at itself. Every
    department that has rounds has `beds` on, because the stay is here.
    """
    row = Admission.query.get_or_404(admission_id)
    try:
        ward_round.record(
            row, (request.form.get("trend") or "").strip(),
            user=current_user,
            assessment=request.form.get("assessment"),
            plan=request.form.get("plan"),
            expected_discharge=_a_date(request.form.get("expected_discharge")),
            at=_happened_at())
    except ValueError:
        db.session.rollback()
        # The blank round, refused out loud. Silence here would look exactly
        # like a round that saved, and the board would stop asking about a
        # child nobody had been to see — which is the failure the whole "not
        # rounded today" flag exists to prevent.
        flash(t("rounds.needs_trend"), "error")
        return _back_to(row)
    db.session.commit()
    flash(t("rounds.saved"), "success")
    return _back_to(row)


@beds_bp.route("/admission/<int:admission_id>/risk", methods=["POST"])
@module_required(MODULE)
def risk_assessment(admission_id):
    """Record one look at one of the three required risks — ICD.10/11/12.

    **No capability of its own, like the round**, and for the same reason: the
    person who assesses a child for falls is whoever is standing at the bed,
    and on a night shift that is nursing. A capability here would have put the
    assessment behind the ward's door twice.
    """
    row = Admission.query.get_or_404(admission_id)
    try:
        risks.record(
            row.patient, (request.form.get("kind") or "").strip(),
            user=current_user, admission=row,
            tool=request.form.get("tool"),
            level=request.form.get("level"),
            at_risk=_yes_no(request.form.get("at_risk")),
            general_measures=request.form.get("general_measures"),
            plan=request.form.get("plan"),
            family_told=_yes_no(request.form.get("family_told")),
            at=_happened_at())
    except ValueError:
        db.session.rollback()
        # Said out loud rather than swallowed. A post that quietly saved
        # nothing would leave a nurse believing the record carries an
        # assessment it does not — the failure this whole screen exists to
        # make visible, arriving through the screen itself.
        flash(t("risks.not_saved"), "error")
        return redirect(url_for("beds.admission", admission_id=row.id))
    db.session.commit()
    flash(t("risks.saved"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id))


def _yes_no(raw):
    """``"yes"``/``"no"`` as a boolean, and everything else as ``None``.

    The third state is the point: the form's blank option means nobody
    committed to an answer, which is not "no" — see the model's docstring on
    why ``at_risk`` and ``family_told`` are nullable.
    """
    said = (raw or "").strip().lower()
    if said == "yes":
        return True
    if said == "no":
        return False
    return None


# ---------------------------------------------------------------- blood -----
# GAHAR ICD.20 (requesting) and ICD.21 (transfusing). Four addresses, because
# the four things happen at four different moments and by four different
# people: a doctor orders it, the blood bank confirms the sample, two nurses
# hang the bag, and whoever is at the bedside watches it. One form holding all
# of that would have asked the person who ordered the blood to know what the
# bag's number would be.
#
# **No capability beyond the ward's**, like the round and the risk assessment:
# the person watching a transfusion at three in the morning is nursing, and a
# capability here would have put the record behind the ward's door twice.
@beds_bp.route("/admission/<int:admission_id>/blood", methods=["POST"])
@module_required(MODULE)
def blood_request(admission_id):
    """Order blood for this child — ICD.20."""
    row = Admission.query.get_or_404(admission_id)
    try:
        blood.request(
            row.patient, (request.form.get("product") or "").strip(),
            request.form.get("indication"),
            user=current_user, admission=row,
            units=request.form.get("units", type=int),
            urgency=(request.form.get("urgency") or "").strip(),
            product_note=request.form.get("product_note"),
            family_told=_yes_no(request.form.get("family_told")),
            at=_happened_at())
    except ValueError:
        db.session.rollback()
        # Said out loud. The indication is the one thing ICD.20 evidence 3 is
        # about, and a request that silently saved nothing would put the gap
        # in the blood bank instead of on this screen.
        flash(t("blood.not_requested"), "error")
        return redirect(url_for("beds.admission", admission_id=row.id))
    db.session.commit()
    flash(t("blood.requested"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id))


@beds_bp.route("/blood/<int:request_id>/sample", methods=["POST"])
@module_required(MODULE)
def blood_sample(request_id):
    """ICD.20 (ز) — the label on the sample matches the form."""
    from app.models import BloodRequest

    row = BloodRequest.query.get_or_404(request_id)
    blood.sample_checked(row, user=current_user)
    db.session.commit()
    flash(t("blood.sample_ok"), "success")
    return redirect(_blood_back(row))


@beds_bp.route("/blood/<int:request_id>/hang", methods=["POST"])
@module_required(MODULE)
def blood_hang(request_id):
    """Start one bag — ICD.21."""
    from app.models import BloodRequest, User

    row = BloodRequest.query.get_or_404(request_id)
    # د-٨ — the bag goes up on this child's band, never another's.
    from app.utils import band_scan

    why = band_scan.check(row.patient_id, request.form.get("band"))
    if why:
        flash(band_scan.say(why, getattr(g, "lang", "ar")), "error")
        return redirect(_blood_back(row))
    # The second name is chosen from the ward's own people and checked against
    # the user table, because the whole of ICD.21's intent is that two people
    # looked — and a name typed into a box is not a person who looked.
    second = User.query.get(request.form.get("checked_by", type=int) or 0)
    try:
        bag = blood.hang(row, unit_code=request.form.get("unit_code"),
                   given_by=current_user, checked_by=second,
                   bag_checked=_yes_no(request.form.get("bag_checked")),
                   bag_note=request.form.get("bag_note"),
                   rate=request.form.get("rate"), at=_happened_at())
    except ValueError:
        db.session.rollback()
        flash(t("blood.not_hung"), "error")
        return redirect(_blood_back(row))
    if band_scan.scanned(request.form.get("band")) and bag is not None:
        bag.band_scanned = True
    db.session.commit()
    flash(t("blood.hung"), "success")
    return redirect(_blood_back(row))


@beds_bp.route("/blood/bag/<int:bag_id>/watch", methods=["POST"])
@module_required(MODULE)
def blood_watch(bag_id):
    """ICD.21 evidence 4 — one set of readings taken to watch the bag."""
    from app.models import Transfusion

    bag = Transfusion.query.get_or_404(bag_id)
    try:
        blood.watch(bag, user=current_user, at=_happened_at(),
                    temperature_c=request.form.get("temperature_c", type=float),
                    pulse_bpm=request.form.get("pulse_bpm", type=int),
                    resp_rate=request.form.get("resp_rate", type=int),
                    spo2=request.form.get("spo2", type=int),
                    bp_systolic=request.form.get("bp_systolic", type=int),
                    bp_diastolic=request.form.get("bp_diastolic", type=int),
                    note=(request.form.get("note") or "").strip() or None)
    except ValueError:
        db.session.rollback()
        # An empty reading would clear «محدّش بيشوفه» without anybody having
        # gone near the child — the same refusal the blank round is built on.
        flash(t("blood.needs_a_reading"), "error")
        return redirect(_blood_back(bag.request))
    db.session.commit()
    flash(t("blood.watched"), "success")
    return redirect(_blood_back(bag.request))


@beds_bp.route("/blood/bag/<int:bag_id>/finish", methods=["POST"])
@module_required(MODULE)
def blood_finish(bag_id):
    """The bag is down — and whether anything happened, or not."""
    from app.models import Transfusion

    bag = Transfusion.query.get_or_404(bag_id)
    blood.finish(bag, reaction=_yes_no(request.form.get("reaction")),
                 reaction_note=request.form.get("reaction_note"),
                 stopped_early=bool(request.form.get("stopped_early")),
                 at=_happened_at())
    db.session.commit()
    flash(t("blood.finished"), "success")
    return redirect(_blood_back(bag.request))


@beds_bp.route("/blood/<int:request_id>/cancel", methods=["POST"])
@module_required(MODULE)
def blood_cancel(request_id):
    """The blood is not going to be given."""
    from app.models import BloodRequest

    row = BloodRequest.query.get_or_404(request_id)
    if blood.cancel(row, reason=request.form.get("cancel_reason")) is None:
        # A request a bag was already hung against cannot be un-asked.
        flash(t("blood.cannot_cancel"), "error")
        return redirect(_blood_back(row))
    db.session.commit()
    flash(t("blood.cancelled"), "info")
    return redirect(_blood_back(row))


@beds_bp.route("/watch")
@module_required(MODULE)
def watch():
    """What the ward has to look at **right now**, across every open stay.

    **This screen is the door three readers did not have.** `blood.unwatched`,
    `blood.emergencies_waiting` and `risks.unassessed` were written, tested and
    reachable from nothing — the exact failure this project has now found on
    itself seven times, and the one the file screen was rebuilt for.

    Three questions, and each is a *now* question, which is why they are on one
    board and not three: a bag going into a child with nothing written down, an
    emergency unit nobody has issued, and a stay whose required risks nobody
    has looked at. A ward manager asks all three standing in the same doorway.

    Read-only, and nothing here sends or books. Every row is a link to the stay
    where the thing is actually done.
    """
    stays = (Admission.query.filter(Admission.discharged_at.is_(None))
             .order_by(Admission.admitted_at).all())
    watching = []
    for stay in stays:
        bags = blood.unwatched(stay)
        gaps = risks.unassessed(risks.panel(stay))
        if bags or gaps:
            watching.append({"stay": stay, "bags": bags, "risks": gaps})
    # **والخامسة والسادسة على نفس الباب.** الدوكسترينج فوق بيقول إن مدير
    # القسم بيسأل التلاتة وهو واقف في نفس الباب — والاتنين دول من نفس
    # الشكل بالظبط: حاجة **دلوقتي**، ليها مكان واحد بتتعمل فيه، ومحدّش
    # عنده شاشة بتقولها.
    #
    # وأمر تقييد خلص والطفل لسه مربوط هو أخطرهم: مش ورقة ناقصة، ده تقييد
    # بقى من غير إذن، وبيعدّي لأن مفيش حاجة بتتغيّر على أي شاشة لما ساعة
    # تعدّي.
    from app.utils import restraint as tied
    from app.utils import resuscitation as cpr
    from app.utils import deterioration as _det
    from app.utils import verbal_order as vo
    from app.utils import refusal as no
    from app.utils import lines as _lines
    from app.utils import opinions as op
    from app.utils import nutrition as food
    from app.utils import responsibility as _who
    from app.utils import pain as _pain
    from app.utils import nursing as _nursing
    watch_minutes = tied.interval_minutes()
    # بتتحسب هنا بأسماء كاملة بدل ما تتكسر جوّه الاستدعاء — سطر
    # زي `food.\n    assessed_but...` بيشتغل، بس بيخفي الندا عن أي
    # حاجة بتدوّر عليه، وده اللي الحارس مسكه.
    _food_gaps = food.assessed_but_nothing_ordered(limit=20)
    _food_unassessed = food.ordered_without_assessment(limit=20)
    _food_family = food.unanswered_family_food(limit=20)
    return render_template("beds/watch.html", rows=watching,
                           emergencies=blood.emergencies_waiting(),
                           open_stays=len(stays),
                           restraints_expired=tied.expired(),
                           restraints_unlimited=tied.no_limit_set(),
                           restraints_unwatched=tied.unwatched(),
                           restraint_minutes=watch_minutes,
                           resus_running=cpr.running(),
                           # GSR.10 / ICD.22 — نداء تدهور مفتوح: محدّش وصل،
                           # أو وصل ومحدّش كتب اللي اتعمل.
                           calls_open=_det.open_calls(limit=20),
                           call_late=_det.late,
                           resus_unanswered=cpr.never_answered(limit=20),
                           # وسابعة من نفس الشكل: أمر شفهي لسه ناقصه
                           # قراية بصوت عالي أو تأكيد من اللي قاله.
                           # ودي مش ورقة ناقصة كمان — ده أمر علاج
                           # شغّال محدّش راجعه.
                           verbal_open=vo.open_orders(limit=20),
                           verbal_late=vo.late(limit=20),
                           verbal_gaps=vo.missing,
                           # وتامنة: خرجوا ضد النصيحة ومفيش لهم
                           # استمارة رفض. **ودي القراية اللي مكانش ينفع
                           # تتسأل قبل ما الاستمارة تبقى موجودة** —
                           # البرنامج كان عارف إن الطفل مشي، وما كانش
                           # عنده الطرف التاني من المقارنة.
                           refusals_missing=no.undocumented(limit=20),
                           refusals_short=no.incomplete(limit=20),
                           # ودي حقيقة تانية غير «ناقصها بند»: المحتوى
                           # حاجة والدليل إن اللي رفض شافها حاجة تانية.
                           # ورقة مكتوبة صح ومحدّش وقّع عليها دعوى مش
                           # مستند — نفس قاعدة `Consent` بالظبط.
                           refusals_unsigned=no.unsigned(limit=20),
                           # وتاسعة: قسطرة عالية الخطورة من غير ملصق.
                           # النية بتقول العاقبة بالنص — المادة الغلط من
                           # **الطريق الغلط** — والملصق هو اللي بيمنعها.
                           lines_unlabelled=_lines.unlabelled_high_risk(
                               limit=20),
                           lines_left_in=_lines.still_in_after_discharge(
                               limit=20),
                           lines_unnamed=_lines.unnamed_other(limit=20),
                           # وحادية عشر: قسطرة وصلت لمدة سياسة المستشفى
                           # لنوعها — ساكتة لحد ما المستشفى تكتب رقمها.
                           lines_over=_lines.over_policy(limit=20),
                           # وعاشرة: طلب استشارة عدّى مهلة العيادة ولسه
                           # من غير رد. نية `ACT.10` بتسمّي «الرد
                           # المتأخّر» كشكل فشل بالنص.
                           # **واللي مستنّي بيبان حتى لو المهلة
                           # مش مكتوبة.** `overdue` ساكتة من غير رقم
                           # العيادة — وطلب استشارة محدّش رد عليه
                           # مايبقاش مخفي علشان المستشفى ما كتبتش
                           # سياستها لسه.
                           opinions_waiting=op.waiting(limit=20),
                           opinions_overdue=op.overdue(limit=20),
                           opinions_short=op.incomplete(limit=20),
                           # وحداشر: تقييم تغذية قال «محتاج نظام خاص»
                           # ومحدّش كتب أكل. النية بتقول إن التقييم
                           # **لازم** يأدّي لحاجة — والصف ده بيبان
                           # مكتمل في أي جرد، علشان كده محتاج قراية.
                           food_nothing_ordered=_food_gaps,
                           food_no_assessment=_food_unassessed,
                           food_family_unanswered=_food_family,
                           # واتناشر: **مين مسؤول** — `ACT.07`. إقامة
                           # مفتوحة ومحدّش مسؤول عنها، وطبيب سلّم
                           # ومحدّش استلم. والتانية هي الخطر: الصف
                           # بيبان إنه اتسلّم، والأول ماشي وهو فاكر
                           # إنها مشيت.
                           mrp_missing=_who.without_mrp(limit=20),
                           mrp_limbo=_who.in_limbo(limit=20),
                           # وأربعتاشر: **تسليم مستني الاستلام** — `ACT.08`.
                           # وردية سلّمت ومحدّش استلم، وطفل اتنقل لقسم
                           # والقسم ما استلموش.
                           handovers_waiting=_handover_waiting(),
                           # وتلتاشر: **الألم** — `ICD.09`. اتفرز وطلع
                           # فيه ألم ومحدّش قيّمه؛ وإقامة محدّش فرزها
                           # خالص؛ وتقييم محدّش رجع له. والأولانية هي
                           # اللي بتبان مكتملة: أداة ورقم ووقت واسم.
                           pain_unassessed=_pain.positive_without_assessment(
                               limit=20),
                           pain_unscreened=_pain.unscreened_stays(limit=20),
                           pain_awaiting=_pain.awaiting_reassessment(limit=20),
                           pain_overdue=_pain.overdue_reassessment(limit=20),
                           pain_hours=_pain.reassess_hours(),
                           pain_gaps=_pain.missing,
                           # وأربعتاشر: **تقييم التمريض** — `ICD.07`.
                           # إقامة محدّش عمل لها تقييم أول، واللي عدّت
                           # عليهم مهلة العيادة، واللي عدّى وقت إعادتهم.
                           # والتلاتة بتشتغل من غير رقم للأولى وبرقم
                           # للتانية والتالتة — نفس شكل الألم.
                           nursing_missing=_nursing.without_initial(limit=20),
                           nursing_late=_nursing.late_initial(limit=20),
                           nursing_overdue=_nursing.overdue_reassessment(
                               limit=20),
                           nursing_hours=_nursing.initial_hours())


def _ward_people():
    """Who can be named as the second pair of eyes on a bag.

    ICD.21's intent is about *misidentification*, so the second checker is
    picked from the people this clinic actually employs rather than typed —
    a name in a free box is not a person who looked.
    """
    from app.models import User

    return (User.query.filter(User.is_active.is_(True))
            .order_by(User.full_name).all())


# ------------------------------------------------- التغذية `ICD.13` ----
@beds_bp.route("/stay/<int:admission_id>/nutrition", methods=["POST"])
@module_required(MODULE)
def nutrition_assess(admission_id):
    """تقييم تغذية — دليل ٣ و٥."""
    from app.utils import nutrition as food

    stay = db.get_or_404(Admission, admission_id)
    try:
        food.assess(stay.patient, user=current_user, admission=stay,
                    findings=request.form.get("findings"),
                    plan=request.form.get("plan"),
                    needs=_tri(request.form.get("needs")))
    except ValueError:
        db.session.rollback()
        flash(t("food.not_saved"), "error")
        return _stay_back(admission_id, "#food")
    db.session.commit()
    flash(t("food.assessed"), "success")
    return _stay_back(admission_id, "#food")


@beds_bp.route("/stay/<int:admission_id>/diet", methods=["POST"])
@module_required(MODULE)
def diet_order(admission_id):
    """أمر أكل — (د)(٣).

    والنظام لازم يكون من **قايمة العيادة**؛ المسار بيرفض غير كده علشان
    ما يبقاش في الملف صف بيشاور على حاجة محدّش عرّفها.
    """
    from app.utils import nutrition as food

    stay = db.get_or_404(Admission, admission_id)
    try:
        food.order(stay.patient, request.form.get("diet_key"),
                   user=current_user, admission=stay,
                   detail=request.form.get("detail"),
                   meal_times=request.form.get("meal_times"),
                   family_food=_tri(request.form.get("family_food")),
                   family_note=request.form.get("family_note"))
    except ValueError:
        db.session.rollback()
        flash(t("food.not_saved"), "error")
        return _stay_back(admission_id, "#food")
    db.session.commit()
    flash(t("food.ordered"), "success")
    return _stay_back(admission_id, "#food")


@beds_bp.route("/diet/<int:order_id>/stop", methods=["POST"])
@module_required(MODULE)
def diet_stop(order_id):
    """الأمر وقف — **لحظة مش مسح**."""
    from app.models import DietOrder
    from app.utils import nutrition as food

    row = db.get_or_404(DietOrder, order_id)
    food.stop(row, user=current_user)
    db.session.commit()
    flash(t("food.stopped"), "success")
    return _stay_back(row.admission_id, "#food") if row.admission_id else \
        redirect(url_for("patients.view", patient_id=row.patient_id) + "#food")


def _tri(raw):
    """ثلاثية من الشاشة: «» محدّش قال · ``yes`` · ``no``."""
    value = (raw or "").strip()
    if value == "yes":
        return True
    if value == "no":
        return False
    return None


# ------------------------------------------ القساطر والأنابيب `CSS.03` ----
@beds_bp.route("/stay/<int:admission_id>/line", methods=["POST"])
@module_required(MODULE)
def line_insert(admission_id):
    """قسطرة أو أنبوبة اتركّبت.

    **ومفيش صلاحية زيادة عن القسم**، لأن اللي بيركّب كانيولا أو أنبوبة
    معدة تمريض في أغلب الوقت — ونفس اللي بيركّبها هو اللي المفروض
    يسجّلها، وإلا بتتسجّل بعدين من الذاكرة أو ما بتتسجّلش.
    """
    from app.utils import lines as _lines

    stay = db.get_or_404(Admission, admission_id)
    try:
        _lines.insert(stay.patient, (request.form.get("kind") or "").strip(),
                      user=current_user, admission=stay,
                      site=request.form.get("site"),
                      size=request.form.get("size"),
                      label=request.form.get("label"),
                      kind_note=request.form.get("kind_note"),
                      tip=request.form.get("tip"))
    except ValueError:
        db.session.rollback()
        flash(t("lines.not_saved"), "error")
        return _stay_back(admission_id, "#lines")
    db.session.commit()
    flash(t("lines.inserted"), "success")
    return _stay_back(admission_id, "#lines")


@beds_bp.route("/line/<int:line_id>/label", methods=["POST"])
@module_required(MODULE)
def line_label(line_id):
    """(ب) الملصق — والقايمة اللي بتلاقي الناقص هي اللي بتقفله."""
    from app.models import Line
    from app.utils import lines as _lines

    row = db.get_or_404(Line, line_id)
    _lines.label(row, request.form.get("label"))
    db.session.commit()
    flash(t("lines.labelled"), "success")
    return _stay_back(row.admission_id, "#lines") if row.admission_id else \
        redirect(url_for("patients.view", patient_id=row.patient_id) + "#lines")


@beds_bp.route("/line/<int:line_id>/tip", methods=["POST"])
@module_required(MODULE)
def line_tip(line_id):
    """مكان الطرف بعد الأشعة — بيتكتب بعد التركيب، لما الصورة تطلع."""
    from app.models import Line
    from app.utils import lines as _lines

    row = db.get_or_404(Line, line_id)
    _lines.set_tip(row, request.form.get("tip"))
    db.session.commit()
    flash(t("lines.tip_saved"), "success")
    return _stay_back(row.admission_id, "#lines") if row.admission_id else \
        redirect(url_for("patients.view", patient_id=row.patient_id) + "#lines")


@beds_bp.route("/line/<int:line_id>/side", methods=["POST"])
@module_required(MODULE)
def line_side(line_id):
    """«سُرّية» قديمة: وريدي ولا شرياني. الشخص اللي شايف الطفل هو اللي
    بيقول، والتحديد بيتكتب في سجل النشاط باسمه."""
    from app.models import ActivityLog, Line
    from app.utils import lines as _lines

    row = db.get_or_404(Line, line_id)
    try:
        _lines.set_side(row, (request.form.get("side") or "").strip())
    except ValueError:
        db.session.rollback()
        flash(t("lines.not_saved"), "error")
    else:
        ActivityLog.record("line.side", user_id=current_user.id, entity="line",
                           entity_id=row.id, detail=row.kind)
        db.session.commit()
        flash(t("lines.side_saved"), "success")
    return _stay_back(row.admission_id, "#lines") if row.admission_id else \
        redirect(url_for("patients.view", patient_id=row.patient_id) + "#lines")


@beds_bp.route("/lines/policy", methods=["GET", "POST"])
@module_required(MODULE)
def line_policy():
    """مدة سياسة المستشفى لكل نوع قسطرة.

    **رقم المستشفى، مش رقمنا.** GAHAR بيسيب حزم منع عدوى القساطر لسياسة
    المستشفى (IPC، الحزم أ وب)، فالبرنامج ما بيحطش مدة من عنده. نوع من غير
    رقم ما لهوش تنبيه. التعديل للأدمن، وبيتكتب في سجل النشاط بالقديم
    والجديد.
    """
    from app.models import ActivityLog, LINE_OFFERED
    from app.utils import lines as _lines

    if request.method == "POST":
        if not current_user.is_admin:
            abort(403)
        before = _lines.policy()
        changed = []
        try:
            for kind in LINE_OFFERED:
                raw = (request.form.get(kind) or "").strip()
                was = before.get(kind)
                now = int(raw) if raw else None
                if now == 0:
                    now = None
                if was != now:
                    _lines.set_policy(kind, now or "")
                    changed.append(f"{kind}:{was or '-'}→{now or '-'}")
        except ValueError:
            db.session.rollback()
            flash(t("lines.policy_bad"), "error")
            return redirect(url_for("beds.line_policy"))
        if changed:
            ActivityLog.record("line.policy", user_id=current_user.id,
                               entity="settings", detail="; ".join(changed)[:250])
        db.session.commit()
        flash(t("lines.policy_saved"), "success")
        return redirect(url_for("beds.line_policy"))
    return render_template("beds/line_policy.html", kinds=LINE_OFFERED,
                           rules=_lines.policy(),
                           over=_lines.over_policy(limit=50))


@beds_bp.route("/line/<int:line_id>/remove", methods=["POST"])
@module_required(MODULE)
def line_remove(line_id):
    """اتشالت — **لحظة مش مسح**."""
    from app.models import Line
    from app.utils import lines as _lines

    row = db.get_or_404(Line, line_id)
    _lines.remove(row, user=current_user,
                  reason=request.form.get("reason"))
    db.session.commit()
    flash(t("lines.removed"), "success")
    return _stay_back(row.admission_id, "#lines") if row.admission_id else \
        redirect(url_for("patients.view", patient_id=row.patient_id) + "#lines")


# ------------------------------------------------- التقييد والإنعاش ----
def _stay_back(admission_id, anchor):
    """رجوع لشاشة الإقامة.

    **اسم المسار `beds.admission` مش `beds.stay`.** الستّ مسارات اللي
    تحت كانوا كلهم بيرجّعوا على اسم مش موجود، والاختبارات كانت بتعدّي
    لأنها بتنده الدوال على طول — أول ضغطة من شاشة كانت هتقع.
    """
    return redirect(url_for("beds.admission", admission_id=admission_id)
                    + anchor)


@beds_bp.route("/stay/<int:admission_id>/restraint", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def restraint_start(admission_id):
    """أمر تقييد — `CSS.12` (أ) و(ب).

    **الصلاحية هنا مش زي التثقيف.** التثقيف متعدّد التخصصات بالنص، وده
    أمر طبيب بالنص كمان — والفرق ده مكتوب في المعيارين نفسهم.
    """
    from app.utils import restraint as tied

    stay = db.get_or_404(Admission, admission_id)
    try:
        tied.start(stay.patient, (request.form.get("kind") or "").strip(),
                   request.form.get("reason"), current_user,
                   method=request.form.get("method"),
                   alternatives=request.form.get("alternatives"),
                   valid_until=_a_moment("valid_until"),
                   admission=stay)
    except ValueError:
        db.session.rollback()
        flash(t("restraint.needs_reason_and_order"), "error")
        return _stay_back(admission_id, "#restraint")
    db.session.commit()
    flash(t("restraint.started"), "success")
    return _stay_back(admission_id, "#restraint")


@beds_bp.route("/restraint/<int:restraint_id>/renew", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def restraint_renew(restraint_id):
    """تجديد — (ز). صف جديد، والقديم بيتقفل."""
    from app.models import Restraint
    from app.utils import restraint as tied

    row = db.get_or_404(Restraint, restraint_id)
    tied.renew(row, current_user, valid_until=_a_moment("valid_until"))
    db.session.commit()
    flash(t("restraint.renewed"), "success")
    return _stay_back(row.admission_id, "#restraint")


@beds_bp.route("/restraint/<int:restraint_id>/end", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def restraint_end(restraint_id):
    """فكّ التقييد — (ط)."""
    from app.models import Restraint
    from app.utils import restraint as tied

    row = db.get_or_404(Restraint, restraint_id)
    tied.end(row, current_user, reason=request.form.get("reason"))
    db.session.commit()
    flash(t("restraint.ended"), "success")
    return _stay_back(row.admission_id, "#restraint")


@beds_bp.route("/stay/<int:admission_id>/arrest", methods=["POST"])
@module_required(MODULE)
def resus_start(admission_id):
    """توقّف اتعرف — `CSS.05`.

    **ومفيش صلاحية زيادة عن القسم.** اللي بيشوف الطفل واقف هو اللي بيفتح
    السجل، ومش هيبقى دايماً طبيب — ودليل ٣ بيقول إن حامل الإنعاش الأساسي
    بيبدأ **فوراً**. شاشة بترفض بتحوّل الثواني دي لورق يتكتب بعدين.
    """
    from app.utils import resuscitation as cpr

    stay = db.get_or_404(Admission, admission_id)
    cpr.start(stay.patient, user=current_user,
              place=request.form.get("place"), admission=stay)
    db.session.commit()
    flash(t("resus.started"), "success")
    return _stay_back(admission_id, "#arrest")


@beds_bp.route("/arrest/<int:resus_id>/mark", methods=["POST"])
@module_required(MODULE)
def resus_mark(resus_id):
    """الاستغاثة اتبعتت، أو الفريق وصل — (هـ) و(و).

    زرار واحد لكل لحظة، مش فورم بتتملّى بعدين: الأوقات دي هي بالظبط اللي
    الذاكرة بتضيّعها، والمعيار بيقيس عليها.
    """
    from app.models import Resuscitation
    from app.utils import resuscitation as cpr

    row = db.get_or_404(Resuscitation, resus_id)
    what = (request.form.get("what") or "").strip()
    if what == "called":
        cpr.called(row)
    elif what == "team":
        cpr.team_arrived(row, lead=current_user)
    else:
        flash(t("resus.not_saved"), "error")
        return _stay_back(row.admission_id, "#arrest")
    db.session.commit()
    flash(t("resus.marked"), "success")
    return _stay_back(row.admission_id, "#arrest")


@beds_bp.route("/arrest/<int:resus_id>/finish", methods=["POST"])
@module_required(MODULE)
def resus_finish(resus_id):
    """خلص — النتيجة واللي اتعمل (ح)."""
    from app.models import Resuscitation
    from app.utils import resuscitation as cpr

    row = db.get_or_404(Resuscitation, resus_id)
    try:
        cpr.finish(row, (request.form.get("outcome") or "").strip(),
                   management=request.form.get("management"),
                   user=current_user)
    except ValueError:
        db.session.rollback()
        flash(t("resus.not_saved"), "error")
        return _stay_back(row.admission_id, "#arrest")
    db.session.commit()
    flash(t("resus.finished"), "success")
    return _stay_back(row.admission_id, "#arrest")


def _a_moment(field):
    """``datetime-local`` من الفورم، أو ``None``.

    و``None`` هنا معناها **محدّش حطّ مدة** — وهي بنفسها ملاحظة بتتعدّ على
    الشاشة، مش قيمة فاضية بتتجاهل.
    """
    from datetime import datetime

    raw = (request.form.get(field) or "").strip()
    if not raw:
        return None
    for shape in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, shape)
        except ValueError:
            continue
    return None


def _blood_back(request_row):
    """Back to the stay the blood belongs to, or to the board without one."""
    if request_row is not None and request_row.admission_id:
        return url_for("beds.admission", admission_id=request_row.admission_id)
    return url_for("beds.index")


def _back_to(admission):
    """Back to the screen the round was written from.

    The referrer decides, because one address serves three department boards
    and the stay screen — but it is matched against our own endpoints rather
    than followed, since a redirect that trusts a request header is an open
    redirect wherever it appears.
    """
    here = request.referrer or ""
    for endpoint in ("ward.index", "icu.index", "nicu.index"):
        try:
            known = url_for(endpoint)
        except BuildError:
            continue
        if here.endswith(known):
            return redirect(known)
    return redirect(url_for("beds.admission", admission_id=admission.id))


def _theatre_rooms():
    """The operating rooms, or nothing at all when the module is off."""
    from app.utils.facility import module_enabled

    if not module_enabled("theatres"):
        return []
    from app.models.theatre import Theatre

    return (Theatre.query.filter(Theatre.is_active.is_(True))
            .order_by(Theatre.sort_order, Theatre.id).all())


def _a_date(raw):
    """A date the screen sent, or nothing. Never today by default: an expected
    discharge nobody typed is not a plan, and defaulting it would put one in
    the record."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _happened_at():
    """When the round happened, in UTC.

    The screen offers the clinic's local wall clock prefilled with now,
    because a doctor typing this at eleven is recording a round they walked at
    nine. Converting is not optional: comparing a local time against stored
    UTC is the mistake this program has already paid for in four money
    reports. Unparseable falls back to now — a round with the wrong minute on
    it is worth more than a round nobody wrote down.
    """
    raw = (request.form.get("at") or "").strip()
    if raw:
        for shape in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
            try:
                return to_utc(datetime.strptime(raw, shape))
            except ValueError:
                continue
    return datetime.utcnow()


@beds_bp.route("/order/<int:order_id>/answer", methods=["POST"])
@module_required(MODULE)
def answer_query(order_id):
    """The doctor's reply to the clinical pharmacist's question.

    **Here and not on the pharmacy screen**, which is where the first version
    put it — and the doctor could not open that screen at all, because the
    `pharmacy` module is not theirs. A question that can only be answered on a
    screen the person who has to answer it cannot reach is a question nobody
    answers, and the pharmacist would have gone on waiting with no way to tell
    that from being ignored.

    So the question arrives on the stay screen, where the doctor is standing
    with the chart in front of them, and the reply goes back from there.
    """
    from app.models.medication import MedicationOrder
    from app.utils import clinical_pharmacy

    row = db.get_or_404(MedicationOrder, order_id)
    try:
        clinical_pharmacy.answer(row, note=request.form.get("note"),
                                 user=current_user)
    except ValueError:
        db.session.rollback()
        flash(t("cpharm.nothing_asked"), "error")
        return redirect(url_for("beds.admission",
                                admission_id=row.admission_id))
    db.session.commit()
    flash(t("cpharm.answered"), "success")
    return redirect(url_for("beds.admission", admission_id=row.admission_id))


@beds_bp.route("/intervention/<int:row_id>/respond", methods=["POST"])
@module_required(MODULE)
def respond_intervention(row_id):
    """The prescriber's answer to a clinical pharmacist's intervention (ص-١):
    accepted, accepted with a change, or rejected — on the stay screen, for
    the same reason the question is answered here. It changes no order: the
    change itself is the doctor's, written where orders are written."""
    from flask import abort

    from app.models import ActivityLog, PharmacyIntervention
    from app.utils import pharmacy_interventions as cpi

    if not (current_user.is_admin or current_user.can("medication_order")):
        abort(403)
    row = db.get_or_404(PharmacyIntervention, row_id)
    try:
        cpi.respond(row, (request.form.get("response") or "").strip(),
                    note=request.form.get("note"), user=current_user)
    except cpi.InterventionError as err:
        db.session.rollback()
        flash(t(str(err)), "error")
        return redirect(url_for("beds.admission",
                                admission_id=row.admission_id))
    ActivityLog.record("pharmacy.intervention_answer", user_id=current_user.id,
                       entity="admission", entity_id=row.admission_id,
                       detail=f"{row.number} {row.response}")
    db.session.commit()
    flash(t("cpi.answered", number=row.number), "success")
    return redirect(url_for("beds.admission", admission_id=row.admission_id))


# ------------------------------------------------------- the drug round -----
@beds_bp.route("/drugs")
@module_required(MODULE)
def drugs():
    """The station board: every child owed something, most overdue first.

    Whoever is on at three in the morning covers more than one ward, so this
    is the whole hospital by default and narrows to one kind of department
    from the link on that department's screen.

    A child on nothing is deliberately not a row. They are on every other ward
    screen; putting them here as well would bury the four who are actually
    owed a dose under the twenty who are not.
    """
    kind = (request.args.get("kind") or "").strip() or None
    from app.utils.allergy import check_drug

    return render_template("beds/drugs.html",
                           rows=drug_round.board(kind), kind=kind,
                           # The allergy said where the dose is given, not
                           # only where it was written.
                           allergy_of=lambda o, p: check_drug(p, drug=o.drug, name=o.drug_name),
                           **_skin_helpers(),
                           levels=drug_round, routes=ROUTES,
                           outcomes=DOSE_OUTCOMES)


@beds_bp.route("/drug-search")
@module_required(MODULE)
def drug_search():
    """Autocomplete for the order box — the same search the prescription
    writer and the visit screen use.

    A thin route of its own rather than borrowing the one under ``visits``:
    that address is behind the visits module, and while every department
    capability happens to switch visits on today, a ward whose autocomplete
    stops working because somebody turned off an unrelated module is a bug
    waiting on a settings change.
    """
    from flask import jsonify

    from app.utils.drug_search import search_drugs

    return jsonify(search_drugs(request.args.get("q"),
                                lang=getattr(g, "lang", "ar"), limit=12))


@beds_bp.route("/admission/<int:admission_id>/medication", methods=["POST"])
@module_required(MODULE)
@capability_required("medication_order")
def add_medication(admission_id):
    """Write a standing order.

    Behind ``medication_order`` and not behind the module, because deciding
    what a child is on and giving it are two jobs — the oldest safety rule on
    a ward, and the one the module gate is too coarse to express.
    """
    row = Admission.query.get_or_404(admission_id)
    drug = db.session.get(Drug, request.form.get("drug_id", type=int))
    try:
        written = drug_round.order(
            row,
            (request.form.get("drug_name") or "").strip() or (
                drug.trade_name if drug else ""),
            user=current_user, drug=drug,
            dose=request.form.get("dose"),
            route=(request.form.get("route") or "oral").strip(),
            every_hours=request.form.get("every_hours", type=int),
            is_prn=bool(request.form.get("is_prn")),
            min_gap_hours=request.form.get("min_gap_hours", type=int),
            # What comes off the shelf when this is given, and how many units
            # of it. Left empty the order works exactly as before and touches
            # neither the stock nor the bill.
            store_item_id=request.form.get("store_item_id", type=int),
            units_per_dose=request.form.get("units_per_dose", type=int),
            note=request.form.get("note"),
            # GAHAR MMS.11 (e) — in the doctor's words.
            indication=request.form.get("indication"),
            max_per_day=request.form.get("max_per_day"),
            rate=request.form.get("rate"),
            course_days=request.form.get("course_days", type=int))
        # From «عادتك» (ج-٤): counted as taken.
        if row.visit is not None:
            from app.utils import doctor_patterns
            doctor_patterns.note_taken(row.visit, current_user, request.form, "drug",
                                       getattr(written, "drug_id", None))
    except ValueError as why:
        db.session.rollback()
        # Each refusal names itself. "You did not say which drug" and "you did
        # not say how often" send whoever is at the keyboard to two different
        # boxes, and one message for both wastes the trip.
        flash(t({"no drug": "meds.needs_drug",
                 "no interval": "meds.needs_interval"}.get(
                     str(why), "meds.refused")), "error")
        return redirect(url_for("beds.admission", admission_id=row.id))
    db.session.commit()
    flash(t("meds.ordered"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id))


@beds_bp.route("/admission/<int:admission_id>/dose")
@module_required(MODULE)
def dose_for(admission_id):
    """JSON for the order form (د-٣): the dose for this child by the clinic's
    own rules, the weight it was worked from with its date, and the allergy —
    a suggestion the doctor presses to use (``utils/dose_hint``)."""
    from flask import jsonify

    from app.utils import dose_hint

    row = Admission.query.get_or_404(admission_id)
    drug = db.session.get(Drug, request.args.get("drug_id", type=int) or 0)
    return jsonify(dose_hint.for_patient(row.patient, drug, request.args.get("name"),
                                         lang=getattr(g, "lang", "ar")))


@beds_bp.route("/admission/<int:admission_id>/infusion")
@module_required(MODULE)
def infusion_rate(admission_id):
    """JSON for the order form (ع-٣): the doctor's dose per kilo as mL an
    hour, from the syringe they write and the child's latest weight —
    arithmetic only (``utils/infusion``)."""
    from flask import jsonify

    from app.utils import infusion
    from app.utils.dosing import latest_weight

    row = Admission.query.get_or_404(admission_id)
    weight = request.args.get("weight") or latest_weight(row.patient)
    try:
        out = infusion.rate(request.args.get("dose"), request.args.get("unit"), weight,
                            request.args.get("amount"), request.args.get("volume"))
    except infusion.InfusionError as why:
        return jsonify({"error": t("infusion.err_" + str(why)), "weight": weight})
    out["weight"] = float(weight)
    return jsonify(out)


@beds_bp.route("/admission/<int:admission_id>/weight", methods=["POST"])
@module_required(MODULE)
def record_weight(admission_id):
    """Today's weight, from the stay — the dose by weight is worked from it."""
    from app.utils import dose_hint

    row = Admission.query.get_or_404(admission_id)
    kg = request.form.get("weight_kg", type=float)
    if dose_hint.weigh(row.patient, kg, visit_id=row.visit_id, source="ward") is None:
        flash(t("er_dose.err_weight"), "error")
    else:
        db.session.commit()
        flash(t("er_dose.weight_saved", kg=round(kg, 2)), "success")
    return redirect(url_for("beds.admission", admission_id=row.id) + "#treatment")


@beds_bp.route("/medication/<int:order_id>/stop", methods=["POST"])
@module_required(MODULE)
@capability_required("medication_order")
def stop_medication(order_id):
    """Stop an order. Its doses stay — a drug that was stopped is not a drug
    the child was never on, and the file has to be able to say what they were
    on last Tuesday."""
    row = MedicationOrder.query.get_or_404(order_id)
    drug_round.stop(row, user=current_user, reason=request.form.get("reason"))
    db.session.commit()
    flash(t("meds.stopped"), "success")
    return redirect(url_for("beds.admission", admission_id=row.admission_id))


@beds_bp.route("/medication/<int:order_id>/dose", methods=["POST"])
@module_required(MODULE)
def dose(order_id):
    """Given, held, or refused — recorded by whoever stood at the bed.

    **Not** behind ``medication_order``: giving is the nurse's act, and it is
    the whole reason the two are separate capabilities.
    """
    row = MedicationOrder.query.get_or_404(order_id)
    outcome = (request.form.get("outcome") or "given").strip()
    # د-٨ — the band of another child is refused; under «required» no band is.
    from app.utils import band_scan

    if outcome == "given":
        why = band_scan.check(row.patient_id, request.form.get("band"))
        if why:
            flash(band_scan.say(why, getattr(g, "lang", "ar")), "error")
            return _back_from_dose(row)
    try:
        dose_row = drug_round.give(row, outcome,
                        user=current_user, at=_happened_at(),
                        reason=request.form.get("reason"),
                        note=request.form.get("note"))
    except drug_round.NoReason:
        db.session.rollback()
        flash(t("meds.needs_reason"), "error")
        return _back_from_dose(row)
    except drug_round.SkinTestFirst as why:
        db.session.rollback()
        flash(t("skin_test.err_" + ("positive" if str(why) == "skin_positive" else "needed")),
              "error")
        return _back_from_dose(row)
    except drug_round.TooSoon as floor:
        db.session.rollback()
        flash(t("meds.too_soon", at=to_local(floor.args[0]).strftime("%H:%M")),
              "error")
        return _back_from_dose(row)
    except ValueError:
        db.session.rollback()
        flash(t("meds.refused"), "error")
        return _back_from_dose(row)
    if outcome == "given" and band_scan.scanned(request.form.get("band")):
        dose_row.band_scanned = True
    db.session.commit()
    flash(t("meds.recorded"), "success")
    return _back_from_dose(row)


@beds_bp.route("/investigation-search")
@module_required(MODULE)
def investigation_search():
    """The catalogue, for the order box on the stay.

    Its own address rather than the visit screen's, for the reason the drug
    search and the patient search here have theirs: that one sits behind the
    visits module, and a ward whose order box goes quiet because an unrelated
    module was switched off is a bug waiting to happen.
    """
    from flask import jsonify

    kind = (request.args.get("kind") or "").strip() or None
    lang = getattr(g, "lang", "ar")
    return jsonify([{"id": x.id, "name": x.display_name(lang), "kind": x.kind,
                     "in_house": x.in_house is not False,
                     "sample": x.sample_type or "", "unit": x.unit or ""}
                    for x in stay_orders.search(request.args.get("q"), kind)])


@beds_bp.route("/admission/<int:admission_id>/test", methods=["POST"])
@module_required(MODULE)
@capability_required("medication_order")
def order_test(admission_id):
    """Order a test or a scan for a child in a bed — from the stay itself.

    Behind ``medication_order``, the stay's one «doctor's orders» right: the
    person who may decide what a child is given is the person who may decide
    what they are tested for, and a hospital that has already said who that
    is has nothing new to set up.
    """
    from app.models import Investigation

    row = Admission.query.get_or_404(admission_id)
    picked = db.session.get(Investigation,
                            request.form.get("investigation_id", type=int) or 0)
    asked = request.form.get("done_outside")
    try:
        stay_orders.order(
            row, current_user, investigation=picked,
            name=request.form.get("name"), kind=request.form.get("kind"),
            notes=request.form.get("notes"),
            laterality=request.form.get("laterality"),
            outside=(asked == "1") if asked is not None else None,
            outside_place=request.form.get("outside_place"),
            urgent=request.form.get("urgent") == "1")
        if picked is not None and row.visit is not None:
            from app.utils import doctor_patterns
            doctor_patterns.note_taken(row.visit, current_user, request.form, "test", picked.id)
    except stay_orders.StayClosed:
        db.session.rollback()
        flash(t("stay_tests.closed"), "error")
        return redirect(url_for("beds.admission", admission_id=row.id))
    except ValueError:
        db.session.rollback()
        flash(t("stay_tests.need_name"), "error")
        return redirect(url_for("beds.admission", admission_id=row.id)
                        + "#tests")
    db.session.commit()
    flash(t("stay_tests.ordered"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id) + "#tests")


def _ward_items():
    """What the store holds that a ward order could be written against.

    Drugs first and everything else after: an order is written for a drug,
    and a list that opens on gauze is a list somebody scrolls past. Inactive
    items stay out — an order cannot be written against something the clinic
    has stopped stocking.
    """
    from app.models import StoreItem

    return (StoreItem.query
            .filter(StoreItem.is_active.is_(True))
            .order_by((StoreItem.item_type != "drug"), StoreItem.name).all())


@beds_bp.route("/medication/<int:order_id>/skin-test", methods=["POST"])
@module_required(MODULE)
def skin_test_result(order_id):
    """The skin test read before the first dose of an injected antibiotic —
    the nurse's act, like giving (د-٢). A positive one goes on the child's
    allergies."""
    from app.models import ActivityLog
    from app.utils import skin_test

    row = MedicationOrder.query.get_or_404(order_id)
    result = request.form.get("result")
    try:
        skin_test.record(row, result, current_user)
    except skin_test.SkinTestError as why:
        db.session.rollback()
        flash(t("skin_test.err_" + str(why)), "error")
        return _back_from_dose(row)
    ActivityLog.record("ward.skin_test", user_id=current_user.id,
                       entity="medication_order", entity_id=row.id,
                       detail=f"{row.drug_name}:{result}")
    db.session.commit()
    flash(t("skin_test.saved_" + result), "danger" if result == "positive" else "success")
    return _back_from_dose(row)


def _setting(key):
    from app.models import Setting

    return Setting.get(key)


def _photo():
    from app.utils import phototherapy

    return phototherapy


@beds_bp.route("/stay/<int:admission_id>/photo", methods=["POST"])
@module_required(MODULE)
def photo(admission_id):
    """The light on, or off (ح-٣)."""
    row = Admission.query.get_or_404(admission_id)
    try:
        if request.form.get("action") == "stop":
            _photo().stop(row, user=current_user, at=_happened_at())
            said = "photo.stopped"
        else:
            _photo().start(row, kind=request.form.get("kind"), user=current_user,
                           at=_happened_at(), note=request.form.get("note"))
            said = "photo.started"
    except _photo().PhotoError as why:
        db.session.rollback()
        flash(t("photo.err_" + str(why)), "error")
    else:
        db.session.commit()
        flash(t(said), "success")
    return redirect(url_for("beds.admission", admission_id=row.id) + "#care")


def _kmc():
    from app.utils import kangaroo

    return kangaroo


def _local_field(name):
    """A ``datetime-local`` field as naive UTC, or ``None`` when blank or
    unreadable (``_happened_at`` falls back to now; a finished session must
    not)."""
    raw = (request.form.get(name) or "").strip()
    for shape in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            return to_utc(datetime.strptime(raw, shape))
        except ValueError:
            continue
    return None


@beds_bp.route("/stay/<int:admission_id>/kangaroo", methods=["POST"])
@module_required(MODULE)
def kangaroo(admission_id):
    """Kangaroo care: started, ended, or a finished session written after."""
    row = Admission.query.get_or_404(admission_id)
    action = request.form.get("action")
    try:
        if action == "stop":
            _kmc().stop(row, user=current_user, at=_happened_at())
            said = "kmc.stopped"
        elif action == "record":
            _kmc().record(row, _local_field("from"), _local_field("to"),
                          carer=request.form.get("carer"), user=current_user,
                          note=request.form.get("note"))
            said = "kmc.recorded"
        else:
            _kmc().start(row, carer=request.form.get("carer"), user=current_user,
                         at=_happened_at(), note=request.form.get("note"))
            said = "kmc.started"
    except _kmc().KangarooError as why:
        db.session.rollback()
        flash(t("kmc.err_" + str(why)), "error")
    else:
        db.session.commit()
        flash(t(said), "success")
    return redirect(url_for("beds.admission", admission_id=row.id) + "#kmc")


def _tpn():
    from app.utils import tpn

    return tpn


def _tpn_context(row):
    """What the TPN card on the stay needs (TPN_PLAN.md ت-١)."""
    from app.utils.dosing import latest_weight

    now = _tpn().current(row)
    calc = None
    if now is not None:
        try:
            calc = _tpn().work(now)
        except _tpn().TpnError:
            calc = None
    return {"tpn_now": now, "tpn_calc": calc, "tpn_rows": _tpn().history(row),
            "tpn_weight": latest_weight(row.patient),
            "may_hang": current_user.can("patient_medical"),
            "tpn_stages": ("written", "verified", "prepared", "hung")}


def _tpn_log(action, entity=None, entity_id=None, detail=None):
    from app.models import ActivityLog

    ActivityLog.record(action, user_id=getattr(current_user, "id", None),
                       entity=entity, entity_id=entity_id, detail=detail)


def _tpn_back(row):
    return redirect(url_for("beds.admission", admission_id=row.id) + "#tpn")


@beds_bp.route("/stay/<int:admission_id>/tpn", methods=["POST"])
@module_required(MODULE)
@capability_required("medication_order")
def tpn_write(admission_id):
    """The doctor writes the day's parenteral nutrition — a new order; the
    open one, if any, is stopped as replaced."""
    row = Admission.query.get_or_404(admission_id)
    try:
        order = _tpn().write(row, request.form, user=current_user)
    except _tpn().TpnError as why:
        db.session.rollback()
        flash(t("tpn.err_" + str(why)), "error")
        return _tpn_back(row)
    _tpn_log("tpn_written", entity="tpn_order", entity_id=order.id,
                 detail=f"admission {row.id}")
    db.session.commit()
    flash(t("tpn.written"), "success")
    return _tpn_back(row)


@beds_bp.route("/tpn/<int:order_id>/stop", methods=["POST"])
@module_required(MODULE)
@capability_required("medication_order")
def tpn_stop(order_id):
    from app.models import TpnOrder

    order = db.get_or_404(TpnOrder, order_id)
    try:
        _tpn().stop(order, user=current_user, reason=request.form.get("reason"))
    except _tpn().TpnError as why:
        db.session.rollback()
        flash(t("tpn.err_" + str(why)), "error")
    else:
        _tpn_log("tpn_stopped", entity="tpn_order", entity_id=order.id,
                     detail=order.stop_reason)
        db.session.commit()
        flash(t("tpn.stopped"), "success")
    return _tpn_back(order.admission)


@beds_bp.route("/tpn/<int:order_id>/hang", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def tpn_hang(order_id):
    """The nurse hangs the bag — refused until the pharmacy has prepared it."""
    from app.models import TpnOrder

    order = db.get_or_404(TpnOrder, order_id)
    try:
        _tpn().hang(order, user=current_user)
    except _tpn().TpnError as why:
        db.session.rollback()
        flash(t("tpn.err_" + str(why)), "error")
    else:
        _tpn_log("tpn_hung", entity="tpn_order", entity_id=order.id,
                     detail=order.batch or "")
        db.session.commit()
        flash(t("tpn.hung"), "success")
    return _tpn_back(order.admission)


def _abd():
    from app.utils import neonatal_events

    return neonatal_events


@beds_bp.route("/stay/<int:admission_id>/abd", methods=["POST"])
@module_required(MODULE)
def record_abd(admission_id):
    """One apnoea / bradycardia / desaturation episode (ح-٢) — the nurse's."""
    row = Admission.query.get_or_404(admission_id)
    try:
        _abd().record(row, request.form, user=current_user, at=_happened_at())
    except _abd().EventError as why:
        db.session.rollback()
        flash(t("abd.err_" + str(why)), "error")
    else:
        db.session.commit()
        flash(t("abd.saved"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id) + "#care")


def _vent():
    from app.utils import ventilation

    return ventilation


@beds_bp.route("/stay/<int:admission_id>/vent", methods=["POST"])
@module_required(MODULE)
def record_vent(admission_id):
    """A change of the breathing machine's settings (ع-٢) — the doctor's."""
    row = Admission.query.get_or_404(admission_id)
    try:
        _vent().record(row, request.form, user=current_user, at=_happened_at())
    except _vent().VentError as why:
        db.session.rollback()
        flash(t("vent.err_" + str(why)), "error")
    else:
        db.session.commit()
        flash(t("vent.saved"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id) + "#overview")


def _fluid():
    from app.utils import fluid_balance

    return fluid_balance


def _local_now_input():
    from app.utils.clock import local_now

    return local_now().strftime("%Y-%m-%dT%H:%M")


@beds_bp.route("/stay/<int:admission_id>/fluid", methods=["POST"])
@module_required(MODULE)
def record_fluid(admission_id):
    """One amount in or out, in millilitres (د-٥) — the nurse's chart."""
    row = Admission.query.get_or_404(admission_id)
    try:
        _fluid().record(row, (request.form.get("kind") or "").strip(),
                        request.form.get("ml"), user=current_user, at=_happened_at(),
                        note=request.form.get("note"))
    except _fluid().FluidError as why:
        db.session.rollback()
        flash(t("fluid.err_" + str(why)), "error")
        return redirect(url_for("beds.admission", admission_id=row.id) + "#care")
    db.session.commit()
    flash(t("fluid.saved"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id) + "#care")


@beds_bp.route("/fluid/<int:entry_id>/strike", methods=["POST"])
@module_required(MODULE)
def strike_fluid(entry_id):
    """A wrong amount struck through — kept on the chart, out of the totals."""
    from app.models import ActivityLog, FluidEntry

    entry = db.get_or_404(FluidEntry, entry_id)
    _fluid().strike(entry, current_user)
    ActivityLog.record("ward.fluid_struck", user_id=current_user.id, entity="fluid_entry",
                       entity_id=entry.id, detail=f"{entry.kind}:{entry.ml}")
    db.session.commit()
    flash(t("fluid.struck"), "success")
    return redirect(url_for("beds.admission", admission_id=entry.admission_id) + "#care")


@beds_bp.route("/scan")
@module_required(MODULE)
def scan_band():
    """A wristband scanned (د-٨): opens the child — the stay on its treatment,
    the emergency attendance, or the file."""
    from app.utils import band_scan

    child = band_scan.find(request.args.get("code"))
    if child is None:
        flash(t("band.not_found", code=(request.args.get("code") or "").strip()[:40]), "error")
        here = request.referrer or ""
        return redirect(here if here.startswith(request.host_url) else url_for("beds.drugs"))
    return redirect(band_scan.destination(child))


def _module_on(key):
    from app.utils.facility import module_enabled

    return module_enabled(key)


def _er_triage():
    from app.utils import er_triage

    return er_triage


@beds_bp.route("/admission/<int:admission_id>/vitals", methods=["POST"])
@module_required(MODULE)
def record_vitals(admission_id):
    """A set of readings from the stay the doctor has open (د-٤) — the same
    record the ward board and the observations chart keep."""
    row = Admission.query.get_or_404(admission_id)
    obs, flags = _er_triage().door_vitals(row, request.form, current_user)
    if obs is None:
        db.session.rollback()
        flash(t("observations.nothing_measured"), "error")
    else:
        db.session.commit()
        if flags:
            flash(t("er_vitals.out_of_band", readings="، ".join(
                f"{t('er_triage.k_' + k)} {v}" for k, v in flags)), "warning")
        else:
            flash(t("observations.saved"), "success")
    return redirect(url_for("beds.admission", admission_id=row.id) + "#overview")


def _weighed(patient):
    from app.utils.dosing import latest_weight_record

    return latest_weight_record(patient)


def _skin_helpers():
    from app.utils import skin_test

    return {"skin_needed": skin_test.needed, "skin_blocks": skin_test.blocks}


def _back_from_dose(order_row):
    """Back to the drug board when that is where the nurse was, otherwise to
    the stay. Matched against our own addresses rather than followed, like
    every other referrer in this file."""
    here = request.referrer or ""
    board = url_for("beds.drugs")
    if board in here:
        return redirect(here if here.startswith(request.host_url) else board)
    return redirect(url_for("beds.admission",
                            admission_id=order_row.admission_id))


# ------------------------------------------ المسؤولية `ACT.07` ----------
def _handover_waiting():
    from app.utils import handover

    return handover.waiting(limit=20)


def _doctors():
    """مين ينفع يبقى مسؤول.

    من اللي العيادة مشغّلاهم فعلاً، مش خانة نص: `ACT.07` بيطلب إن السجل
    **يحدّد** الطبيب، واسم مكتوب بإيد مش تحديد — ولا ينفع تسأله بعدين
    عن الخطوات المعلّقة.
    """
    from app.models import User

    return (User.query
            .filter(User.is_active.is_(True),
                    db.or_(User.role == "doctor", User.is_practitioner.is_(True)))
            .order_by(User.full_name).all())


@beds_bp.route("/stay/<int:admission_id>/responsible", methods=["POST"])
@module_required(MODULE)
def assign_responsible(admission_id):
    """دليل ٣ — إقامة محدّش مسؤول عنها بتلاقي مسؤول.

    **واللي بيقرا الفراغ هو اللي بيقفله**: الفورم دي جوّه نفس الصف اللي
    بيقول «مفيش مسؤول»، مش بادچ بيقول روح شوف.
    """
    from app.models import User
    from app.utils import responsibility as who

    stay = db.get_or_404(Admission, admission_id)
    doctor = db.session.get(User, request.form.get("doctor_id", type=int))
    try:
        who.assign(stay, doctor, user=current_user)
    except ValueError:
        flash(t("mrp.not_assigned"), "error")
        return redirect(request.referrer or url_for("beds.admission",
                                                    admission_id=stay.id))
    db.session.commit()
    flash(t("mrp.assigned"), "success")
    return redirect(request.referrer or url_for("beds.admission",
                                                admission_id=stay.id))


@beds_bp.route("/stay/<int:admission_id>/handover", methods=["POST"])
@module_required(MODULE)
def hand_over_responsible(admission_id):
    """(ج) التسليم — **والخطوات المعلّقة معاه**."""
    from app.models import User
    from app.utils import responsibility as who

    stay = db.get_or_404(Admission, admission_id)
    doctor = db.session.get(User, request.form.get("doctor_id", type=int))
    try:
        who.hand_over(stay, doctor, pending=request.form.get("pending"),
                      user=current_user)
    except ValueError:
        flash(t("mrp.not_handed"), "error")
        return redirect(request.referrer or url_for("beds.admission",
                                                    admission_id=stay.id))
    db.session.commit()
    flash(t("mrp.handed"), "warning")
    return redirect(request.referrer or url_for("beds.admission",
                                                admission_id=stay.id))


@beds_bp.route("/stay/<int:admission_id>/accept", methods=["POST"])
@module_required(MODULE)
def accept_responsible(admission_id):
    """(د) الطرف التاني بيستلم — **واللي سلّم ما يقدرش يوقّع لنفسه**."""
    from app.models import User
    from app.utils import responsibility as who

    stay = db.get_or_404(Admission, admission_id)
    doctor = (db.session.get(User, request.form.get("doctor_id", type=int))
              or current_user)
    try:
        who.accept(stay, doctor, user=current_user)
    except ValueError:
        flash(t("mrp.not_accepted"), "error")
        return redirect(request.referrer or url_for("beds.admission",
                                                    admission_id=stay.id))
    db.session.commit()
    flash(t("mrp.accepted"), "success")
    return redirect(request.referrer or url_for("beds.admission",
                                                admission_id=stay.id))


# ------------------------------------------------- الألم `ICD.09` -------
@beds_bp.route("/stay/<int:admission_id>/pain-screen", methods=["POST"])
@module_required(MODULE)
def pain_screen(admission_id):
    """دليل ٣ — الفرز. **والإجابة بتتكتب صراحةً، مش بتتستنتج من الرقم.**"""
    from app.utils import pain

    stay = db.get_or_404(Admission, admission_id)
    answer = (request.form.get("has_pain") or "").strip()
    try:
        pain.screen(stay.patient, answer == "yes",
                    tool_key=request.form.get("tool_key"),
                    score=request.form.get("score", type=int),
                    user=current_user, admission=stay)
    except ValueError:
        flash(t("pain.not_screened"), "error")
        return redirect(request.referrer or url_for("beds.admission",
                                                    admission_id=stay.id))
    db.session.commit()
    flash(t("pain.screened"), "success")
    return redirect(request.referrer or url_for("beds.admission",
                                                admission_id=stay.id))


@beds_bp.route("/pain/<int:screen_id>/assess", methods=["POST"])
@module_required(MODULE)
def pain_assess(screen_id):
    """(ب) و(د) — التقييم الكامل والخطة، من نفس الصف اللي بيقول ناقص."""
    from app.models import PainScreen
    from app.utils import pain

    row = db.get_or_404(PainScreen, screen_id)
    try:
        pain.assess(row, user=current_user,
                    intensity=request.form.get("intensity"),
                    character=request.form.get("character"),
                    location=request.form.get("location"),
                    frequency=request.form.get("frequency"),
                    duration=request.form.get("duration"),
                    plan=request.form.get("plan"))
    except ValueError:
        flash(t("pain.not_assessed"), "error")
        return redirect(request.referrer or url_for("beds.admission",
                                                    admission_id=row.admission_id))
    db.session.commit()
    flash(t("pain.assessed"), "success")
    return redirect(request.referrer or url_for("beds.admission",
                                                admission_id=row.admission_id))


@beds_bp.route("/pain-assessment/<int:assessment_id>", methods=["POST"])
@module_required(MODULE)
def pain_describe(assessment_id):
    """البنود اللي فضلت من الخمسة، والخطة."""
    from app.models import PainAssessment
    from app.utils import pain

    row = db.get_or_404(PainAssessment, assessment_id)
    pain.describe(row,
                  intensity=request.form.get("intensity"),
                  character=request.form.get("character"),
                  location=request.form.get("location"),
                  frequency=request.form.get("frequency"),
                  duration=request.form.get("duration"),
                  plan=request.form.get("plan"))
    db.session.commit()
    flash(t("common.saved"), "success")
    return redirect(request.referrer or url_for("beds.watch"))


# --------------------------------------- تقييم التمريض `ICD.07` ---------
@beds_bp.route("/stay/<int:admission_id>/nursing", methods=["POST"])
@module_required(MODULE)
def nursing_record(admission_id):
    """دليل ٣ و٤ — التقييم الأول أو إعادته."""
    from app.utils import nursing

    stay = db.get_or_404(Admission, admission_id)
    fields = {name: request.form.get(name)
              for name in ("airway", "breathing", "circulation", "disability",
                           "skin", "hydration", "outputs", "focus")}
    try:
        nursing.record(stay, kind=(request.form.get("kind") or "initial"),
                       user=current_user, **fields)
    except ValueError:
        flash(t("nursing.not_saved"), "error")
        return redirect(request.referrer or url_for("beds.admission",
                                                    admission_id=stay.id))
    db.session.commit()
    flash(t("nursing.saved"), "success")
    return redirect(request.referrer or url_for("beds.admission",
                                                admission_id=stay.id))


@beds_bp.route("/nursing/<int:assessment_id>", methods=["POST"])
@module_required(MODULE)
def nursing_describe(assessment_id):
    """البنود اللي فضلت — من نفس الصف اللي بيقول ناقص."""
    from app.models import NursingAssessment
    from app.utils import nursing

    row = db.get_or_404(NursingAssessment, assessment_id)
    nursing.describe(row, **{
        name: request.form.get(name)
        for name in ("airway", "breathing", "circulation", "disability",
                     "skin", "hydration", "outputs", "focus")})
    db.session.commit()
    flash(t("common.saved"), "success")
    return redirect(request.referrer or url_for("beds.admission",
                                                admission_id=row.admission_id))


# ------------------------------------ بناء الأقسام بضغطة -----------------
def _ward_names():
    """أسامي الأقسام والحيّزات والأسرّة بلغة العيادة.

    **البرنامج ما بيخترعش أسامي عربية في الكود** — كلها مفاتيح ترجمة،
    زي أي كلمة تانية على الشاشة.
    """
    from app.utils.ward_plan import named

    # Arabic in `name` and English in `name_en`, whichever language the
    # person running the wizard happened to have on — «ليه العربي فى الشاشة
    # الانجليزي»: a name written once in one language showed in both.
    def name(key, number=None):
        return named(key, number, "ar")
    return name


def _ward_names_en():
    from app.utils.ward_plan import named

    def name(key, number=None):
        return named(key, number, "en")
    return name


@beds_bp.route("/setup/build", methods=["POST"])
@module_required(MODULE)
def build_ward():
    """الأسئلة اللي المنشأة اتسألتها، بتتحوّل لصفوف."""
    from app.utils import facility
    from app.utils import ward_plan

    _admin_only()
    answers = {key: request.form.get(key) for key in request.form}
    caps = facility.capabilities()
    made = ward_plan.build(caps, answers, _ward_names(), _ward_names_en())
    if not any(made.values()):
        flash(t("ward_wizard.nothing_to_build"), "warning")
        return redirect(url_for("beds.setup"))
    db.session.commit()
    flash(t("ward_wizard.built") % made, "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/unit/<int:unit_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_unit(unit_id):
    from app.utils import ward_plan

    _admin_only()
    unit = Unit.query.get_or_404(unit_id)
    try:
        ward_plan.delete_unit(unit)
    except ward_plan.InUse as why:
        db.session.rollback()
        flash(t(f"ward_wizard.refused_{why}"), "error")
        return redirect(url_for("beds.setup"))
    db.session.commit()
    flash(t("ward_wizard.deleted"), "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/space/<int:space_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_space(space_id):
    from app.utils import ward_plan

    _admin_only()
    space = Space.query.get_or_404(space_id)
    try:
        ward_plan.delete_space(space)
    except ward_plan.InUse as why:
        db.session.rollback()
        flash(t(f"ward_wizard.refused_{why}"), "error")
        return redirect(url_for("beds.setup"))
    db.session.commit()
    flash(t("ward_wizard.deleted"), "success")
    return redirect(url_for("beds.setup"))


@beds_bp.route("/bed/<int:bed_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_bed(bed_id):
    from app.utils import ward_plan

    _admin_only()
    bed = Bed.query.get_or_404(bed_id)
    try:
        ward_plan.delete_bed(bed)
    except ward_plan.InUse as why:
        db.session.rollback()
        # **والرفض بيقول السبب**: «نام فيه طفل قبل كده» بتودّي اللي
        # قدام الشاشة لـ«أخرجه من الخدمة»؛ «مش ينفع» بتوديه لحد يسأله.
        flash(t(f"ward_wizard.refused_{why}"), "error")
        return redirect(url_for("beds.setup"))
    db.session.commit()
    flash(t("ward_wizard.deleted"), "success")
    return redirect(url_for("beds.setup"))
