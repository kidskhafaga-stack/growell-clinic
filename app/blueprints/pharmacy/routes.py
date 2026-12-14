"""The pharmacy counter.

Two screens and no more: the queue of prescriptions with something still to
hand over, and one prescription — the check the doctor was shown, the boxes,
and the act of handing them across.

**Everything clinical here already existed.** The paediatric dose, the
allergy, the interactions: ``rx_safety``, unchanged and uncopied. What did not
exist is the counter itself — a prescription was written, printed, and that
was the end of it as far as this program was concerned, while the box left the
shelf and nothing was charged.

**The pharmacist asks, never refuses.** A query on a line is recorded and the
line stays dispensable: the doctor may well have meant it, the family is
standing there, and a pharmacy that can veto a prescription is one that
prescriptions get written around.
"""
from flask import (abort, flash, g, redirect, render_template, request,
                   url_for)
from flask_login import current_user

from app.blueprints.pharmacy import pharmacy_bp
from app.extensions import db
from app.i18n import t
from app.models import MedicationOrder, Prescription, PrescriptionItem
from app.models.admission import Admission
from app.utils import pharmacy as counter
from app.utils.decorators import module_required

MODULE = "pharmacy"


@pharmacy_bp.route("/")
@module_required(MODULE)
def index():
    """The queue: who is waiting, and what for."""
    days = min(30, max(1, request.args.get("days", type=int) or 3))
    return render_template("pharmacy/index.html",
                           rows=counter.queue(days=days), days=days,
                           counter=counter,
                           queries=counter.open_queries())


@pharmacy_bp.route("/rx/<int:rx_id>")
@module_required(MODULE)
def prescription(rx_id):
    """One prescription: the check, the shelf, and the handover."""
    row = db.get_or_404(Prescription, rx_id)
    return render_template(
        "pharmacy/rx.html", rx=row, counter=counter,
        safety=counter.review(row, lang=getattr(g, "lang", "ar")),
        items=_shelf(), lots_of=_good_lots)


def _good_lots(item):
    """GAHAR MMS.04 — the lots on the shelf that may be handed over."""
    from app.utils import med_storage

    return [row for row in med_storage.lots(item)
            if row["state"] != "expired" and not row["recalled"]]


@pharmacy_bp.route("/line/<int:line_id>/shelf", methods=["POST"])
@module_required(MODULE)
def shelf(line_id):
    """Say which box on the shelf this written line means.

    Left to the pharmacy on purpose. The doctor writes a drug; which of three
    strengths of it the clinic actually stocks is the counter's knowledge, and
    asking the doctor to pick a store item mid-consultation is asking them to
    do somebody else's job with worse information.
    """
    from app.models import StoreItem
    from app.utils import med_storage

    line = db.get_or_404(PrescriptionItem, line_id)
    chosen = request.form.get("store_item_id", type=int)
    if chosen != line.store_item_id:
        line.lot_number = None          # a lot of the box that was there before
    line.store_item_id = chosen
    quantity = request.form.get("quantity", type=int)
    line.quantity = max(1, quantity) if quantity else line.quantity
    item = db.session.get(StoreItem, chosen) if chosen else None
    if item is not None and "lot_number" in request.form:
        try:
            line.lot_number = med_storage.check_pick(item, request.form.get("lot_number"))
        except med_storage.StorageError as err:
            db.session.rollback()
            flash(t(f"med_store.err_{err}"), "error")
            return redirect(url_for("pharmacy.prescription",
                                    rx_id=line.prescription_id))
    db.session.commit()
    return redirect(url_for("pharmacy.prescription",
                            rx_id=line.prescription_id))


@pharmacy_bp.route("/line/<int:line_id>/dispense", methods=["POST"])
@module_required(MODULE)
def dispense(line_id):
    """Hand it over."""
    line = db.get_or_404(PrescriptionItem, line_id)
    try:
        counter.dispense(line, user=current_user,
                         quantity=request.form.get("quantity", type=int))
    except ValueError as why:
        db.session.rollback()
        flash(t("pharm.already_dispensed" if str(why) == "already dispensed"
                else "pharm.nothing_to_dispense"), "error")
        return redirect(url_for("pharmacy.prescription",
                                rx_id=line.prescription_id))
    db.session.commit()
    flash(t("pharm.dispensed"), "success")
    return redirect(url_for("pharmacy.prescription",
                            rx_id=line.prescription_id))


@pharmacy_bp.route("/line/<int:line_id>/query", methods=["POST"])
@module_required(MODULE)
def query(line_id):
    """Ask the doctor about this line — recorded, and never a block."""
    line = db.get_or_404(PrescriptionItem, line_id)
    try:
        counter.query(line, note=request.form.get("note"), user=current_user)
    except ValueError:
        db.session.rollback()
        # A blank question would clear the flag and say nothing, which reads
        # on the doctor's screen as "the pharmacy looked and was happy".
        flash(t("pharm.need_note"), "error")
        return redirect(url_for("pharmacy.prescription",
                                rx_id=line.prescription_id))
    db.session.commit()
    flash(t("pharm.queried"), "info")
    return redirect(url_for("pharmacy.prescription",
                            rx_id=line.prescription_id))


def _shelf():
    """What the pharmacy stocks, for the picker.

    Medicines only: a prescription line is never a box of gloves, and a picker
    holding the whole store is a picker nobody uses.
    """
    from app.models import StoreItem

    return (StoreItem.query
            .filter(StoreItem.is_active.is_(True),
                    StoreItem.item_type == "drug")
            .order_by(StoreItem.name).all())


# --------------------------------------------------- the ward pharmacist ---
def _ward_or_404():
    """The ward screens exist only where there are beds.

    A module off is a module absent, and a clinic with no inpatients has no
    drug charts to review — an empty board would read as something broken
    rather than as something they do not have.
    """
    from flask import abort

    from app.utils.facility import module_enabled

    if not module_enabled("beds"):
        abort(404)


@pharmacy_bp.route("/ward")
@module_required(MODULE)
def ward():
    """Whose chart has nobody been through today.

    The clinical half of the profession, and the half a hospital buys: not a
    queue of people holding paper, but every child in a bed and whether a
    second pair of eyes has read what they are on.
    """
    _ward_or_404()
    from app.utils import clinical_pharmacy

    kind = (request.args.get("kind") or "").strip() or None
    rows = clinical_pharmacy.board(kind=kind)
    return render_template("pharmacy/ward.html", rows=rows, kind=kind,
                           counts=clinical_pharmacy.counts(rows))


@pharmacy_bp.route("/ward/<int:admission_id>")
@module_required(MODULE)
def chart(admission_id):
    """One child's chart, with the clinic's own safety check over it."""
    _ward_or_404()
    from app.utils import clinical_pharmacy

    row = db.get_or_404(Admission, admission_id)
    return render_template(
        "pharmacy/chart.html", admission=row,
        reviews=sorted(row.chart_reviews, key=lambda r: r.at, reverse=True),
        **_intervention_form(row),
        **clinical_pharmacy.chart(row, lang=getattr(g, "lang", "ar")))


# ------------------------------------- the intervention form (ص-١) -------
def _intervention_form(admission):
    """What the form on the chart offers: this stay's orders, the doses
    recorded as not given, and the interventions already written."""
    from datetime import datetime, timedelta

    from app.models import PharmacyIntervention
    from app.models.medication import GIVEN, MedicationDose, MedicationOrder
    from app.models.pharmacy_intervention import (OUTCOMES, PROBLEMS,
                                                  SEVERITIES)

    since = datetime.utcnow() - timedelta(days=7)
    missed = (MedicationDose.query.join(MedicationOrder)
              .filter(MedicationOrder.admission_id == admission.id,
                      MedicationDose.outcome != GIVEN,
                      MedicationDose.at >= since)
              .order_by(MedicationDose.at.desc()).limit(30).all())
    return {
        "cpi_problems": PROBLEMS, "cpi_severities": SEVERITIES,
        "cpi_outcomes": OUTCOMES,
        "cpi_orders": sorted(admission.medication_orders,
                             key=lambda o: (not o.is_running, o.id)),
        "cpi_missed": missed,
        "cpi_rows": (PharmacyIntervention.query
                     .filter_by(admission_id=admission.id)
                     .order_by(PharmacyIntervention.created_at.desc()).all()),
    }


@pharmacy_bp.route("/ward/<int:admission_id>/intervention", methods=["POST"])
@module_required(MODULE)
def intervention_add(admission_id):
    """The pharmacist fills the intervention form for one child in a bed."""
    _ward_or_404()
    from app.models import ActivityLog
    from app.utils import pharmacy_interventions as cpi

    row = db.get_or_404(Admission, admission_id)
    try:
        made = cpi.record(row, request.form, user=current_user)
    except cpi.InterventionError as err:
        db.session.rollback()
        flash(t(str(err)), "error")
        return redirect(url_for("pharmacy.chart", admission_id=row.id)
                        + "#intervention")
    ActivityLog.record("pharmacy.intervention", user_id=current_user.id,
                       entity="admission", entity_id=row.id,
                       detail=f"{made.number} {made.problem} {made.severity}")
    db.session.commit()
    flash(t("cpi.saved", number=made.number), "success")
    return redirect(url_for("pharmacy.chart", admission_id=row.id)
                    + "#intervention")


@pharmacy_bp.route("/interventions")
@module_required(MODULE)
def interventions():
    """The month's interventions in numbers — by problem, urgency, expected
    outcome and department, and how many the doctors accepted."""
    _ward_or_404()
    from datetime import timedelta

    from app.utils import pharmacy_interventions as cpi
    from app.utils.clock import local_today

    today = local_today()
    start = _date_arg("from") or today.replace(day=1)
    end = _date_arg("to") or today
    if end < start:
        start, end = end, start
    kind = (request.args.get("kind") or "").strip() or None
    return render_template(
        "pharmacy/interventions.html", start=start, end=end, kind=kind,
        prev_start=(start.replace(day=1) - timedelta(days=1)).replace(day=1),
        **cpi.summary(start, end, kind=kind))


def _date_arg(name):
    from datetime import datetime

    raw = (request.args.get(name) or "").strip()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date() if raw else None
    except ValueError:
        return None


@pharmacy_bp.route("/interventions/<int:row_id>/print")
@module_required(MODULE)
def intervention_print(row_id):
    """The form on paper, ticked: the clinic's header and the child's label,
    the boxes as the pharmacist chose them, the doctor's answer, and the two
    names and dates the paper has."""
    _ward_or_404()
    from app.models import PharmacyIntervention
    from app.models.pharmacy_intervention import (OUTCOMES, PROBLEMS,
                                                  RESPONSES, SEVERITIES)
    from app.utils import pharmacy_interventions as cpi

    row = db.get_or_404(PharmacyIntervention, row_id)
    return render_template(
        "pharmacy/intervention_print.html", row=row,
        unit=cpi.unit_of(row.admission)[1], problems=PROBLEMS,
        severities=SEVERITIES, outcomes=OUTCOMES,
        responses=[r for r in RESPONSES if r != "pending"])


@pharmacy_bp.route("/ward/<int:admission_id>/reviewed", methods=["POST"])
@module_required(MODULE)
def reviewed(admission_id):
    """Record that somebody went through it."""
    _ward_or_404()
    from app.utils import clinical_pharmacy

    row = db.get_or_404(Admission, admission_id)
    clinical_pharmacy.review(row, user=current_user,
                             note=request.form.get("note"))
    db.session.commit()
    flash(t("cpharm.reviewed"), "success")
    return redirect(url_for("pharmacy.chart", admission_id=row.id))


@pharmacy_bp.route("/order/<int:order_id>/ask", methods=["POST"])
@module_required(MODULE)
def ask(order_id):
    """Ask the doctor about one ward order — and never stop it."""
    _ward_or_404()
    from app.utils import clinical_pharmacy

    row = db.get_or_404(MedicationOrder, order_id)
    try:
        clinical_pharmacy.ask(row, note=request.form.get("note"),
                              user=current_user)
    except ValueError:
        db.session.rollback()
        flash(t("pharm.need_note"), "error")
        return redirect(url_for("pharmacy.chart",
                                admission_id=row.admission_id))
    db.session.commit()
    flash(t("cpharm.asked"), "info")
    return redirect(url_for("pharmacy.chart", admission_id=row.admission_id))


@pharmacy_bp.route("/supply")
@module_required(MODULE)
def supply():
    """What has to be made up for the wards today.

    The bench half of the job, and the larger half in most hospitals: before
    the eight o'clock round somebody makes up each child's doses for the day,
    labelled per patient. The program had nothing for it — a dose existed only
    at the moment a nurse recorded giving it, so "is this child's amoxicillin
    ready?" had no answer anywhere.
    """
    _ward_or_404()
    from app.utils import clinical_pharmacy

    kind = (request.args.get("kind") or "").strip() or None
    rows = clinical_pharmacy.supply_list(kind=kind)
    # GAHAR MMS.13 — today's prepared doses, each with its label: a child whose
    # bag is finished leaves the list above, and the label must not leave
    # with them.
    from app.models import DosePrep
    from app.utils.clock import local_today

    made = (DosePrep.query.filter_by(for_date=local_today())
            .order_by(DosePrep.prepared_at.desc()).all())
    return render_template("pharmacy/supply.html", rows=rows, kind=kind,
                           counts=clinical_pharmacy.supply_counts(rows), made=made)


@pharmacy_bp.route("/order/<int:order_id>/prepare", methods=["POST"])
@module_required(MODULE)
def prepare(order_id):
    """Made up, and on its way to the ward."""
    _ward_or_404()
    from app.utils import clinical_pharmacy

    row = db.get_or_404(MedicationOrder, order_id)
    try:
        clinical_pharmacy.prepare(row, user=current_user,
                                  label=request.form.get("label"),
                                  diluent=request.form.get("diluent"),
                                  beyond_use=_local_when(request.form.get("beyond_use")),
                                  caution=request.form.get("caution"))
    except ValueError:
        db.session.rollback()
        # A stopped order is not supplied. Making up a drug nobody may give is
        # the one mistake this list can cause.
        flash(t("cpharm.not_running"), "error")
        return redirect(url_for("pharmacy.supply"))
    db.session.commit()
    flash(t("cpharm.prepared"), "success")
    return redirect(request.referrer or url_for("pharmacy.supply"))


# ------------------------------------------- the hospital's own list -------
@pharmacy_bp.route("/high-alert")
@module_required(MODULE)
def high_alert():
    """The medicines this hospital decided to be careful with.

    **Nothing is seeded, on purpose.** The medication-management standards are
    explicit that the list is the hospital's own, built from its own use and
    its own near misses — and a list of dangerous drugs bundled with the
    software would be somebody else's judgement about a ward it has never
    seen. A paediatric oncology unit and a village clinic do not fear the same
    molecules.
    """
    from app.models import GenericDrug, HighAlertDrug

    if not current_user.is_admin:
        abort(403, description=t("auth.no_permission"))
    return render_template(
        "pharmacy/high_alert.html",
        rows=(HighAlertDrug.query.order_by(HighAlertDrug.id.desc()).all()),
        generics=(GenericDrug.query.order_by(GenericDrug.name_en).limit(400)
                  .all()))


@pharmacy_bp.route("/high-alert/add", methods=["POST"])
@module_required(MODULE)
def add_high_alert():
    """Put one on the list. A reason is required."""
    from app.models import HighAlertDrug

    if not current_user.is_admin:
        abort(403, description=t("auth.no_permission"))
    generic_id = request.form.get("generic_id", type=int)
    reason = (request.form.get("reason") or "").strip()[:255]
    if not generic_id:
        # A row naming neither an ingredient nor a product matches nothing,
        # and a rule that matches nothing reads as cover.
        flash(t("halert.need_drug"), "error")
        return redirect(url_for("pharmacy.high_alert"))
    if not reason:
        # The reason is the point: "insulin" on a list with nothing beside it
        # tells a night nurse nothing.
        flash(t("halert.need_reason"), "error")
        return redirect(url_for("pharmacy.high_alert"))
    db.session.add(HighAlertDrug(
        generic_id=generic_id, reason=reason,
        precaution=(request.form.get("precaution") or "").strip()[:255] or None,
        added_by=current_user.id))
    db.session.commit()
    flash(t("halert.added"), "success")
    return redirect(url_for("pharmacy.high_alert"))


@pharmacy_bp.route("/high-alert/<int:row_id>/toggle", methods=["POST"])
@module_required(MODULE)
def toggle_high_alert(row_id):
    """Off the list without losing that it was once on it."""
    from app.models import HighAlertDrug

    if not current_user.is_admin:
        abort(403, description=t("auth.no_permission"))
    row = db.get_or_404(HighAlertDrug, row_id)
    row.is_active = not row.is_active
    db.session.commit()
    return redirect(url_for("pharmacy.high_alert"))


@pharmacy_bp.route("/order/<int:order_id>/verify", methods=["POST"])
@module_required(MODULE)
def verify(order_id):
    """A pharmacist checked this order before it was dispensed."""
    _ward_or_404()
    from app.utils import clinical_pharmacy

    row = db.get_or_404(MedicationOrder, order_id)
    try:
        clinical_pharmacy.verify(row, user=current_user)
    except ValueError:
        db.session.rollback()
        flash(t("cpharm.not_running"), "error")
        return redirect(url_for("pharmacy.ward"))
    db.session.commit()
    flash(t("cpharm.verified"), "success")
    return redirect(request.referrer
                    or url_for("pharmacy.chart", admission_id=row.admission_id))


# ------------------------------------------------ two names that confuse ----
@pharmacy_bp.route("/lasa", methods=["GET", "POST"])
@module_required(MODULE)
def lasa():
    """The pairs this hospital keeps confusing, and what it does about them.

    The hospital's own, like the high-alert list: which names get mixed up
    depends on what is on their shelves, what their handwriting looks like and
    what their staff speak.
    """
    from app.models import GenericDrug, LasaPair

    if not current_user.is_admin:
        abort(403, description=t("auth.no_permission"))
    if request.method == "POST":
        first = request.form.get("generic_a_id", type=int)
        second = request.form.get("generic_b_id", type=int)
        if not first or not second or first == second:
            # A drug confused with itself is not a pair, and half a pair
            # warns in no direction at all.
            flash(t("lasa.need_two"), "error")
            return redirect(url_for("pharmacy.lasa"))
        db.session.add(LasaPair(
            generic_a_id=min(first, second), generic_b_id=max(first, second),
            precaution=(request.form.get("precaution") or "").strip()[:255]
            or None, added_by=current_user.id))
        db.session.commit()
        flash(t("lasa.added"), "success")
        return redirect(url_for("pharmacy.lasa"))

    return render_template(
        "pharmacy/lasa.html",
        rows=LasaPair.query.order_by(LasaPair.id.desc()).all(),
        generics=(GenericDrug.query.order_by(GenericDrug.name_en).limit(400)
                  .all()))


@pharmacy_bp.route("/lasa/<int:row_id>/toggle", methods=["POST"])
@module_required(MODULE)
def toggle_lasa(row_id):
    from app.models import LasaPair

    if not current_user.is_admin:
        abort(403, description=t("auth.no_permission"))
    row = db.get_or_404(LasaPair, row_id)
    row.is_active = not row.is_active
    db.session.commit()
    return redirect(url_for("pharmacy.lasa"))


# ------------------------------------------------- what went wrong ----------
@pharmacy_bp.route("/errors", methods=["GET", "POST"])
@module_required(MODULE)
def errors():
    """What went wrong, or nearly did — and what it adds up to.

    **The loop the standards describe.** A hospital's high-alert list is meant
    to be built from its own near misses and errors; until something recorded
    them the list could only be written once from memory and never revised.

    Reporting is open to anybody who can reach the pharmacy module, because a
    reporting system only the pharmacist may write to collects the pharmacy's
    own mistakes and nobody else's.
    """
    from app.models import ERROR_OUTCOMES, ERROR_STAGES
    from app.utils import clinical_pharmacy

    if request.method == "POST":
        try:
            clinical_pharmacy.report_error(
                request.form.get("what_happened"),
                (request.form.get("stage") or "").strip(),
                (request.form.get("outcome") or "").strip(),
                user=current_user,
                drug_name=request.form.get("drug_name"),
                reached=request.form.get("reached") == "1",
                action=request.form.get("action_taken"))
        except ValueError:
            db.session.rollback()
            flash(t("mederr.need_account"), "error")
            return redirect(url_for("pharmacy.errors"))
        db.session.commit()
        flash(t("mederr.recorded"), "success")
        return redirect(url_for("pharmacy.errors"))

    days = min(365, max(7, request.args.get("days", type=int) or 90))
    return render_template("pharmacy/errors.html", days=days,
                           stages=ERROR_STAGES, outcomes=ERROR_OUTCOMES,
                           summary=clinical_pharmacy.error_summary(days))


@pharmacy_bp.route("/errors/<int:row_id>/informed", methods=["POST"])
@module_required(MODULE)
def error_informed(row_id):
    """GAHAR MMS.17 (a–e) — whom this error was reported to."""
    from app.models import MedicationError
    from app.utils import clinical_pharmacy

    row = db.get_or_404(MedicationError, row_id)
    try:
        clinical_pharmacy.mark_informed(row, request.form)
    except ValueError:
        db.session.rollback()
        flash(t("mederr.needs_ref"), "error")
        return redirect(url_for("pharmacy.errors"))
    db.session.commit()
    flash(t("mederr.informed_saved"), "success")
    return redirect(url_for("pharmacy.errors") + f"#err-{row.id}")


# ---------------------------------------- what they go home on --------------
@pharmacy_bp.route("/ward/<int:admission_id>/discharge")
@module_required(MODULE)
def discharge_meds(admission_id):
    """The three lists a discharge needs put beside each other."""
    _ward_or_404()
    from app.utils import clinical_pharmacy

    row = db.get_or_404(Admission, admission_id)
    from app.models.med_family import MedCounselling

    return render_template(
        "pharmacy/discharge.html", admission=row,
        counselled=(MedCounselling.query.filter_by(admission_id=row.id, kind="discharge")
                    .order_by(MedCounselling.at.desc()).all()),
        **clinical_pharmacy.discharge_reconciliation(
            row, lang=getattr(g, "lang", "ar")))


# ============================================ adverse drug reactions ===
# GAHAR MMS.16 ev. 3–5 (``utils/adverse_reaction``). Written at the bedside
# from the stay page; the pharmacy reads them here and files the national
# report.
def _adr_back(row, where):
    if where == "board" or not row.admission_id:
        return redirect(url_for("pharmacy.adr_board"))
    return redirect(url_for("beds.admission", admission_id=row.admission_id) + "#adr")


@pharmacy_bp.route("/adr")
@module_required(MODULE)
def adr_board():
    from app.utils import adverse_reaction as adr

    return render_template("pharmacy/adr.html", rows=adr.board())


@pharmacy_bp.route("/adr/<int:row_id>/told", methods=["POST"])
@module_required(MODULE)
def adr_told(row_id):
    from app.models.adverse_reaction import AdverseReaction
    from app.utils import adverse_reaction as adr

    row = db.get_or_404(AdverseReaction, row_id)
    try:
        adr.tell_prescriber(row, request.form)
    except adr.ReactionError as err:
        db.session.rollback()
        flash(t("adr.err_" + str(err)), "error")
        return _adr_back(row, request.form.get("back"))
    db.session.commit()
    flash(t("adr.saved"), "success")
    return _adr_back(row, request.form.get("back"))


@pharmacy_bp.route("/adr/<int:row_id>/reported", methods=["POST"])
@module_required(MODULE)
def adr_reported(row_id):
    from app.models.adverse_reaction import AdverseReaction
    from app.utils import adverse_reaction as adr
    from app.utils import notifications

    row = db.get_or_404(AdverseReaction, row_id)
    try:
        adr.mark_reported(row, request.form, current_user)
    except adr.ReactionError as err:
        db.session.rollback()
        flash(t("adr.err_" + str(err)), "error")
        return redirect(url_for("pharmacy.adr_board"))
    db.session.commit()
    notifications.invalidate()
    flash(t("adr.saved"), "success")
    return redirect(url_for("pharmacy.adr_board"))


def _local_when(raw):
    """A ``datetime-local`` value in the clinic's time, to UTC; or None."""
    from datetime import datetime

    from app.utils.clock import to_utc

    try:
        return to_utc(datetime.fromisoformat((raw or "").strip()))
    except ValueError:
        return None


@pharmacy_bp.route("/prep/<int:prep_id>/label")
@module_required(MODULE)
def prep_label(prep_id):
    """GAHAR MMS.13 — the standard label of a prepared dose (a–h)."""
    from app.models import DosePrep
    from app.utils import clinical_pharmacy

    row = db.get_or_404(DosePrep, prep_id)
    return render_template("pharmacy/prep_label.html", prep=row, order=row.order,
                           high_alert=clinical_pharmacy.high_alert_for(row.order))


# --- parenteral nutrition (TPN_PLAN.md ت-١) ------------------------------

def _tpn():
    from app.utils import tpn

    return tpn


def _tpn_log(action, order, detail=None):
    from app.models import ActivityLog

    ActivityLog.record(action, user_id=getattr(current_user, "id", None),
                       entity="tpn_order", entity_id=order.id, detail=detail)


@pharmacy_bp.route("/tpn")
@module_required(MODULE)
def tpn():
    """The bags waiting on the pharmacy: to verify, then to prepare."""
    _ward_or_404()
    to_verify, to_prepare = _tpn().pharmacy_queue()
    work = {}
    for row in to_verify + to_prepare:
        try:
            work[row.id] = _tpn().work(row)
        except _tpn().TpnError:
            work[row.id] = None
    return render_template("pharmacy/tpn.html", to_verify=to_verify,
                           to_prepare=to_prepare, work=work,
                           dextrose=_tpn().dextrose_form(),
                           dextrose_kcal=_tpn().DEXTROSE_KCAL,
                           source_energy=_tpn().SOURCE_ENERGY,
                           sources=_tpn().SOURCES)


@pharmacy_bp.route("/tpn/dextrose", methods=["POST"])
@module_required(MODULE)
def tpn_dextrose():
    """Which dextrose the pharmacy stocks — said once, read by every order."""
    _ward_or_404()
    from app.models import ActivityLog

    old = _tpn().dextrose_form()
    try:
        _tpn().set_dextrose_form(request.form.get("form"))
    except _tpn().TpnError as why:
        flash(t("tpn.err_" + str(why)), "error")
        return redirect(url_for("pharmacy.tpn"))
    ActivityLog.record("tpn_dextrose_form", user_id=current_user.id,
                       entity="setting",
                       detail=f"{old or '—'} → {request.form.get('form')}")
    db.session.commit()
    flash(t("tpn.dextrose_saved"), "success")
    return redirect(url_for("pharmacy.tpn"))


@pharmacy_bp.route("/tpn/<int:order_id>/verify", methods=["POST"])
@module_required(MODULE)
def tpn_verify(order_id):
    _ward_or_404()
    from app.models import TpnOrder

    order = db.get_or_404(TpnOrder, order_id)
    try:
        _tpn().verify(order, user=current_user)
    except _tpn().TpnError as why:
        db.session.rollback()
        flash(t("tpn.err_" + str(why)), "error")
    else:
        _tpn_log("tpn_verified", order)
        db.session.commit()
        flash(t("tpn.verified"), "success")
    return redirect(url_for("pharmacy.tpn"))


@pharmacy_bp.route("/tpn/<int:order_id>/prepare", methods=["POST"])
@module_required(MODULE)
def tpn_prepare(order_id):
    _ward_or_404()
    from app.models import TpnOrder

    order = db.get_or_404(TpnOrder, order_id)
    raw = (request.form.get("use_by") or "").strip()
    use_by = _local_when(raw) if raw else None
    if raw and use_by is None:
        flash(t("tpn.err_use_by"), "error")
        return redirect(url_for("pharmacy.tpn"))
    try:
        _tpn().prepare(order, user=current_user, batch=request.form.get("batch"),
                       use_by=use_by)
    except _tpn().TpnError as why:
        db.session.rollback()
        flash(t("tpn.err_" + str(why)), "error")
    else:
        _tpn_log("tpn_prepared", order, detail=order.batch)
        db.session.commit()
        flash(t("tpn.prepared"), "success")
    return redirect(url_for("pharmacy.tpn"))
