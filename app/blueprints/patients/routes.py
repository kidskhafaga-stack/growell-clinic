"""Patients & Families module (Phase 2).

Covers patient CRUD with manual/auto file numbers, photo upload, medical
alerts, family grouping, parents/guardians and sibling linking.
"""
import json
import os
import uuid
from datetime import date, datetime
from datetime import time as dtime

from flask import (
    Response,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required

from app.data_home import upload_dir
from app.blueprints.patients import patients_bp
from app.extensions import db
from app.i18n import t
from app.models import (
    BLOOD_TYPES,
    CLIENT_CATEGORIES,
    Family,
    GENDERS,
    CONSENT_TYPES,
    PARENT_RELATIONS,
    ActivityLog,
    Consent,
    Parent,
    Patient,
    PatientAttachment,
    OPINION_KINDS,
    OPINION_URGENCIES,
    PatientProblem,
    REFUSAL_KINDS,
    VERBAL_CHANNELS,
)
from app.utils import patient_basics as _basics
from app.utils.clock import local_today
from app.utils.uploads import ATTACHMENT_KINDS, save_document
from app.utils.decorators import capability_required, client_ip, module_required
from app.models.patient_need import KINDS as _NEED_KINDS
from app.utils.needs import state as _needs_state
from app.utils.paging import paginate
from app.utils.imports import (
    allowed_import_file,
    build_rows,
    build_template_csv,
    build_template_workbook,
    derive_guardian_name,
    guess_mapping,
    import_fields,
    normalize_phone,
    parse_date,
    parse_gender,
    read_matrix,
    REQUIRED_KEYS,
)
from app.utils.patients import (
    apply_patient_search,
    delete_patient_photo,
    generate_patient_number,
    patient_number_allocator,
    save_patient_photo,
)

MODULE = "patients"


def _upload_dir():
    return upload_dir("patients")


@patients_bp.route("/<int:patient_id>/documents", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def upload_document(patient_id):
    """Upload a document (lab/imaging/report) straight to the patient file."""
    patient = db.get_or_404(Patient, patient_id)
    stored = save_document(request.files.get("file"))
    if not stored:
        flash(t("visits.att_bad_type"), "warning")
        return redirect(url_for("patients.view", patient_id=patient.id) + "#documents")
    kind = request.form.get("kind")
    db.session.add(PatientAttachment(
        patient_id=patient.id, filename=stored,
        original_name=request.files["file"].filename,
        kind=kind if kind in ATTACHMENT_KINDS else "report",
        label=(request.form.get("label") or "").strip() or None,
        uploaded_by=current_user.id,
    ))
    db.session.commit()
    flash(t("visits.att_uploaded"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#documents")


@patients_bp.route("/documents/<int:att_id>/delete", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def delete_document(att_id):
    att = db.get_or_404(PatientAttachment, att_id)
    patient_id = att.patient_id
    # The file stays: the deletion goes in the record trail, and «رجّعه»
    # brings the document back whole (SECURITY_PLAN أ-٥ (٥)).
    db.session.delete(att)
    db.session.commit()
    flash(t("visits.att_removed"), "info")
    return redirect(url_for("patients.view", patient_id=patient_id) + "#documents")


# ---------------------------------------------------------------- list -----
@patients_bp.route("/")
@module_required(MODULE)
def index():
    q = (request.args.get("q") or "").strip()
    flag = (request.args.get("flag") or "").strip()
    query = apply_patient_search(Patient.query, q)
    if flag == "teen_no_phone":
        # Reception task: active teens (≥13) with no personal phone captured yet.
        from app.models.patient import own_phone_cutoff
        query = query.filter(
            Patient.is_active.is_(True),
            Patient.date_of_birth <= own_phone_cutoff(),
            db.or_(Patient.own_phone.is_(None), Patient.own_phone == ""),
        )
    elif flag == "missed_checkup":
        # The children a doctor asked back whose date has passed with nobody
        # seen — the follow-ups screen's own answer (utils/followup).
        from app.utils.checkup_dates import missed_patient_ids
        query = query.filter(Patient.id.in_(missed_patient_ids() or [0]))
    pagination = paginate(query.order_by(Patient.created_at.desc()))

    stats = {
        "total": Patient.query.count(),
        "active": Patient.query.filter_by(is_active=True).count(),
        "male": Patient.query.filter_by(gender="male").count(),
        "female": Patient.query.filter_by(gender="female").count(),
    }
    # «طلبات الأهل» (أ-٥) — a door only once the clinic offers something or
    # a request is waiting, so the list stays as it was until then.
    from app.utils import parents_requests as _pr
    try:
        requests_door = bool(_pr.offered()) or _pr.waiting_count() > 0
    except Exception:  # noqa: BLE001 — a door never breaks the list
        requests_door = False
    # «قراءات من الأهل» (أ-١١) — the same rule: a door once the page asks
    # for readings or one is waiting, with how many are waiting.
    from app.utils import parents_readings as _prd
    try:
        readings_waiting = _prd.waiting_count() if _prd.module_on() else 0
        readings_door = bool(_prd.offered()) or readings_waiting > 0
    except Exception:  # noqa: BLE001 — a door never breaks the list
        readings_door, readings_waiting = False, 0
    # «أسئلة الأهل» (أ-١٣) — for whoever answers them, once the clinic
    # offers it or a question is waiting, with how many are waiting.
    from app.utils import parents_questions as _pq
    try:
        if _pq.module_on() and current_user.can("patient_medical"):
            questions_waiting = _pq.waiting_count()
            questions_door = _pq.on() or questions_waiting > 0
        else:
            questions_door, questions_waiting = False, 0
    except Exception:  # noqa: BLE001 — a door never breaks the list
        questions_door, questions_waiting = False, 0
    return render_template(
        "patients/list.html", patients=pagination.items, pagination=pagination,
        q=q, stats=stats, flag=flag, requests_door=requests_door,
        readings_door=readings_door, readings_waiting=readings_waiting,
        questions_door=questions_door, questions_waiting=questions_waiting,
    )


def _exposure(patient):
    """What the child's scans gave them — for the medical file only."""
    if not current_user.can("patient_medical"):
        return None
    from app.utils import radiation

    return radiation.summary(patient.id)


# ------------------------------------------------------- files on hold ----
@patients_bp.route("/holds")
@module_required(MODULE)
def holds():
    """Every open financial note — holds first — and the ones with a booking
    today or a bed now marked, for the finance manager and the manager on
    duty."""
    from app.utils import patient_flags as flags

    return render_template("patients/holds.html", rows=flags.open_holds(),
                           today=flags.held_today(),
                           may_lift=flags.can_clear(current_user))


# ------------------------------------------- طلبات الأهل — أ-٥ ----
@patients_bp.route("/parents-requests", methods=["GET", "POST"])
@module_required(MODULE)
def parents_requests():
    """What families asked for from their page outside (PARENTS_ONLINE_PLAN
    أ-٥): «إصدار» closes a certificate or a vaccination report and opens the
    paper; a medical report opens the doctor's form and closes when the
    doctor issues it. A paid one opens an unpaid bill — the cashier says
    whether it was paid."""
    from app.models import ParentRequest
    from app.utils import parents_outside as po
    from app.utils import parents_requests as pr

    from app.utils import parents_link_ask as pla

    if request.method == "POST":
        action = request.form.get("action", "")
        if action in ("link_send", "link_close", "link_rematch"):
            # أ-١٨ — «بوابة الأهل» from WhatsApp, waiting for a person.
            from app.models import ParentLinkAsk
            ask = ParentLinkAsk.query.get(request.form.get("ask_id", type=int) or 0)
            here = url_for("patients.parents_requests") + "#link-asks"
            if ask is None or ask.status != "new":
                return redirect(here)
            if action == "link_close":
                pla.close(ask, current_user)
                flash(t("parents_link.closed"), "info")
            elif action == "link_rematch":
                pla.rematch(ask)
                flash(t("parents_link.rematched_ok") if ask.family_id else t("parents_link.rematched_no"),
                      "success" if ask.family_id else "warning")
            else:
                try:
                    log = pla.send_link(ask, current_user)
                    if getattr(log, "provider", "") == "web" and getattr(log, "link", None):
                        db.session.commit()
                        return redirect(log.link)
                    flash(t("parents_link.sent"), "success")
                except pla.AskError as err:
                    flash(t(f"parents_link.err_{err}"), "warning")
            db.session.commit()
            return redirect(here)
        if action == "pull":
            if not po.configured():
                flash(t("parents_online.not_configured"), "warning")
            else:
                try:
                    res = pr.pull()
                    flash(t("parents_req.pulled", n=res["new"]), "success")
                except po.OutsideError as exc:
                    current_app.logger.info("parents requests: %s", exc)
                    flash(t("parents_req.pull_failed"), "danger")
            return redirect(url_for("patients.parents_requests"))
        req = db.get_or_404(ParentRequest, request.form.get("req_id", type=int))
        try:
            if action == "issue":
                return redirect(pr.issue(req, current_user))
            if action == "bill":
                inv = pr.bill(req, current_user)
                db.session.commit()
                if inv is not None:
                    return redirect(url_for("finance.invoice_view", invoice_id=inv.id))
            elif action == "cancel":
                pr.cancel(req, current_user, request.form.get("reason", ""))
                flash(t("parents_req.cancelled"), "success")
            elif action in ("pay_ok", "pay_no"):
                # §3-ي — only whoever takes money says whether it arrived.
                if not current_user.can_collect:
                    abort(403)
                if action == "pay_ok":
                    inv = pr.confirm_pay(req, current_user)
                    if inv is None:  # ي-٤ — a booking's deposit, into the family's account
                        flash(t("parents_pay.done_ok_deposit"), "success")
                    else:
                        flash(t("parents_pay.done_ok", number=inv.invoice_number), "success")
                else:
                    pr.reject_pay(req, current_user)
                    flash(t("parents_pay.done_no"), "info")
        except pr.RequestError as err:
            flash(t(f"parents_req.err_{err}"), "warning")
        return redirect(url_for("patients.parents_requests"))
    show = request.args.get("show", "new")
    # «اطلب ميعاد» lives in «طلبات المواعيد», not here (أ-١٢) — except its
    # online deposit (ي-٤), so every «دفعت» waits on one screen.
    papers = ParentRequest.kind.in_(pr.PAPERS)
    if show != "all":
        q = ParentRequest.query.filter(db.or_(db.and_(papers, ParentRequest.status == "new"),
                                              db.and_(ParentRequest.kind == "appt",
                                                      ParentRequest.status == "new",
                                                      ParentRequest.pay_state == "claimed")))
    else:
        q = ParentRequest.query.filter(db.or_(papers, db.and_(ParentRequest.kind == "appt",
                                                              ParentRequest.pay_state.isnot(None))))
    rows = q.order_by(ParentRequest.asked_at.desc()).limit(300).all()
    lang = getattr(g, "lang", "ar")
    return render_template("patients/parents_requests.html", rows=rows, show=show, pr=pr,
                           configured=po.configured(), offered=pr.offered(),
                           wa={r.id: pr.whatsapp_text(r, lang) for r in rows if r.status == "done"},
                           link_mode=pla.mode(), link_asks=pla.waiting(), mask=pla.mask)


# ----------------------------------------------------- «اسأل الدكتور» ----
@patients_bp.route("/parents-questions", methods=["GET", "POST"])
@module_required("visits")
@capability_required("patient_medical")
def parents_questions():
    """Questions families asked the doctor from their page outside
    (PARENTS_ONLINE_PLAN.md أ-١٣). Each ends in an answer, «محتاج يجي
    العيادة», or closed with a reason kept inside — the page says which."""
    from app.models import ParentQuestion
    from app.utils import parents_outside as po
    from app.utils import parents_questions as pq

    if request.method == "POST":
        action = request.form.get("action", "")
        here = url_for("patients.parents_questions")
        if action == "pull":
            if not po.configured():
                flash(t("parents_online.not_configured"), "warning")
            else:
                try:
                    res = pq.pull()
                    flash(t("parents_qa.pulled", n=res["new"]), "success")
                except po.OutsideError as exc:
                    current_app.logger.info("parents questions: %s", exc)
                    flash(t("parents_qa.pull_failed"), "danger")
            return redirect(here)
        q = db.get_or_404(ParentQuestion, request.form.get("q_id", type=int))
        try:
            if action == "answer":
                pq.answer(q, current_user, request.form.get("answer", ""))
                flash(t("parents_qa.answered"), "success")
                return redirect(url_for("patients.parents_questions", done=q.id) + f"#q{q.id}")
            if action == "see":
                pq.see(q, current_user, request.form.get("answer", ""))
                flash(t("parents_qa.saw"), "success")
                return redirect(url_for("patients.parents_questions", done=q.id) + f"#q{q.id}")
            if action == "close":
                pq.close(q, current_user, request.form.get("reason", ""))
                flash(t("parents_qa.closed"), "success")
                return redirect(here)
        except ValueError as err:
            flash(t(f"parents_qa.err_{err}"), "warning")
            return redirect(here + f"#q{q.id}")
        abort(400)
    pq.maybe_pull()
    show = request.args.get("show", "new")
    done_id = request.args.get("done", type=int)
    query = ParentQuestion.query
    if show != "all":
        query = query.filter(db.or_(ParentQuestion.status == "new", ParentQuestion.id == (done_id or 0)))
    rows = query.order_by((ParentQuestion.status == "new").desc(), ParentQuestion.asked_at.desc()).limit(200).all()
    lang = getattr(g, "lang", "ar")
    from app.models import Visit
    last = {}
    for r in rows:
        if r.patient_id not in last:
            last[r.patient_id] = (Visit.query.filter_by(patient_id=r.patient_id)
                                  .order_by(Visit.visit_date.desc(), Visit.id.desc()).first())
    return render_template("patients/parents_questions.html", rows=rows, show=show, done_id=done_id,
                           configured=po.configured(), offered=pq.offered(), last=last,
                           wa={r.id: pq.whatsapp_text(r, lang) for r in rows if r.status in ("answered", "see")})


# ------------------------------------------------------- phone worklist ----
@patients_bp.route("/phones")
@module_required(MODULE)
def phones():
    """The reception task list: who the clinic cannot reach, and a box to fix
    it from. It replaces a notification whose only action was a count."""
    from app.utils.phonebook import worklist

    return render_template("patients/phones.html",
                           **worklist(getattr(g, "lang", "ar")))


@patients_bp.route("/phones/save", methods=["POST"])
@module_required(MODULE)
def phones_save():
    """Save one number and come straight back to the list.

    Back to the list, not into the patient's file: the whole point is working
    through thirteen of these without leaving the screen.
    """
    from app.utils.phonebook import save_number

    patient = db.get_or_404(Patient, request.form.get("patient_id", type=int))
    ok, number = save_number(
        patient, request.form.get("phone"),
        (request.form.get("target") or "own").strip(),
        request.form.get("guardian_id", type=int))
    if not ok:
        flash(t("phones.bad_number"), "danger")
    else:
        ActivityLog.record("patient.phone_add", user_id=current_user.id,
                           entity="patient", entity_id=patient.id,
                           detail=number, ip_address=client_ip())
        db.session.commit()
        flash(t("phones.saved"), "success")
    return redirect(url_for("patients.phones"))


# ------------------------------------------------------------ analytics ----
@patients_bp.route("/analytics")
@module_required(MODULE)
def analytics():
    """Patient analytics: gender / age distribution + top diagnoses in a period.

    **Replaced by the medical board** for whoever can open the reports —
    asked as «البورد الطبي بدل تحليل المرضى», built under the reports, and
    then reported as «مش شايف التعديل» because every door here still opened
    this page. The doors stay where people know them; this sends them on.
    Somebody without the reports keeps the page they had.
    """
    from datetime import datetime, timedelta

    if current_user.can_open("reports"):
        preset = {30: "30", 90: "90", 365: "year"}.get(
            request.args.get("days", type=int))
        return redirect(url_for("reports.medical_board", preset=preset))

    from sqlalchemy import func

    from app.blueprints.main.routes import AGE_GROUPS, _age_group
    from app.models import Diagnosis, Visit

    days = request.args.get("days", 90, type=int)
    if days not in (30, 90, 180, 365):
        days = 90
    start = local_today() - timedelta(days=days)

    patients = Patient.query.filter_by(is_active=True).all()
    groups = {key: 0 for key, _ in AGE_GROUPS}
    male = female = 0
    for p in patients:
        if p.gender == "male":
            male += 1
        elif p.gender == "female":
            female += 1
        groups[_age_group(p.age_days)] += 1
    stats = {"total": len(patients), "male": male, "female": female, "groups": groups}

    # Top diagnoses recorded in visits within the period.
    top_dx = (
        db.session.query(Diagnosis.title, func.count().label("n"))
        .join(Visit, Diagnosis.visit_id == Visit.id)
        .filter(Visit.visit_date >= start, Diagnosis.title.isnot(None))
        .group_by(Diagnosis.title)
        .order_by(func.count().desc())
        .limit(10)
        .all()
    )
    period = {
        "days": days,
        "new_patients": Patient.query.filter(Patient.created_at >= start).count(),
        "visits": Visit.query.filter(Visit.visit_date >= start).count(),
    }
    return render_template(
        "patients/analytics.html", stats=stats,
        age_groups=[k for k, _ in AGE_GROUPS], top_dx=top_dx, period=period,
    )


# ------------------------------------------------------------ archiving ----
@patients_bp.route("/archive")
@module_required(MODULE)
def archive():
    """Archiving hub: policy, the inactivity candidate list, active/inactive
    analytics and the archived files (with restore)."""
    from app.utils.archiving import (
        age_limit, archive_stats, auto_enabled, inactive_years, review,
        spare_chronic,
    )

    years = inactive_years()
    lists = review(years)
    archived = (Patient.query.filter_by(is_active=False)
                .order_by(Patient.archived_at.desc())
                .limit(200).all())
    return render_template(
        "patients/archive.html",
        stats=archive_stats(years), years=years, auto_enabled=auto_enabled(),
        age_limit=age_limit(), spare_chronic=spare_chronic(),
        candidates=lists["due"], kept=lists["kept"],
        archived=archived, today=local_today(),
    )


@patients_bp.route("/archive/settings", methods=["POST"])
@module_required(MODULE)
def archive_settings():
    from app.models import Setting

    years = request.form.get("years", type=int) or 3
    Setting.set("archive_inactive_years", str(min(max(years, 1), 20)))
    Setting.set("archive_auto_enabled", "1" if request.form.get("auto_enabled") else "0")
    # The age is the clinic's number or nothing. Blank turns the rule off —
    # a default here would be the program deciding when a child is done.
    from app.utils.archiving import AGE_MAX, AGE_MIN
    age = request.form.get("age_years", type=int)
    Setting.set("archive_age_years",
                str(min(age, AGE_MAX)) if age and age >= AGE_MIN else "")
    Setting.set("archive_spare_chronic",
                "1" if request.form.get("spare_chronic") else "0")
    db.session.commit()
    flash(t("archive.settings_saved"), "success")
    return redirect(url_for("patients.archive"))


@patients_bp.route("/archive/run", methods=["POST"])
@module_required(MODULE)
def archive_run():
    """Archive every current inactivity candidate now (manual sweep)."""
    from app.utils.archiving import auto_archive
    n = auto_archive()
    ActivityLog.record("patient.archive_sweep", user_id=current_user.id,
                       entity="patient", detail=str(n), ip_address=client_ip())
    db.session.commit()
    flash(t("archive.swept", n=n), "success" if n else "info")
    return redirect(url_for("patients.archive"))


@patients_bp.route("/<int:patient_id>/medications", methods=["POST"])
@module_required(MODULE)
def medication_add(patient_id):
    """Record a medicine the child is already on.

    Open to the staff who hear it, because the person who learns that a child
    takes something is usually whoever the mother is talking to. Who wrote it
    is stored, since "the mother says he takes something white" and "the
    neurologist's letter says 200mg twice a day" are not the same evidence.
    """
    from app.utils import patient_meds as meds

    patient = db.get_or_404(Patient, patient_id)
    row = meds.add(
        patient, request.form.get("name"), user=current_user,
        dose=(request.form.get("dose") or "").strip(),
        frequency=(request.form.get("frequency") or "").strip(),
        reason=(request.form.get("reason") or "").strip(),
        generic_id=request.form.get("generic_id", type=int),
        drug_id=request.form.get("drug_id", type=int),
    )
    flash(t("meds.added") if row else t("meds.need_name"),
          "success" if row else "danger")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#meds")


@patients_bp.route("/medications/<int:med_id>/stop", methods=["POST"])
@module_required(MODULE)
def medication_stop(med_id):
    """End a medicine. The row stays — see ``patient_meds.stop``."""
    from app.models import PatientMedication
    from app.utils import patient_meds as meds

    row = db.get_or_404(PatientMedication, med_id)
    meds.stop(row, user=current_user, reason=request.form.get("stop_reason"))
    flash(t("meds.stopped"), "info")
    return redirect(url_for("patients.view", patient_id=row.patient_id) + "#meds")


# ------------------------------------------------ needs & preferences ------
# `PCC.12` — ورا الصلاحية الإكلينيكية زي اللوحات الطبية في الملف: دين الأسرة
# ومخاوف الطفل مش معلومات للاستقبال. شوف `utils/needs`.
def _needs_back(patient_id):
    return redirect(url_for("patients.view", patient_id=patient_id) + "#needs")


@patients_bp.route("/<int:patient_id>/needs", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def need_add(patient_id):
    from app.utils import needs

    patient = db.get_or_404(Patient, patient_id)
    try:
        needs.add(patient, request.form.get("kind"), request.form.get("text"),
                  user=current_user)
    except ValueError:
        flash(t("needs.need_words"), "error")
        return _needs_back(patient.id)
    db.session.commit()
    flash(t("needs.added"), "success")
    return _needs_back(patient.id)


@patients_bp.route("/<int:patient_id>/needs/none", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def need_none(patient_id):
    """«سألنا — مفيش». بيختم إن السؤال اتسأل؛ مش بيمسح حاجة."""
    from app.utils import needs

    patient = db.get_or_404(Patient, patient_id)
    try:
        needs.asked_none(patient, user=current_user)
    except ValueError:
        flash(t("needs.has_some"), "warning")
        return _needs_back(patient.id)
    db.session.commit()
    flash(t("needs.asked_saved"), "success")
    return _needs_back(patient.id)


@patients_bp.route("/needs/<int:need_id>/end", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def need_end(need_id):
    """الاحتياج خلص — بيتقفل بسببه، مش بيتمسح."""
    from app.models import PatientNeed
    from app.utils import needs

    row = db.get_or_404(PatientNeed, need_id)
    needs.end(row, user=current_user, reason=request.form.get("reason"))
    db.session.commit()
    flash(t("needs.ended"), "info")
    return _needs_back(row.patient_id)


@patients_bp.route("/<int:patient_id>/flag", methods=["POST"])
@module_required(MODULE)
def flag_raise(patient_id):
    """Record that a family does not pay, or pays only after being chased.

    Open to the staff who meet it — reception, the doctor, the office. Taking
    it off is a different permission, so the person who wrote it while annoyed
    is not the one who lifts it.
    """
    from app.utils import patient_flags as flags

    patient = db.get_or_404(Patient, patient_id)
    level = (request.form.get("level") or "warn").strip()
    reason = (request.form.get("reason") or "").strip()
    flag = flags.raise_flag(patient.id, level, reason, user_id=current_user.id,
                            kind=(request.form.get("kind") or "account").strip())
    if flag is None:
        flash(t("flags.need_reason"), "danger")
        return redirect(request.referrer
                        or url_for("patients.view", patient_id=patient.id))
    ActivityLog.record("patient.flag", user_id=current_user.id,
                       entity="patient", entity_id=patient.id,
                       detail=level, ip_address=client_ip())
    db.session.commit()
    flash(t("flags.raised"), "warning")
    return redirect(request.referrer
                    or url_for("patients.view", patient_id=patient.id))


@patients_bp.route("/<int:patient_id>/flag/clear", methods=["POST"])
@login_required
def flag_clear(patient_id):
    """Take the flag off when the behaviour changes — admin or finance only.

    Deliberately **not** behind ``module_required("patients")``. The
    accountant is the one person who actually knows whether the money arrived,
    and an accountant has no patients module — so gating on it meant the only
    people who could clear a payment flag were the ones who could not check
    it. Same shape as ``cashier_access``, which lets reception take money
    without handing them the whole of finance. The capability is checked
    below, so nothing is opened up: it is a narrower gate, not an absent one.
    """
    from app.utils import patient_flags as flags

    patient = db.get_or_404(Patient, patient_id)
    if not flags.can_clear(current_user):
        flash(t("flags.no_permission_clear"), "danger")
        return redirect(request.referrer
                        or url_for("patients.view", patient_id=patient.id))
    flag = flags.clear_flag(patient.id, request.form.get("clear_reason"),
                            user_id=current_user.id)
    if flag is not None:
        ActivityLog.record("patient.flag_clear", user_id=current_user.id,
                           entity="patient", entity_id=patient.id,
                           ip_address=client_ip())
        db.session.commit()
        flash(t("flags.cleared"), "success")
    return redirect(request.referrer
                    or url_for("patients.view", patient_id=patient.id))


@patients_bp.route("/<int:patient_id>/archive", methods=["POST"])
@module_required(MODULE)
def archive_one(patient_id):
    from app.utils.archiving import archive_patient
    patient = db.get_or_404(Patient, patient_id)
    if archive_patient(patient, reason="manual"):
        ActivityLog.record("patient.archive", user_id=current_user.id,
                           entity="patient", entity_id=patient.id,
                           detail=patient.patient_number, ip_address=client_ip())
        db.session.commit()
        flash(t("archive.archived_one", name=patient.display_name(g.get("lang", "ar"))),
              "info")
    return redirect(request.referrer or url_for("patients.view", patient_id=patient.id))


@patients_bp.route("/<int:patient_id>/archive-exempt", methods=["POST"])
@module_required(MODULE)
def archive_exempt(patient_id):
    """«ما يتأرشفش» on or off, for one file. Logged, because a file that
    silently never leaves the roster is a decision somebody should own."""
    from app.utils.archiving import exempt
    patient = db.get_or_404(Patient, patient_id)
    on = request.form.get("on") == "1"
    exempt(patient, user=current_user, on=on)
    ActivityLog.record("patient.archive_exempt" if on
                       else "patient.archive_exempt_lifted",
                       user_id=current_user.id, entity="patient",
                       entity_id=patient.id, detail=patient.patient_number,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("archive.exempted" if on else "archive.exempt_lifted",
            name=patient.display_name(g.get("lang", "ar"))), "info")
    return redirect(request.referrer or url_for("patients.view", patient_id=patient.id))


@patients_bp.route("/<int:patient_id>/restore", methods=["POST"])
@module_required(MODULE)
def restore_one(patient_id):
    from app.utils.archiving import restore_patient
    patient = db.get_or_404(Patient, patient_id)
    done = restore_patient(patient, user=current_user)
    if done:
        ActivityLog.record("patient.restore", user_id=current_user.id,
                           entity="patient", entity_id=patient.id,
                           detail=patient.patient_number, ip_address=client_ip())
        db.session.commit()
        flash(t("archive.restored_kept" if done == "kept" else "archive.restored_one",
                name=patient.display_name(g.get("lang", "ar"))),
              "success")
    return redirect(request.referrer or url_for("patients.view", patient_id=patient.id))


# -------------------------------------------------------------- create -----
@patients_bp.route("/new", methods=["GET", "POST"])
@module_required(MODULE)
def create():
    families = Family.query.order_by(Family.family_name).all()
    prefill_family = request.args.get("family_id", type=int)

    if request.method == "POST":
        form = _read_patient_form()
        error = _validate_patient(form, existing=None)
        if error:
            flash(error, "danger")
            return render_template(
                "patients/form.html", **_patient_chips(),
                patient=None, form=form, families=families,
                genders=GENDERS, blood_types=BLOOD_TYPES,
                suggested_number=form.get("patient_number"),
            )

        family_id = _resolve_family(form)

        patient = Patient(
            patient_number=form["patient_number"],
            reference_number=form["reference_number"] or None,
            family_id=family_id,
            full_name=form["full_name"],
            full_name_en=form["full_name_en"],
            date_of_birth=form["date_of_birth"],
            gender=form["gender"],
            national_id=form["national_id"],
            own_phone=form["own_phone"] or None,
            blood_type=form["blood_type"],
            birth_weight_kg=form["birth_weight_kg"],
            gestation_weeks=form["gestation_weeks"],
            gestation_days=form["gestation_days"],
            birth_time=form["birth_time"],
            baseline_spo2=form["baseline_spo2"],
            allergies=form["allergies"],
            chronic_diseases=form["chronic_diseases"],
            notes=form["notes"],
            is_active=form["is_active"],
        )

        photo = save_patient_photo(request.files.get("photo"), _upload_dir())
        if photo:
            patient.photo = photo

        db.session.add(patient)
        db.session.flush()
        ActivityLog.record(
            "patient.create", user_id=current_user.id, entity="patient",
            entity_id=patient.id, detail=patient.patient_number,
            ip_address=client_ip(),
        )
        db.session.commit()
        flash(t("patients.created"), "success")
        return redirect(url_for("patients.view", patient_id=patient.id))

    return render_template(
        "patients/form.html", **_patient_chips(),
        patient=None, form={"is_active": True}, families=families,
        genders=GENDERS, blood_types=BLOOD_TYPES,
        suggested_number=generate_patient_number(),
        prefill_family=prefill_family,
    )


def _implanted_in(patient_id):
    """Everything inside this child (SAS.11) — read through the theatre's
    own reader, so the file and the recall agree on what counts."""
    from app.utils.theatres import implanted_in

    return implanted_in(patient_id)


# ---------------------------------------------------------------- view -----
def _linked_accounts(patient):
    try:
        from app.utils.who_wrote import accounts_for

        return accounts_for(patient)
    except Exception:  # noqa: BLE001 — the file opens whatever this says
        return None


@patients_bp.route("/<int:patient_id>")
@module_required(MODULE)
def view(patient_id):
    from app.models import Invoice, PayerEntity, Prescription
    from app.models.care_plan import GOAL_PROGRESS
    from app.models.patient_education import METHODS as EDUCATION_METHODS
    from app.models.patient_education import TOPICS as EDUCATION_TOPICS
    from app.utils import education as education_util
    from app.utils import ai as ai_utils
    from app.utils import care_plan as care_planning
    from app.utils import followup as followups_util
    from app.utils import lab_series, series

    patient = db.get_or_404(Patient, patient_id)
    # Read once, and everything about ICD.15 is worked out from it. Four
    # separate reads would be four chances for the badge, the checklist and
    # the goals to describe different plans.
    _care_plan = care_planning.current(patient.id)
    _education_rows = education_util.given(patient.id)
    # Same rule for growth: one read feeds the banner at the top and the tab
    # further down, so the two cannot quote different numbers for the same
    # measurement.
    _growth_picture = patient.growth_picture
    # سجل الطوارئ بتاع الطفل ده. بيتقرا مرة، والبنود الناقصة بتتحسب من
    # نفس الصفوف — علشان الشارة اللي على الحضور والقايمة اللي تحته ما
    # يقولوش حاجتين مختلفين عن نفس الحضور.
    from app.utils import emergency as er_util
    from app.utils.facility import module_enabled

    _emergency = er_util.for_patient(patient.id) if module_enabled(
        "emergency") else []
    _emergency_missing = {r.id: er_util.missing(r) for r in _emergency}
    from app.utils import sedation as sed_util

    _sedation = (sed_util.for_patient(patient.id)
                 if module_enabled("theatres") else [])
    _sedation_missing = {r.id: sed_util.missing(r) for r in _sedation}
    # **ومفيش وحدة تتقفل.** الأمر الشفهي مش تبع قسم: بيحصل في العيادة
    # وفي الداخلي وفي الطوارئ وعلى التليفون بالليل، ووحدة تشيله كانت
    # هتخلّي نص الأوامر بره السجل.
    from app.utils import verbal_order as vo_util

    _verbal = vo_util.for_patient(patient.id)
    _verbal_missing = {r.id: vo_util.missing(r) for r in _verbal}
    # ونفس الحكاية: الرفض مش تبع وحدة — بيحصل في العيادة وفي الداخلي
    # وفي الطوارئ، والمعيار بيقول الاستمارة تبقى **في الملف**.
    from app.utils import refusal as no_util

    _refusals = no_util.for_patient(patient.id)
    _refusal_missing = {r.id: no_util.missing(r) for r in _refusals}
    # القساطر — `CSS.03` دليل ٤ بيقول إنها بتتسجّل **في الملف**،
    # والخريطة بتتحسب من الصفوف مش متخزّنة.
    from app.utils import lines as line_util

    _lines = line_util.for_patient(patient.id)
    # الاستشارة والرأي التاني — دليل ٥ في `ACT.10` بيقول إن التبادل
    # بيتسجّل **في الملف**، فمكانه هنا.
    from app.utils import opinions as op_util

    _opinions = op_util.for_patient(patient.id)
    _opinion_missing = {r.id: op_util.missing(r) for r in _opinions}
    # التغذية — دليل ٥: التقييم والإدارة بيتسجّلوا **في الملف**.
    from app.utils import nutrition as food_util

    _food_assessments = food_util.assessments_for(patient.id)
    _diet_orders = food_util.orders_for(patient.id)
    ai_patient = (current_user.can_access("ai") and ai_utils.is_ready()
                  and ai_utils.patient_context_enabled())
    # The discussion card needs both: the record still leaves the building, and
    # a differential is its own decision on top of that.
    ai_discuss = ai_patient and ai_utils.discussion_enabled()

    prescriptions = (Prescription.query.filter_by(patient_id=patient.id)
                     .order_by(Prescription.rx_date.desc(), Prescription.id.desc()).all())
    invoices = (Invoice.query.filter_by(patient_id=patient.id)
                .order_by(Invoice.invoice_date.desc(), Invoice.id.desc()).all())
    fin = {
        "total": round(sum(i.total for i in invoices), 2),
        "paid": round(sum(i.paid for i in invoices), 2),
        "balance": round(sum(i.balance for i in invoices), 2),
    }
    # What the clinic holds for the family on their own account — shown
    # where the clinic uses it, and always where there is some.
    from app.utils import patient_credit as _credit

    fin["held"] = _credit.balance(patient.id)
    fin["credit_shown"] = _credit.shown_for(patient.id, fin["held"])
    from app.utils import consent as _consent_utils
    from app.utils.consent import all_statements
    # Device studies — echo, audiometry, ECG, spirometry. They were in three
    # places on this screen: a table on the overview, a second list at the
    # bottom of the visits tab, and nowhere they could be read per device.
    # Three copies of one list is three chances to disagree.
    from app.utils.studies import patient_studies

    # Case history brought across from the program the clinic used before. The
    # vaccinations among it became real vaccination records, so they show on
    # that tab; the plain services — كشف, إستشارة, most of a real export — had
    # nowhere to appear at all, which made "the clinic does not lose its
    # history" only half true.
    from app.models import ImportedService
    imported = (ImportedService.query
                .filter_by(patient_id=patient.id)
                .order_by(ImportedService.service_date.desc(),
                          ImportedService.id.desc()).all())

    # Brothers and sisters who are already patients here. "Add sibling" only
    # ever led to a blank new-patient form, which in a clinic that has been
    # open a while is the wrong half of the problem: the sibling usually
    # exists already, and creating him again makes two files for one child.
    from app.utils.siblings import suggest_siblings

    from app.utils import patient_flags as flags
    from app.utils import patient_meds as meds

    # The vaccination tab asks a different question from the certificate.
    # The certificate is a record to hand a family — what the child *had*.
    # This is a glance while somebody is looking at the file: where does this
    # child stand, and what is owed next. So it is built from the plan rather
    # than from the raw dose rows, which could say what happened and never
    # what is coming.
    from app.utils.course_state import annotate as annotate_courses
    from app.utils import certificates as _certs
    from app.utils.vaccines import (certificate_cards, next_due_dose,
                                    patient_plan)

    vlang = getattr(g, "lang", "ar")
    vaccine_plan = annotate_courses(patient_plan(patient, vlang))
    vaccine_next = next_due_dose(vaccine_plan)
    # «بيعمل الفحص إمتى» — the last check-up and the next one, and why.
    from app.utils.checkup_dates import for_patient as _checkup
    checkup = _checkup(patient, vaccine_next=vaccine_next, lang=vlang)

    from app.utils import coverage_card as _card

    return render_template(
        "patients/profile.html",
        checkup=checkup,
        # «الحسابات المربوطة» beside each parent (``utils/who_wrote``).
        linked_accounts=_linked_accounts(patient),
        # What this file still owes the clinic, worked out now rather than
        # kept anywhere — see `app/utils/patient_basics`.
        basics_missing=_basics.missing(patient),
        # SAS.11 — what is inside this child, on the file itself. Only what
        # went in; a plate prepared and not used is not in anybody.
        implants_in=_implanted_in(patient.id),
        vaccine_cards=certificate_cards(vaccine_plan),
        # The medical certificates issued from this patient's visits (ب-٣).
        certificates=_certs.for_patient(patient.id),
        vaccine_plan=vaccine_plan,
        vaccine_next=vaccine_next,
        studies=patient_studies(patient, getattr(g, "lang", "ar")),
        exposure=_exposure(patient),
        # Whether this clinic owns a machine at all. **A tab has to earn its
        # place**: «فحوصات الأجهزة» on the file of a single-doctor clinic with
        # no echo and no spirometer is furniture, and the same rule already
        # governs the dental, operations, stays and blood tabs. Shown when the
        # child has a study **or** the clinic has a device — because the first
        # study on a new machine has to be startable from somewhere.
        has_devices=_clinic_has_a_device(),
        imported=imported,
        payment_flag=flags.active(patient.id),
        medications=meds.history(patient),
        payment_flag_history=flags.history(patient.id),
        can_clear_flag=flags.can_clear(current_user),
        sibling_hints=suggest_siblings(patient),
        patient=patient,
        relations=PARENT_RELATIONS,
        # The child's mouth, when the clinic does dentistry. A summary and a
        # way in — the chart itself is a screen of its own and belongs there,
        # not copied into this file. Everything about dentistry was built and
        # nothing linked to it: the chart, the plans and the per-tooth history
        # all existed, and no screen in the program pointed at any of them.
        dental=_dental_summary(patient),
        consent_types=_consent_kinds(),
        consent_statements=all_statements(),
        # GAHAR PCC.08 (3). The gap is derived, never stored — the moment a
        # doctor signs, the badge goes, on every screen at once. And the
        # controls are shown only to an account that could truthfully make
        # the claim: reception pressing «I am the responsible physician» is
        # a false line on a signed document, not a warning to click past.
        consent_gap=_consent_utils.physician_missing,
        may_sign_consent=_consent_utils.may_sign(current_user),
        categories=CLIENT_CATEGORIES,
        payers=PayerEntity.query.filter_by(is_active=True).order_by(PayerEntity.name).all(),
        card_history=_card.history(patient), card_state=_card.state(patient),
        ai_patient=ai_patient, ai_discuss=ai_discuss,
        prescriptions=prescriptions, invoices=invoices, fin=fin,
        # Courses this family paid for up front. Shown on the file and not
        # only at the till, because "how many are left" is asked on the phone
        # and in the corridor as often as it is asked at the desk.
        packages=_package_card(patient.id),
        loyalty=_loyalty_card(patient),
        growth_picture=_growth_picture,
        emergency_visits=_emergency,
        sedation_records=_sedation,
        sedation_missing=_sedation_missing,
        verbal_orders=_verbal,
        verbal_missing=_verbal_missing,
        verbal_channels=VERBAL_CHANNELS,
        refusals=_refusals,
        refusal_missing=_refusal_missing,
        refusal_kinds=REFUSAL_KINDS,
        lines=_lines,
        food_assessments=_food_assessments,
        diet_orders=_diet_orders,
        opinions=_opinions,
        opinion_missing=_opinion_missing,
        opinion_kinds=OPINION_KINDS,
        opinion_urgencies=OPINION_URGENCIES,
        emergency_missing=_emergency_missing,
        growth_alert=_growth_concern(_growth_picture),
        # One reading across every visit — labs, device studies and specialty
        # panels in one list, and the EF from an echo on the same line as the
        # EF the cardiologist wrote. See app/utils/series.py.
        lab_series=series.curves_for(patient.id, getattr(g, "lang", "ar")),
        lab_latest=lab_series.latest_values(patient.id, getattr(g, "lang", "ar")),
        # **Every order, not only the ones that came back.** They existed only
        # inside the visit each was written in, so «ورّيني تحاليل الطفل ده»
        # meant opening encounters until you found them — and an order still
        # waiting, the one somebody has to chase, appeared nowhere at all.
        # GAHAR IMT.08 evidence 5: *available when needed*.
        lab_orders=lab_series.every_order(patient.id),
        # The summary a stay ends with. Built in full for ACT.15 — *"a copy of
        # the discharge summary is kept in the patient's medical record"* —
        # and reachable from nowhere on the record until now.
        stay_summaries=_discharge_summaries(patient.id),
        # Where this child is, if they are in a bed, and what is free if they
        # are not. Asked only when the clinic has beds at all: a query per
        # patient file for a module nobody switched on is work for nothing,
        # and a screen that offers to admit somebody into a hospital that does
        # not exist is worse than no screen.
        **_ward_context(patient.id),
        # `PCC.12` — «اتسأل ولا لأ» تلات حالات، والأنواع أنواع المعيار.
        needs_state=_needs_state, need_kinds=_NEED_KINDS,
        # And what they have been operated on for. Asked here because a day
        # case has no stay to hang off: without this the only place it ever
        # appeared was one date's theatre list, which nobody opens again six
        # months later — the feature built and no door to it.
        operations=_operations(patient.id),
        # Where each operation's report stands — SAS.08 asks for the report to
        # be *kept in the patient's medical record*, and the file could show
        # that an operation happened without being able to say whether anybody
        # had written it up. `none` · `short` · `unsigned` · `complete`.
        report_state=_report_state,
        # How many of the report's written elements are still empty. «ناقص ٣
        # بنود» is a different errand from «مفيش تقرير», and the word for the
        # first one carries a number.
        report_missing=_report_missing,
        # And whether the anaesthetist wrote their plan — SAS.16 EOC 2 asks
        # for *a detailed plan for anesthesia care* and names six elements,
        # four of which belong before the case. Same reason the report's
        # state is here: the file could say a child was anaesthetised without
        # being able to say whether anybody planned it.
        plan_state=_plan_state,
        # ICD.15 — the one plan the other eleven standards point at. Element
        # (ب) is the record itself, so the plan points at the assessments and
        # never copies them; see `utils/care_plan`.
        care_plan=_care_plan,
        care_plan_state=care_planning.state(_care_plan),
        care_plan_elements=care_planning.assemble(_care_plan, patient.id),
        care_plan_stands_on=care_planning.stands_on(patient.id),
        care_plan_missing=care_planning.missing(_care_plan),
        goal_progress=GOAL_PROGRESS,
        # GAHAR ICD.05 evidence 5 — what each visit told the family, and
        # whether they came back. One query for the whole file rather than one
        # per consultation: a child with three years on the books is a hundred
        # encounters.
        followups=followups_util.by_visit(patient.visits),
        # GAHAR ICD.20/ICD.21 — this child's blood across every stay they have
        # had. The stay screen shows one admission's; the record is the child's
        # and a transfusion six months ago is exactly what a doctor seeing them
        # again needs to find. Read only where the clinic has a ward at all.
        blood_history=_blood_history(patient.id),
        # GAHAR PCC.07 — what was explained to this family, how, and whether
        # they understood. Read once: the checklist, the rows and the «ticked
        # but never taught» finding all come off the same list, so they cannot
        # describe different files.
        education=_education_rows,
        education_owed=education_util.owed(patient.id, _education_rows),
        education_ticked=education_util.said_told_but_never_taught(patient.id),
        education_topics=EDUCATION_TOPICS,
        education_methods=EDUCATION_METHODS,
    )


@patients_bp.route("/education")
@module_required(MODULE)
@capability_required("patient_medical")
def education_board():
    """Who in the whole clinic is owed a second go, and who was only ticked.

    **The door the file could not be.** The tab answers PCC.07 for the child
    in front of you, and the two things it surfaces are both errands that
    belong to somebody who is not in the room: a family that did not
    understand, and a tick with no teaching behind it. An errand nobody can
    list is an errand nobody does — which is what happened to four readers in
    this project before `test_every_door_leads_somewhere` was written.

    Read-only. The work is done in the file, and every row links to it.
    """
    from app.utils import education

    return render_template("patients/education_board.html",
                           again=education.needing_a_second_go(),
                           ticked=education.ticked_but_never_taught())


@patients_bp.route("/<int:patient_id>/education", methods=["POST"])
@module_required(MODULE)
def education_record(patient_id):
    """Record one piece of teaching — PCC.07 (د).

    **No capability beyond the file's.** *"Multidisciplinary responsibility of
    patient and family education process"* is element (ب) in as many words:
    the person who shows a mother how to use a spacer is nursing, and the one
    who explains a diagnosis is the doctor. A capability here would have
    picked one of them.
    """
    from app.utils import education

    patient = db.get_or_404(Patient, patient_id)
    try:
        education.record(
            patient, (request.form.get("topic") or "").strip(),
            user=current_user,
            detail=request.form.get("detail"),
            method=(request.form.get("method") or "").strip() or None,
            understood=_tri(request.form.get("understood")),
            interpreter=bool(request.form.get("interpreter")))
    except ValueError:
        db.session.rollback()
        flash(t("education.not_saved"), "error")
        return redirect(url_for("patients.view", patient_id=patient.id)
                        + "#education")
    db.session.commit()
    flash(t("education.saved"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id)
                    + "#education")


def _moment(raw):
    """وقت من الشاشة، أو ``None`` لو ما اتكتبش.

    **واللي بييجي وقت محلي**، لأن اللي بيكتب بيبص في الساعة على الحيطة —
    ومقارنة وقت محلي بوقت مخزّن بـUTC هي الغلطة اللي البرنامج ده دفع
    تمنها أربع مرات في تقارير الفلوس.

    و``None`` مش «دلوقتي»: «ما قالش إمتى اتقال» حاجة، و«اتقال دلوقتي»
    حاجة تانية — واللي بيقرر الفرق ده هو السجل مش الشاشة.
    """
    from app.utils.clock import to_utc

    text = (raw or "").strip()
    if not text:
        return None
    for shape in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            return to_utc(datetime.strptime(text, shape))
        except ValueError:
            continue
    return None


# ------------------------------------------ الأوامر الشفهية `ICD.18` ----
@patients_bp.route("/<int:patient_id>/verbal-order", methods=["POST"])
@module_required(MODULE)
def verbal_order_record(patient_id):
    """أمر شفهي أو تليفوني اتقال واتكتب — (ب).

    **ومفيش صلاحية زيادة على صلاحية الملف.** اللي بيستلم الأمر الشفهي
    غالباً تمريض، والمعيار بيقول *documented by the **receiver*** — يعني
    اللي سمعه هو اللي يكتبه. صلاحية للطبيب بس كانت هتخلّي التمريض تقول
    لطبيب يكتبه، ودي حلقة تانية من نفس مشكلة نقل الكلام.
    """
    from app.utils import verbal_order as vo

    patient = db.get_or_404(Patient, patient_id)
    spoken = _moment(request.form.get("spoken_at"))
    try:
        vo.record(patient, request.form.get("text"),
                  received_by=current_user,
                  channel=(request.form.get("channel") or "spoken").strip(),
                  ordered_by_name=request.form.get("ordered_by_name"),
                  spoken_at=spoken)
    except ValueError:
        db.session.rollback()
        flash(t("verbal.not_saved"), "error")
        return redirect(url_for("patients.view", patient_id=patient.id)
                        + "#verbal")
    db.session.commit()
    flash(t("verbal.saved"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id)
                    + "#verbal")


@patients_bp.route("/verbal-order/<int:order_id>/read-back", methods=["POST"])
@module_required(MODULE)
def verbal_order_read_back(order_id):
    """(ج) اتقرا بصوت عالي واللي قاله سمعه."""
    from app.models import VerbalOrder
    from app.utils import verbal_order as vo

    row = db.get_or_404(VerbalOrder, order_id)
    vo.read_back(row, user=current_user)
    db.session.commit()
    flash(t("verbal.read_back_done"), "success")
    return redirect(url_for("patients.view", patient_id=row.patient_id)
                    + "#verbal")


@patients_bp.route("/verbal-order/<int:order_id>/confirm", methods=["POST"])
@module_required(MODULE)
def verbal_order_confirm(order_id):
    """(د) اللي قال الأمر أكّده — **ولازم يكون غير اللي كتبه**.

    السجل بيرفض، والشاشة بتقول السبب بدل ما تبلع الضغطة: اللي بيدوس
    لازم يعرف إن التأكيد ما اتكتبش.
    """
    from app.models import VerbalOrder
    from app.utils import verbal_order as vo

    row = db.get_or_404(VerbalOrder, order_id)
    try:
        vo.confirm(row, current_user)
    except ValueError:
        db.session.rollback()
        flash(t("verbal.receiver_cannot_confirm"), "error")
        return redirect(url_for("patients.view", patient_id=row.patient_id)
                        + "#verbal")
    db.session.commit()
    flash(t("verbal.confirmed_done"), "success")
    return redirect(url_for("patients.view", patient_id=row.patient_id)
                    + "#verbal")


# ------------------------------------------ الرفض المستنير `PCC.10` ----
@patients_bp.route("/<int:patient_id>/refusal", methods=["POST"])
@module_required(MODULE)
def refusal_record(patient_id):
    """استمارة رفض مستنير — الأربعة (أ)–(د).

    **مش بترفض لو ناقصة.** اللي واقف قدام أهل ماشيين مش هيملا أربع خانات
    الأول، ورفض اتسجّل ناقص أحسن من رفض ما اتسجّلش — والشاشة بتقول
    ناقص إيه باسمه بعد كده.
    """
    from app.models import Admission, EmergencyVisit
    from app.utils import refusal as no
    from app.utils.against_advice import is_doctor

    # A clinical record, written by the clinical staff — not the desk.
    if not (current_user.is_admin or current_user.can("patient_medical")):
        abort(403)
    patient = db.get_or_404(Patient, patient_id)
    # The episode it belongs to — so a stay that left against advice stops
    # being listed as having no form the moment one is written for it.
    stay = db.session.get(Admission, request.form.get("admission_id", type=int) or 0)
    attendance = db.session.get(EmergencyVisit, request.form.get("emergency_visit_id", type=int) or 0)
    if stay is not None and stay.patient_id != patient.id:
        stay = None
    if attendance is not None and attendance.patient_id != patient.id:
        attendance = None
    try:
        row = no.record(patient, (request.form.get("kind") or "step").strip(),
                  user=current_user, admission=stay, emergency_visit=attendance,
                  explained_by=current_user if is_doctor(current_user) else None,
                  condition=request.form.get("condition"),
                  consequences=request.form.get("consequences"),
                  refused=request.form.get("refused"),
                  alternatives=request.form.get("alternatives"),
                  guardian_name=request.form.get("guardian_name"),
                  guardian_relation=request.form.get("guardian_relation"))
    except ValueError:
        db.session.rollback()
        flash(t("refusal.not_saved"), "error")
        return redirect(url_for("patients.view", patient_id=patient.id)
                        + "#refusal")
    db.session.flush()
    ActivityLog.record("refusal.create", user_id=current_user.id, entity="refusal",
                       entity_id=row.id, detail=row.kind, ip_address=client_ip())
    db.session.commit()
    flash(t("refusal.saved"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id)
                    + "#refusal")


@patients_bp.route("/refusal/<int:refusal_id>/fill", methods=["POST"])
@module_required(MODULE)
def refusal_fill(refusal_id):
    """البند اللي كان ناقص. الحقل اللي ما اتبعتش ما بيتغيّرش."""
    from app.models import Refusal
    from app.utils import refusal as no

    if not (current_user.is_admin or current_user.can("patient_medical")):
        abort(403)
    row = db.get_or_404(Refusal, refusal_id)
    ActivityLog.record("refusal.fill", user_id=current_user.id, entity="refusal",
                       entity_id=row.id, ip_address=client_ip())
    no.describe(row,
                condition=request.form.get("condition"),
                consequences=request.form.get("consequences"),
                refused=request.form.get("refused"),
                alternatives=request.form.get("alternatives"))
    db.session.commit()
    flash(t("refusal.saved"), "success")
    return redirect(url_for("patients.view", patient_id=row.patient_id)
                    + "#refusal")


# ------------------------- الاستشارة والرأي التاني `ACT.10`/`ACT.09` ----
@patients_bp.route("/<int:patient_id>/opinion", methods=["POST"])
@module_required(MODULE)
def opinion_ask(patient_id):
    """طلب استشارة أو رأي تاني.

    **والسبب مطلوب** — النية بتسمّي «السبب مش مكتوب بوضوح» كشكل فشل
    بالنص، وطلب من غير سبب بيحطّ المستشار في نفس المكان اللي المعيار
    موجود علشان يطلّعه منه.
    """
    from app.utils import opinions

    patient = db.get_or_404(Patient, patient_id)
    try:
        opinions.ask(patient, (request.form.get("kind") or "").strip(),
                     request.form.get("reason"), user=current_user,
                     asked_of=request.form.get("asked_of"),
                     background=request.form.get("background"),
                     urgency=(request.form.get("urgency") or "").strip()
                     or None)
    except ValueError:
        db.session.rollback()
        flash(t("opinions.not_saved"), "error")
        return redirect(url_for("patients.view", patient_id=patient.id)
                        + "#opinions")
    db.session.commit()
    flash(t("opinions.asked"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id)
                    + "#opinions")


@patients_bp.route("/opinion/<int:opinion_id>/answer", methods=["POST"])
@module_required(MODULE)
def opinion_answer(opinion_id):
    """(هـ) الرد — **نص مطلوب**، لأن دليل ٥ بيطلب تبادل شامل."""
    from app.models import Opinion
    from app.utils import opinions

    row = db.get_or_404(Opinion, opinion_id)
    try:
        opinions.answer(row, request.form.get("response"), user=current_user,
                        name=request.form.get("responded_by_name"))
    except ValueError:
        db.session.rollback()
        flash(t("opinions.needs_words"), "error")
        return redirect(url_for("patients.view", patient_id=row.patient_id)
                        + "#opinions")
    db.session.commit()
    flash(t("opinions.answered"), "success")
    return redirect(url_for("patients.view", patient_id=row.patient_id)
                    + "#opinions")


@patients_bp.route("/opinion/<int:opinion_id>/fill", methods=["POST"])
@module_required(MODULE)
def opinion_fill(opinion_id):
    """البند اللي كان ناقص. الحقل اللي ما اتبعتش ما بيتغيّرش."""
    from app.models import Opinion
    from app.utils import opinions

    row = db.get_or_404(Opinion, opinion_id)
    try:
        opinions.describe(row,
                          background=request.form.get("background"),
                          asked_of=request.form.get("asked_of"),
                          alternative=request.form.get("alternative"),
                          urgency=(request.form.get("urgency") or "").strip()
                          or None)
    except ValueError:
        db.session.rollback()
        flash(t("opinions.not_saved"), "error")
        return redirect(url_for("patients.view", patient_id=row.patient_id)
                        + "#opinions")
    db.session.commit()
    flash(t("opinions.saved"), "success")
    return redirect(url_for("patients.view", patient_id=row.patient_id)
                    + "#opinions")


def _clinic_has_a_device():
    """Whether any device is set up in this clinic.

    ``EXISTS`` and not a catalogue: the tab needs to know *whether*, and a
    clinic with no devices is the common case.

    **Not wrapped in the per-request cache**, although the settings reads
    beside it are. The file asks this once, so a cache around it would be a
    layer a sweep can delete with nothing changing — which is exactly what a
    sweep did. `is_active`, because a clinic that sold the echo is a clinic
    with no echo, and that is the column the devices screen sets.
    """
    from app.models.device import MedicalDevice

    try:
        return MedicalDevice.query.filter(
            MedicalDevice.is_active.is_(True)).first() is not None
    except Exception:                   # noqa: BLE001 — table not ready yet
        return False


def _blood_history(patient_id):
    """This child's blood requests, or nothing when the ward is off.

    The same module guard as ``_stays`` and ``_discharge_summaries``, and for
    the reason the cost test caught the second time: this read touches a table
    a clinic with no beds can never have a row in.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("beds"):
        return []
    from app.utils import blood

    return blood.for_patient(patient_id)


def _plan_state(operation):
    """``none`` · ``short`` · ``planned`` for one case's anaesthesia plan.

    Only the four elements that belong *before* the case count as missing:
    what was given during it and what went wrong are an account of what
    happened, and an empty one beforehand is not a gap. That rule lives on
    `AnaesthesiaPlan.BEFORE`, and this reads it rather than repeating it.
    """
    from app.utils import theatres

    row = theatres.plan_for(operation)
    if row is None:
        return "none"
    return "planned" if row.is_planned else "short"


def _report_state(operation):
    """The operative report's state for one case, or ``None`` with no module.

    A function rather than a dict built in the route: a child with thirty
    operations would have thirty reports read to draw a tab nobody may open,
    and the theatre module being off makes the whole column meaningless.
    """
    from app.utils import operative_report

    return operative_report.state(operation)


def _report_missing(operation):
    """How many written elements of the report are still empty."""
    from app.utils import operative_report

    return len(operative_report.missing(operation))


def _discharge_summaries(patient_id):
    """``{admission_id: summary}`` for this child's stays.

    ACT.15's third item of evidence asks for a copy in the record, and the
    summaries were written, signed and then reachable only from the stay
    screen of a stay that had already ended — which is the same «built and no
    door to it» this file has now been on both sides of.

    **Nothing at all when the ward is off**, the same guard as ``_stays`` two
    functions down. This read joins ``admissions``, so without it every
    outpatient file in a clinic that has no beds pays a query for a table it
    can never have a row in — and the clinic with no ward is most of them.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("beds"):
        return {}
    from app.models.admission import Admission
    from app.models.discharge_summary import DischargeSummary

    rows = (DischargeSummary.query
            .join(Admission, DischargeSummary.admission_id == Admission.id)
            .filter(Admission.patient_id == patient_id).all())
    return {r.admission_id: r for r in rows}


def _operations(patient_id):
    """This child's operations, newest first — or nothing when the module is
    off, in which case the file says nothing about theatres at all."""
    from app.utils.facility import module_enabled

    if not module_enabled("theatres"):
        return []
    from app.models.theatre import Operation

    return (Operation.query.filter(Operation.patient_id == patient_id)
            .order_by(Operation.on_date.desc(), Operation.id.desc()).all())


def _stays(patient_id):
    """This child's stays, newest first — or nothing when the ward is off.

    The same shape and the same guard as ``_operations`` above, and for the
    same reason: a clinic with no ward is a clinic whose report says nothing
    about admissions, rather than one whose report carries an empty heading.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("beds"):
        return []
    from app.utils import beds as ward

    return ward.stays_for(patient_id)


def _ward_context(patient_id):
    """``open_admission``, ``free_beds`` and whether there is a ward at all.

    The third one exists because "no bed is free" was being printed on every
    child's file in a clinic that has **no beds at all** — the module switched
    on, nothing set up behind it, and a sentence in the column of buttons
    saying something nobody asked. ``free_beds()`` returns an empty list for
    both states and they are not the same news: *all the beds are taken* is
    worth a line, *you never made a ward* is not.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("beds"):
        from app.utils import discharge_summary as _summary

        return {"open_admission": None, "stays": [], "free_beds": [],
                "has_beds": False, "summary_state": _summary.state,
                "summary_missing": _summary.missing,
                "inpatient_orders": []}
    from app.models import Bed

    from app.utils import beds as ward
    from app.utils import discharge_summary as _summary

    admission = ward.open_admission(patient_id)
    return {"open_admission": admission,
            # **Every stay, not just the one that is open.** The button above
            # takes somebody to the child who is in a bed *now*; this is the
            # record — and without it a stay that ended was in the program and
            # not in the file. `Admission`'s own docstring quotes the plan it
            # was built to: «ملف الطفل واحد. لو الطفل اتنوّم، التنويم بيظهر في
            # نفس الملف» — and GAHAR IMT.08 asks that the record be *available
            # when needed by a healthcare professional*, which a stay nobody
            # can reach is not.
            "stays": ward.stays_for(patient_id),
            # Whether each finished stay ended with the document ACT.15 asks
            # for. Passed as the functions rather than a precomputed map: the
            # card loops the stays and asking per row keeps the template
            # honest about what it is reading.
            "summary_state": _summary.state,
            "summary_missing": _summary.missing,
            "free_beds": [] if admission else ward.free_beds(),
            "has_beds": Bed.query.filter_by(is_active=True).first() is not None,
            # `MMS.11` (ب) — **مكان واحد في الملف لأوامر الدوا.** الروشتات
            # والأدوية اللي في البيت كانوا في تبويب واحد، وأوامر الإقامة كانت
            # على شاشة الإقامة بس: دكتور بيشوف الطفل في العيادة بعد أسبوع من
            # خروجه ما كانش يعرف من الملف اتدّاله إيه جوّه. فالتبويب بقى
            # المكان الواحد اللي بيتقري منه — **والكتابة لسه في مكانها**:
            # الأمر الداخلي على الإقامة، لأن الممرضة بتدّي منه.
            "inpatient_orders": _inpatient_orders(patient_id)}


def _inpatient_orders(patient_id):
    """كل أمر دوا اتكتب للطفل ده وهو داخل — الشغّال الأول، بعدين الأحدث.

    **استعلام واحد**، والكاتب بيتحمّل معاه: الشاشة بتكتب اسمه جنب كل أمر،
    و`MMS.11` (هـ)(١١) بيطلب *physician's identification* على كل واحد.
    """
    from sqlalchemy.orm import selectinload

    from app.models import MedicationOrder

    rows = (MedicationOrder.query
            .options(selectinload(MedicationOrder.orderer))
            .filter(MedicationOrder.patient_id == patient_id)
            .order_by(MedicationOrder.started_at.desc(),
                      MedicationOrder.id.desc())
            .all())
    # الشغّال فوق: ده اللي حد بيدوّر عليه وهو فاتح الملف.
    return sorted(rows, key=lambda row: row.stopped_at is not None)


@patients_bp.route("/<int:patient_id>/report")
@module_required(MODULE)
def report(patient_id):
    """Generate a comprehensive medical report for the case: demographics,
    problem list, growth, vaccination status, recent visits, current meds — all
    assembled from the record. The doctor can edit any section inline in the
    browser and print it (editing is browser-side; the record isn't changed)."""
    from app.models import Prescription, Visit
    from app.utils.vaccines import patient_plan, plan_summary

    patient = db.get_or_404(Patient, patient_id)

    problems = [p for p in getattr(patient, "problems", [])
                if p.status == "active"]
    visits = (Visit.query.filter_by(patient_id=patient.id)
              .order_by(Visit.visit_date.desc(), Visit.id.desc()).limit(10).all())
    # One read for the record and its percentiles — the report printed raw
    # kilograms beside a flag computed from the same row and never showed the
    # percentile that flag was made of.
    picture = patient.growth_picture
    latest_growth = picture["record"]
    try:
        vac = plan_summary(patient_plan(patient, getattr(g, "lang", "ar")))
    except Exception:  # noqa: BLE001
        vac = None
    latest_rx = (Prescription.query.filter_by(patient_id=patient.id)
                 .order_by(Prescription.rx_date.desc(), Prescription.id.desc()).first())

    return render_template(
        "patients/report.html", patient=patient, problems=problems,
        visits=visits, latest_growth=latest_growth, vac=vac,
        # **The hospital half of the file**, which this report did not have.
        # It called itself comprehensive and carried demographics, problems,
        # growth, vaccinations, visits and drugs — a complete account of a
        # child who has never been admitted, and a misleading one about a
        # child who has. GAHAR IMT.08 asks that the record be available when
        # a healthcare professional needs it, and this sheet is the form it
        # most often leaves the building in.
        #
        # **Not truncated, unlike the visits above.** Ten recent visits is a
        # reasonable sample of an outpatient history and is labelled as one;
        # ten of fourteen operations is a surgical history that reads
        # complete and is not.
        stays=_stays(patient.id), operations=_operations(patient.id),
        latest_rx=latest_rx, growth_picture=picture,
        growth_alert=_growth_concern(picture),
        generated_by=current_user, today=local_today(),
    )


@patients_bp.route("/<int:patient_id>/fhir")
@module_required(MODULE)
@capability_required("patient_medical")
def fhir_export(patient_id):
    """The child's record as a FHIR R4 file, to hand to whoever asked.

    Two shapes of the same record: the whole of it (``?format=full``, the
    default) or the International Patient Summary (``?format=ips``) — the
    short document a hospital meeting the child for the first time reads.

    A download and nothing else: no port is opened and nothing is sent. The
    same people who may read the whole clinical file may take it away, and
    every time they do the audit log says who, whose record, and which shape.
    """
    from app.models import ActivityLog
    from app.utils import fhir_export as fhir

    patient = db.get_or_404(Patient, patient_id)
    lang = getattr(g, "lang", "ar")
    shape = "ips" if request.args.get("format") == "ips" else "full"
    if shape == "ips":
        from app.utils.fhir_ips import ips_for

        bundle = ips_for(patient, author=current_user, lang=lang)
    else:
        bundle = fhir.bundle_for(patient, lang)
    ActivityLog.record("patient.fhir_export", user_id=current_user.id,
                       entity="patient", entity_id=patient.id,
                       detail=f"{shape}: {len(bundle['entry'])} resources",
                       ip_address=client_ip())
    db.session.commit()
    name = "".join(ch for ch in (patient.patient_number or str(patient.id))
                   if ch.isalnum() or ch in "-_") or str(patient.id)
    suffix = "ips" if shape == "ips" else "fhir"
    return Response(
        fhir.dumps(bundle), mimetype=fhir.MEDIA_TYPE,
        headers={"Content-Disposition":
                 f'attachment; filename="{name}-{suffix}.json"',
                 "Cache-Control": "no-store"})


def _growth_concern(picture):
    """The reading worth flagging at the top of the file, from rows already read.

    This used to do its own query and its own arithmetic over the same record
    the page had just summarised — two answers to one question on one screen.
    It now takes the picture, so the banner and the growth tab are the same
    numbers by construction rather than by luck. A premature child is scored
    at their corrected age inside `summarise`, which is where that belongs.
    """
    from app.utils.growth import concern

    return concern((picture or {}).get("rows"), (picture or {}).get("record"))


# ---------------------------------------------------------------- edit -----
@patients_bp.route("/<int:patient_id>/wristband")
@module_required(MODULE)
def wristband(patient_id):
    """The child's wristband to print — two identifiers, a barcode, and for
    a newborn the mother's name and the time of birth (GAHAR ACT.03)."""
    from app.utils.barcode39 import svg
    from app.utils.patients import wristband as band

    patient = db.get_or_404(Patient, patient_id)
    return render_template("patients/wristband.html", band=band(patient),
                           bars=svg(patient.patient_number, height=36))


@patients_bp.route("/provisional")
@module_required(MODULE)
def provisional():
    """Files opened before the child was identified, or with a birth date
    worked out from an estimated age — the desk's list to complete
    (GAHAR ACT.03 و)."""
    from app.utils.patients import provisional_files

    return render_template("patients/provisional.html", rows=provisional_files())


@patients_bp.route("/<int:patient_id>/edit", methods=["GET", "POST"])
@module_required(MODULE)
def edit(patient_id):
    patient = db.get_or_404(Patient, patient_id)
    families = Family.query.order_by(Family.family_name).all()

    if request.method == "POST":
        was_born = patient.date_of_birth
        form = _read_patient_form()
        error = _validate_patient(form, existing=patient)
        if error:
            flash(error, "danger")
            return render_template(
                "patients/form.html", **_patient_chips(),
                patient=patient, form=form, families=families,
                genders=GENDERS, blood_types=BLOOD_TYPES,
                suggested_number=form.get("patient_number"),
            )

        patient.patient_number = form["patient_number"]
        patient.reference_number = form["reference_number"] or None
        patient.family_id = _resolve_family(form)
        patient.full_name = form["full_name"]
        patient.full_name_en = form["full_name_en"]
        patient.date_of_birth = form["date_of_birth"]
        patient.gender = form["gender"]
        patient.national_id = form["national_id"]
        patient.own_phone = form["own_phone"] or None
        patient.blood_type = form["blood_type"]
        patient.birth_weight_kg = form["birth_weight_kg"]
        patient.gestation_weeks = form["gestation_weeks"]
        patient.gestation_days = form["gestation_days"]
        patient.birth_time = form["birth_time"]
        patient.baseline_spo2 = form["baseline_spo2"]
        patient.allergies = form["allergies"]
        patient.chronic_diseases = form["chronic_diseases"]
        patient.notes = form["notes"]
        patient.is_active = form["is_active"]
        # A file opened before the child was identified (ACT.03 و): the desk
        # says, in so many words, that it now knows who this is; and a birth
        # date typed over the estimated one is no longer an estimate.
        if patient.identity_provisional and request.form.get("identity_confirmed") == "1":
            patient.identity_provisional = None
        if patient.dob_estimated and (request.form.get("dob_confirmed") == "1"
                                      or (was_born and was_born != patient.date_of_birth)):
            patient.dob_estimated = None

        new_photo = save_patient_photo(request.files.get("photo"), _upload_dir())
        if new_photo:
            delete_patient_photo(patient.photo, _upload_dir())
            patient.photo = new_photo

        ActivityLog.record(
            "patient.update", user_id=current_user.id, entity="patient",
            entity_id=patient.id, detail=patient.patient_number,
            ip_address=client_ip(),
        )
        db.session.commit()
        flash(t("patients.updated"), "success")
        return redirect(url_for("patients.view", patient_id=patient.id))

    form = {
        "patient_number": patient.patient_number,
        "reference_number": patient.reference_number or "",
        "family_id": patient.family_id,
        "full_name": patient.full_name,
        "full_name_en": patient.full_name_en or "",
        "date_of_birth": patient.date_of_birth.isoformat() if patient.date_of_birth else "",
        "gender": patient.gender,
        "national_id": patient.national_id or "",
        "own_phone": patient.own_phone or "",
        "blood_type": patient.blood_type or "",
        "birth_weight_kg": patient.birth_weight_kg if patient.birth_weight_kg is not None else "",
        "gestation_weeks": patient.gestation_weeks if patient.gestation_weeks is not None else "",
        "gestation_days": patient.gestation_days if patient.gestation_days is not None else "",
        # `HH:MM` — what an <input type="time"> round-trips. Blank when
        # nobody recorded it, so re-saving an edit form does not invent one.
        "birth_time": (patient.birth_time.strftime("%H:%M")
                       if patient.birth_time else ""),
        "baseline_spo2": (patient.baseline_spo2
                          if patient.baseline_spo2 is not None else ""),
        "allergies": patient.allergies or "",
        "chronic_diseases": patient.chronic_diseases or "",
        "notes": patient.notes or "",
        "is_active": patient.is_active,
    }
    return render_template(
        "patients/form.html", **_patient_chips(),
        patient=patient, form=form, families=families,
        genders=GENDERS, blood_types=BLOOD_TYPES,
        suggested_number=patient.patient_number,
    )


# -------------------------------------------------------------- delete -----
@patients_bp.route("/<int:patient_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete(patient_id):
    patient = db.get_or_404(Patient, patient_id)
    number = patient.patient_number
    # The photo stays with the file's copy in the record trail (أ-٥ (٥)).
    db.session.delete(patient)
    ActivityLog.record(
        "patient.delete", user_id=current_user.id, entity="patient",
        entity_id=patient_id, detail=number, ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("patients.deleted"), "info")
    return redirect(url_for("patients.index"))


# ----------------------------------------------- membership / coverage -----
@patients_bp.route("/<int:patient_id>/coverage/new", methods=["POST"])
@module_required(MODULE)
def add_coverage(patient_id):
    from datetime import datetime as _dt

    from app.models import PatientCoverage, PayerEntity

    patient = db.get_or_404(Patient, patient_id)
    payer = db.session.get(PayerEntity, request.form.get("payer_id", type=int))
    if payer is None:
        flash(t("coverage.need_payer"), "danger")
        return redirect(url_for("patients.view", patient_id=patient.id) + "#coverage")

    def _exp():
        raw = (request.form.get("expiry_date") or "").strip()
        try:
            return _dt.strptime(raw, "%Y-%m-%d").date() if raw else None
        except ValueError:
            return None

    from app.utils import coverage_card

    details = coverage_card.details_from(request.form)
    expiry = _exp()
    targets = [patient]
    # Optionally apply the same entity to siblings (each keeps its own card).
    if request.form.get("apply_siblings"):
        targets += patient.siblings

    for tgt in targets:
        # Per-patient card details only for the main patient; siblings share
        # the entity but get their own (blank) card to fill later.
        mine = tgt.id == patient.id
        row = PatientCoverage(patient_id=tgt.id, payer_id=payer.id,
                              expiry_date=expiry, is_active=True)
        if mine:
            for key in ("membership_number", "issue_date", "plan_name", "policy_number",
                        "group_name", "holder_name", "holder_relation"):
                setattr(row, key, details[key])
            try:
                coverage_card.save_pictures(row, request.files)
            except coverage_card.CardError as exc:
                db.session.rollback()
                flash(t("card.err_" + str(exc)), "danger")
                return redirect(url_for("patients.view", patient_id=patient.id) + "#coverage")
        db.session.add(row)
    db.session.commit()
    flash(t("coverage.added"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#coverage")


def _safe_next(raw):
    """A «back to» address kept only when it is a page of this program
    (``utils/safe_redirect``)."""
    from app.utils.safe_redirect import same_site_path

    return same_site_path(raw)


@patients_bp.route("/coverage/<int:coverage_id>/renew", methods=["POST"])
@module_required(MODULE)
def renew_coverage(coverage_id):
    """A renewed card: new dates and the new card's picture (CONTRACTS_PLAN.md
    ع-١). The old card stays, switched off. Back to the cashier when the
    renewal was asked for from there."""
    from app.models import PatientCoverage
    from app.utils import coverage_card

    cov = db.get_or_404(PatientCoverage, coverage_id)
    back = _safe_next(request.form.get("next"))
    try:
        new = coverage_card.renew(cov, request.form, request.files, current_user)
    except coverage_card.CardError as exc:
        db.session.rollback()
        flash(t("card.err_" + str(exc)), "danger")
        return redirect(url_for("patients.view", patient_id=cov.patient_id, renew=cov.id,
                                next=back or None) + "#coverage")
    db.session.commit()
    flash(t("card.renewed", date=new.expiry_date.isoformat()), "success")
    done = getattr(new, "converted", None) or {}
    if done.get("converted"):
        from app.utils.money import format_money

        total = round(sum(amount for _inv, amount in done["converted"]), 2)
        flash(t("card.converted", n=len(done["converted"]), amount=format_money(total)), "success")
    if done.get("kept"):
        flash(t("card.kept", n=len(done["kept"])), "warning")
    return redirect(back or url_for("patients.view", patient_id=cov.patient_id) + "#coverage")


@patients_bp.route("/coverage/expiring")
@module_required(MODULE)
def expiring_cards():
    """The cards running out soon, or run out this month and not renewed —
    the list reception calls the families from."""
    from app.utils import coverage_card

    within = request.args.get("days", type=int) or coverage_card.SOON_DAYS
    within = within if within in (7, 14, 30, 60) else coverage_card.SOON_DAYS
    rows = coverage_card.expiring(within)
    waiting = coverage_card.all_waiting()
    db.session.commit()             # bills whose wait ran out are now cash
    return render_template("patients/expiring_cards.html", rows=rows, within=within,
                           waiting=waiting, wait_days=coverage_card.wait_days(),
                           reminded=coverage_card.last_reminded(
                               [r["patient"].id for r in rows]))


@patients_bp.route("/coverage/<int:coverage_id>/remind", methods=["POST"])
@module_required(MODULE)
def remind_card(coverage_id):
    """Send this family the card reminder — the template the clinic wrote,
    by WhatsApp or SMS as it set them (CONTRACTS_PLAN.md ع-١)."""
    from app.models import PatientCoverage
    from app.utils import coverage_card

    card = db.get_or_404(PatientCoverage, coverage_id)
    back = url_for("patients.expiring_cards",
                   days=request.form.get("days", type=int) or None)
    if not card.patient or not card.patient.contact_phone:
        flash(t("occasions.no_phone"), "warning")
        return redirect(back)
    log = coverage_card.remind(card, user=current_user, lang=getattr(g, "lang", "ar"))
    ActivityLog.record("card.remind", user_id=current_user.id, entity="patient",
                       entity_id=card.patient_id, detail=log.status,
                       ip_address=client_ip())
    db.session.commit()
    return render_template("messages/sent.html", log=log, appt=None, back_url=back)


@patients_bp.route("/coverage/expiring/remind-all", methods=["POST"])
@module_required(MODULE)
def remind_all_cards():
    """Remind every family on the list with a number that was not reminded in
    the last week. A button a person presses — never sent by itself."""
    from app.utils import coverage_card

    within = request.form.get("days", type=int) or coverage_card.SOON_DAYS
    within = within if within in (7, 14, 30, 60) else coverage_card.SOON_DAYS
    logs = coverage_card.remind_all(coverage_card.expiring(within), user=current_user,
                                    lang=getattr(g, "lang", "ar"))
    if not logs:
        flash(t("card.remind_none"), "info")
        return redirect(url_for("patients.expiring_cards", days=within))
    ActivityLog.record("card.remind_all", user_id=current_user.id,
                       detail=str(len(logs)), ip_address=client_ip())
    db.session.commit()
    flash(t("card.remind_sent", n=len(logs)), "success")
    return redirect(url_for("messages.index"))


@patients_bp.route("/coverage/<int:coverage_id>/claim-details", methods=["POST"])
@module_required(MODULE)
def coverage_claim_details(coverage_id):
    """«Policy/Group no» and «Group/Company name» — what a claim form asks
    that the card does not carry. Written on the card as it is: neither
    changes what the payer covers, so nothing is renewed."""
    from app.models import ActivityLog, PatientCoverage

    cov = db.get_or_404(PatientCoverage, coverage_id)
    cov.policy_number = (request.form.get("policy_number") or "").strip()[:60] or None
    cov.group_name = (request.form.get("group_name") or "").strip()[:120] or None
    ActivityLog.record("coverage.claim_details", user_id=current_user.id,
                       entity="patient_coverage", entity_id=cov.id)
    db.session.commit()
    flash(t("common.saved"), "success")
    back = _safe_next(request.form.get("next"))
    return redirect(back or url_for("patients.view", patient_id=cov.patient_id) + "#coverage")


@patients_bp.route("/coverage/<int:coverage_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_coverage(coverage_id):
    from app.models import PatientCoverage

    cov = db.get_or_404(PatientCoverage, coverage_id)
    pid = cov.patient_id
    db.session.delete(cov)
    db.session.commit()
    flash(t("coverage.removed"), "info")
    return redirect(url_for("patients.view", patient_id=pid) + "#coverage")


# ------------------------------------------------------ parents (family) ---
def _family_numbers(family):
    """The family's numbers before a parent is changed — so the pages
    outside can be sealed again for the numbers after it (أ-٤)."""
    if family is None:
        return set()
    from app.utils import parents_pages as _pp

    return {ph for ph, _ in _pp.family_phones(family)}


def _after_numbers(family, before):
    from app.utils import parents_pages as _pp

    try:
        _pp.numbers_changed(family, before, current_user)
    except Exception:  # noqa: BLE001 — the parent is saved whatever happens outside
        current_app.logger.exception("parents pages after a number changed")


@patients_bp.route("/<int:patient_id>/parents/new", methods=["POST"])
@module_required(MODULE)
def add_parent(patient_id):
    patient = db.get_or_404(Patient, patient_id)

    # Ensure the patient has a family to attach the parent to.
    if patient.family_id is None:
        family = Family(family_name=patient.full_name)
        db.session.add(family)
        db.session.flush()
        patient.family_id = family.id

    relation = (request.form.get("relation") or "father").strip()
    full_name = (request.form.get("full_name") or "").strip()
    category = (request.form.get("client_category") or "normal").strip()

    if not full_name:
        flash(t("common.required") + ": " + t("patients.parent_name"), "danger")
        return redirect(url_for("patients.view", patient_id=patient.id))

    parent = Parent(
        family_id=patient.family_id,
        relation=relation if Parent.valid_relation(relation) else "father",
        full_name=full_name,
        full_name_en=(request.form.get("full_name_en") or "").strip(),
        national_id=(request.form.get("national_id") or "").strip(),
        phone=(request.form.get("phone") or "").strip(),
        phone_alt=(request.form.get("phone_alt") or "").strip(),
        email=(request.form.get("email") or "").strip(),
        occupation=(request.form.get("occupation") or "").strip(),
        nationality=(request.form.get("nationality") or "").strip(),
        address=(request.form.get("address") or "").strip(),
        client_category=category if Parent.valid_category(category) else "normal",
        is_primary_contact=bool(request.form.get("is_primary_contact")),
    )
    before = _family_numbers(patient.family)
    db.session.add(parent)
    ActivityLog.record(
        "parent.create", user_id=current_user.id, entity="parent",
        entity_id=patient.family_id, detail=full_name, ip_address=client_ip(),
    )
    db.session.commit()
    _after_numbers(patient.family, before)
    flash(t("patients.parent_added"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#family")


@patients_bp.route("/parents/<int:parent_id>/edit", methods=["POST"])
@module_required(MODULE)
def edit_parent(parent_id):
    parent = db.get_or_404(Parent, parent_id)
    patient_id = request.form.get("patient_id", type=int)

    full_name = (request.form.get("full_name") or "").strip()
    if not full_name:
        flash(t("common.required") + ": " + t("patients.parent_name"), "danger")
        return redirect(url_for("patients.view", patient_id=patient_id) + "#family")
    before = _family_numbers(parent.family)

    relation = (request.form.get("relation") or parent.relation).strip()
    category = (request.form.get("client_category") or parent.client_category).strip()
    parent.relation = relation if Parent.valid_relation(relation) else parent.relation
    parent.full_name = full_name
    parent.full_name_en = (request.form.get("full_name_en") or "").strip()
    parent.national_id = (request.form.get("national_id") or "").strip()
    parent.phone = (request.form.get("phone") or "").strip()
    parent.phone_alt = (request.form.get("phone_alt") or "").strip()
    parent.email = (request.form.get("email") or "").strip()
    parent.occupation = (request.form.get("occupation") or "").strip()
    parent.nationality = (request.form.get("nationality") or "").strip()
    parent.address = (request.form.get("address") or "").strip()
    parent.client_category = category if Parent.valid_category(category) else parent.client_category
    parent.is_primary_contact = bool(request.form.get("is_primary_contact"))

    ActivityLog.record(
        "parent.update", user_id=current_user.id, entity="parent",
        entity_id=parent.id, detail=full_name, ip_address=client_ip(),
    )
    db.session.commit()
    _after_numbers(parent.family, before)
    flash(t("patients.parent_updated"), "success")
    return redirect(url_for("patients.view", patient_id=patient_id) + "#family")


@patients_bp.route("/parents/<int:parent_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_parent(parent_id):
    parent = db.get_or_404(Parent, parent_id)
    patient_id = request.form.get("patient_id", type=int)
    family = parent.family
    before = _family_numbers(family)
    db.session.delete(parent)
    db.session.commit()
    if family is not None:
        db.session.refresh(family)
    _after_numbers(family, before)
    flash(t("patients.parent_removed"), "info")
    if patient_id:
        return redirect(url_for("patients.view", patient_id=patient_id) + "#family")
    return redirect(url_for("patients.index"))


# ------------------------------------------------------- plan of care -------
# GAHAR ICD.15. Four addresses because the plan is written in four different
# moments by four different people: a plan is opened, needs are identified as
# they are found, progress is reviewed at the bedside, and the responsible
# physician signs. One form holding all of it would have asked whoever opened
# the plan to know things nobody knows yet.
#
# **No capability of its own beyond the file's.** Writing a plan is what a
# consultation is, and element (أ) says *all relevant disciplines* — nursing
# included. The one act narrowed to a person is the signature, which is
# element (أ)'s whole point.
@patients_bp.route("/care-plans")
@module_required(MODULE)
@capability_required("patient_medical")
def care_plan_goals():
    """Every care-plan goal whose date has passed with the goal still open.

    **The door `care_plan.overdue_everywhere` did not have.** ICD.15 (هـ) asks
    for *"desired outcomes **with timeframes**"*, and a timeframe nothing ever
    looks at is a date in a box — so the reader was written, tested, and
    reachable from nothing. The file shows one child's; this is the clinic's.

    Read-only. The work is done on the plan, and every row links to it.
    """
    from app.utils import care_plan as care_planning

    return render_template("patients/care_plan_goals.html",
                           goals=care_planning.overdue_everywhere())


def _care_plan_back(patient_id):
    return url_for("patients.view", patient_id=patient_id) + "#care_plan"


@patients_bp.route("/<int:patient_id>/care-plan", methods=["POST"])
@module_required(MODULE)
def care_plan_start(patient_id):
    """Open a plan, and save the cover — elements (ج) and (د).

    One address for both because pressing «ابدأ خطة» on a child who already
    has one is a save, not a second plan. `care_plan.start` returns the
    existing plan rather than creating another; see its docstring.
    """
    from app.utils import care_plan as care_planning

    patient = db.get_or_404(Patient, patient_id)
    plan = care_planning.start(patient, user=current_user)
    db.session.flush()
    care_planning.describe(
        plan,
        family_involved=_tri(request.form.get("family_involved")),
        family_note=request.form.get("family_note"),
        guideline=request.form.get("guideline"),
        preferences=request.form.get("preferences"))
    db.session.commit()
    flash(t("care_plan.saved"), "success")
    return redirect(_care_plan_back(patient.id))


@patients_bp.route("/<int:patient_id>/care-plan/goal", methods=["POST"])
@module_required(MODULE)
def care_plan_goal(patient_id):
    """Element (هـ) — one identified need, with its own timeframe."""
    from app.utils import care_plan as care_planning

    patient = db.get_or_404(Patient, patient_id)
    plan = care_planning.current(patient.id)
    if plan is None:
        plan = care_planning.start(patient, user=current_user)
        db.session.flush()
    try:
        care_planning.add_goal(
            plan, request.form.get("need"),
            intervention=request.form.get("intervention"),
            outcome=request.form.get("outcome"),
            by_when=_parse_date("by_when"))
    except ValueError:
        db.session.rollback()
        # Refused out loud. A goal that saved nothing would leave a doctor
        # believing the plan carries a need it does not — and element (ز) then
        # monitors an outcome that was never written.
        flash(t("care_plan.needs_a_need"), "error")
        return redirect(_care_plan_back(patient.id))
    db.session.commit()
    flash(t("care_plan.goal_added"), "success")
    return redirect(_care_plan_back(patient.id))


@patients_bp.route("/care-plan/goal/<int:goal_id>/progress", methods=["POST"])
@module_required(MODULE)
def care_plan_progress(goal_id):
    """Element (ز) — how this goal is going."""
    from app.models.care_plan import CarePlanGoal
    from app.utils import care_plan as care_planning

    goal = db.get_or_404(CarePlanGoal, goal_id)
    try:
        care_planning.record_progress(
            goal, (request.form.get("progress") or "").strip(),
            user=current_user, note=request.form.get("progress_note"))
    except ValueError:
        db.session.rollback()
        flash(t("care_plan.bad_progress"), "error")
        return redirect(_care_plan_back(goal.plan.patient_id))
    db.session.commit()
    flash(t("care_plan.progress_saved"), "success")
    return redirect(_care_plan_back(goal.plan.patient_id))


@patients_bp.route("/<int:patient_id>/care-plan/sign", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def care_plan_sign(patient_id):
    """Element (أ) — the most responsible physician puts their name to it.

    **The one act here that is narrowed**, because the element is a claim
    about a named clinician supervising the plan. A signature from an account
    that does not carry the clinical record would be a name against a claim it
    cannot make — the same argument the operative report's signature settled.
    """
    from app.utils import care_plan as care_planning

    patient = db.get_or_404(Patient, patient_id)
    plan = care_planning.current(patient.id)
    if care_planning.sign(plan, user=current_user) is None:
        # A signature under a plan with no goals would read as complete while
        # element (هـ) — the body of the thing — is missing.
        flash(t("care_plan.cannot_sign_empty"), "error")
        return redirect(_care_plan_back(patient.id))
    db.session.commit()
    flash(t("care_plan.signed"), "success")
    return redirect(_care_plan_back(patient.id))


def _tri(raw):
    """``"yes"``/``"no"`` as a boolean, everything else as ``None``.

    The third state is element (ج)'s: evidence 3 has a surveyor *interview the
    family* about their involvement, so a blank box standing for "no" would be
    the program telling a hospital it had done something the family will say
    it did not.
    """
    said = (raw or "").strip().lower()
    if said == "yes":
        return True
    if said == "no":
        return False
    return None


# ------------------------------------------------------ problem list -------
def _parse_date(name):
    raw = (request.form.get(name) or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _icd_version(raw):
    """One of the classifications this program knows, or None."""
    from app.utils.icd import VERSIONS

    value = (raw or "").strip()
    return value if value in VERSIONS else None


@patients_bp.route("/<int:patient_id>/problems", methods=["POST"])
@module_required(MODULE)
def add_problem(patient_id):
    patient = db.get_or_404(Patient, patient_id)

    # Where to go back to. A problem added from the patient file belongs back
    # on the patient file; one added from a consultation belongs back in the
    # consultation, because the doctor is mid-visit and the child is in the
    # room. Sent as a visit id and never as a URL: the id is checked against
    # this patient's own visits, so the form cannot name an address.
    from app.models import Visit

    back = url_for("patients.view", patient_id=patient.id) + "#problems"
    from_visit = request.form.get("visit_id", type=int)
    if from_visit:
        visit = db.session.get(Visit, from_visit)
        if visit is not None and visit.patient_id == patient.id:
            back = url_for("visits.record", visit_id=visit.id) + "#dx"

    title = (request.form.get("title") or "").strip()
    title_en = (request.form.get("title_en") or "").strip()

    # A chip on the specialty panel sends `panel:code` and nothing else — one
    # button carries one value. The two names come from the panel file, which
    # is where the specialty's own wording lives; a browser that posted them
    # could post anything, and this is a line on a child's problem list.
    chip = (request.form.get("condition") or "").strip()
    if chip and not title:
        from app.utils import panels

        panel_key, _, code = chip.partition(":")
        for cond in panels.conditions_for(panel_key, "ar"):
            if cond["code"] == code:
                title = cond["label_ar"]
                title_en = cond["label_en"]
                break

    if not title:
        flash(t("common.required") + ": " + t("problems.title"), "danger")
        return redirect(back)
    db.session.add(PatientProblem(
        patient_id=patient.id, title=title,
        title_en=title_en or None,
        icd_code=(request.form.get("icd_code") or "").strip() or None,
        # Checked against the versions the program knows rather than trusted:
        # the picker fills it, but the code box beside it can be typed by
        # hand, and a version nobody recognises is worse than none.
        icd_version=_icd_version(request.form.get("icd_version")),
        onset_date=_parse_date("onset_date"),
        notes=(request.form.get("notes") or "").strip() or None,
    ))
    ActivityLog.record("problem.add", user_id=current_user.id, entity="patient",
                       entity_id=patient.id, detail=title, ip_address=client_ip())
    db.session.commit()
    flash(t("problems.added"), "success")
    return redirect(back)


@patients_bp.route("/problems/<int:problem_id>/toggle", methods=["POST"])
@module_required(MODULE)
def toggle_problem(problem_id):
    prob = db.get_or_404(PatientProblem, problem_id)
    if prob.status == "active":
        prob.status = "resolved"
        prob.resolved_date = local_today()
    else:
        prob.status = "active"
        prob.resolved_date = None
    db.session.commit()
    flash(t("problems.updated"), "success")
    return redirect(url_for("patients.view", patient_id=prob.patient_id) + "#problems")


@patients_bp.route("/problems/<int:problem_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_problem(problem_id):
    prob = db.get_or_404(PatientProblem, problem_id)
    pid = prob.patient_id
    db.session.delete(prob)
    db.session.commit()
    flash(t("problems.deleted"), "info")
    return redirect(url_for("patients.view", patient_id=pid) + "#problems")


# --------------------------------------------------------- consent ---------
@patients_bp.route("/<int:patient_id>/consents", methods=["POST"])
@module_required(MODULE)
def add_consent(patient_id):
    patient = db.get_or_404(Patient, patient_id)
    guardian = (request.form.get("guardian_name") or "").strip()
    ctype = (request.form.get("consent_type") or "general").strip()
    if not guardian:
        flash(t("common.required") + ": " + t("consent.guardian_name"), "danger")
        return redirect(url_for("patients.view", patient_id=patient.id) + "#consent")
    # Through the one writer, not a second hand-built row: this screen and the
    # visit room were both creating consents, and only one of them would have
    # got the per-kind wording — leaving whichever was used that day to decide
    # what a guardian appears to have agreed to.
    from app.utils.consent import record as record_consent

    record_consent(
        patient, ctype, guardian,
        relation=(request.form.get("guardian_relation") or "").strip() or None,
        id_no=(request.form.get("guardian_id_no") or "").strip() or None,
        statement=(request.form.get("statement") or "").strip() or None,
        notes=(request.form.get("notes") or "").strip() or None,
        user_id=current_user.id,
        on_date=_parse_date("signed_date") or local_today(),
    )
    ActivityLog.record("consent.add", user_id=current_user.id, entity="patient",
                       entity_id=patient.id, detail=ctype, ip_address=client_ip())
    db.session.commit()
    flash(t("consent.added"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#consent")


@patients_bp.route("/consents/<int:consent_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_consent(consent_id):
    """Remove a consent entirely. Admin only, and it is not the ordinary path.

    Withdrawing is what a guardian does and what :func:`withdraw_consent`
    records. This is for the other thing: a consent written on the wrong
    child, which is not a fact about anybody and must not sit in their file
    being true. Anyone who can edit a patient could do this before, which
    meant the difference between the two was a button label.
    """
    if not current_user.is_admin:
        abort(403)
    c = db.get_or_404(Consent, consent_id)
    pid = c.patient_id
    ActivityLog.record("consent.delete", user_id=current_user.id,
                       entity="patient", entity_id=pid,
                       ip_address=client_ip())
    db.session.delete(c)
    db.session.commit()
    flash(t("consent.deleted"), "info")
    return redirect(url_for("patients.view", patient_id=pid) + "#consent")


@patients_bp.route("/consents/<int:consent_id>/withdraw", methods=["POST"])
@module_required(MODULE)
def withdraw_consent(consent_id):
    """The guardian has withdrawn it. The row stays; it is marked and dated.

    The statement they signed says they may — *"ولي أن أسحب موافقتي في أي
    وقت"* — and the program could only delete, which is a different thing. The
    consent was given; that remains true. What changed is that it no longer
    stands, and when it stopped standing is exactly the fact somebody will
    need later.

    Reversible for the same reason a referral is: a withdrawal recorded
    against the wrong consent, at a desk, with a queue waiting.
    """
    from app.utils.clock import local_now

    c = db.get_or_404(Consent, consent_id)
    if c.is_withdrawn:
        c.withdrawn_at = None
        c.withdrawn_reason = None
        c.withdrawn_by = None
        action, message = "consent.withdraw_undo", "consent.withdraw_undone"
    else:
        c.withdrawn_at = local_now().replace(tzinfo=None)
        c.withdrawn_reason = (request.form.get("reason") or "").strip() or None
        c.withdrawn_by = current_user.id
        action, message = "consent.withdraw", "consent.withdrawn"
    ActivityLog.record(action, user_id=current_user.id, entity="patient",
                       entity_id=c.patient_id, ip_address=client_ip())
    db.session.commit()
    flash(t(message), "info")
    return redirect(
        url_for("patients.view", patient_id=c.patient_id) + "#consent")


def _consent_kinds():
    from app.utils.consent import kinds_offered

    return kinds_offered()


def _a_signature():
    """The posted signature as ``(stored filename, kind)``, or ``(None, None)``.

    One reader for both signatures on the form — the guardian's and the
    responsible physician's — because they arrive the same two ways and a
    second copy of this is a second place for the sniffing to be forgotten.

    **Neither path trusts what it was sent.** The upload goes through
    `save_document`, which decides the type from the bytes and not the name.
    The drawn one is a base64 image from a canvas, decoded and put through the
    same sniffing: a data URL claiming to be a PNG is a string somebody typed,
    and this writes files into a folder the browser serves.
    """
    import base64
    import binascii
    import os
    import uuid

    from app.utils.uploads import (ALLOWED_DOC_EXTENSIONS, docs_dir,
                                   save_document, sniff_ext)

    drawn = (request.form.get("drawn") or "").strip()
    if not drawn:
        stored = save_document(request.files.get("file"))
        return (stored, "paper") if stored else (None, None)

    # `data:image/png;base64,….` — the header is discarded rather than
    # believed; what the bytes are is decided below.
    payload = drawn.split(",", 1)[-1]
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return None, None
    ext = sniff_ext(raw[:64])
    if ext not in ALLOWED_DOC_EXTENSIONS:
        return None, None
    stored = f"{uuid.uuid4().hex}.{ext}"
    os.makedirs(docs_dir(), exist_ok=True)
    with open(os.path.join(docs_dir(), stored), "wb") as fh:
        fh.write(raw)
    return stored, "drawn"


@patients_bp.route("/consents/<int:consent_id>/signature", methods=["POST"])
@module_required(MODULE)
def consent_signature(consent_id):
    """Attach the evidence: the scanned paper, or a signature drawn on screen.

    Both arrive here because they are the same fact recorded two ways, and a
    file must be able to say which one it holds — see `Consent.signature_kind`.

    **Neither path trusts what it was sent.** The upload goes through
    `save_document`, which decides the type from the bytes and not the name.
    The drawn one is a base64 image from a canvas, and it is decoded and then
    put through the same sniffing: a data URL claiming to be a PNG is a string
    somebody typed, and this writes files into a folder the browser serves.
    """
    from app.utils.clock import local_now

    c = db.get_or_404(Consent, consent_id)
    back = url_for("patients.view", patient_id=c.patient_id) + "#consent"

    stored, kind = _a_signature()
    if stored is None:
        flash(t("visits.att_bad_type"), "warning")
        return redirect(back)

    c.signature_file = stored
    c.signature_kind = kind
    c.signature_at = local_now().replace(tzinfo=None)
    ActivityLog.record(f"consent.signature.{kind}", user_id=current_user.id,
                       entity="patient", entity_id=c.patient_id,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("consent.signature_saved"), "success")
    return redirect(back)


@patients_bp.route("/consents/<int:consent_id>/physician-signature",
                   methods=["POST"])
@module_required(MODULE)
def consent_physician_signature(consent_id):
    """The responsible physician signs the form. GAHAR PCC.08, evidence 3.

    *"The responsible physician obtaining the informed consent signs the form
    with the patient."* — and the signature is the doctor's own, not the
    account that typed the row. `obtained_by` records who filed it; this
    records who explained it and put their name to that.

    **A drawn signature only on the drawn path.** When the consent came back
    on paper, the doctor's name is on the sheet `signature_file` already
    holds: asking for a second image would be storing the same picture twice
    and calling the second one a different fact. So a press with nothing
    attached is a valid answer here — it says «I signed the sheet» — and
    that is what the paper button sends.
    """
    from app.utils import consent as consent_utils

    c = db.get_or_404(Consent, consent_id)
    back = url_for("patients.view", patient_id=c.patient_id) + "#consent"

    if not consent_utils.may_sign(current_user):
        flash(t("consent.physician_only"), "warning")
        return redirect(back)

    # Asked before anything is written to disk: signing twice does not move
    # the date, so a second press would otherwise leave an image on the disk
    # that no row will ever point at.
    if c.physician_signed:
        flash(t("consent.physician_already"), "info")
        return redirect(back)

    drawn_file = None
    if (request.form.get("drawn") or "").strip():
        drawn_file, _kind = _a_signature()
        if drawn_file is None:
            flash(t("visits.att_bad_type"), "warning")
            return redirect(back)

    if consent_utils.sign_as_physician(c, current_user,
                                       drawn_file=drawn_file) is None:
        flash(t("consent.physician_refused"), "warning")
        return redirect(back)
    ActivityLog.record("consent.signature.physician", user_id=current_user.id,
                       entity="patient", entity_id=c.patient_id,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("consent.physician_saved"), "success")
    return redirect(back)


@patients_bp.route("/consents/<int:consent_id>/print")
@module_required(MODULE)
def print_consent(consent_id):
    from app.utils.consent import statement_for

    c = db.get_or_404(Consent, consent_id)
    return render_template("patients/consent_print.html", c=c, patient=c.patient,
                           statement_for=statement_for)


# ----------------------------------------------------------- families ------
@patients_bp.route("/families/search")
@module_required(MODULE)
def family_search():
    """Autocomplete for picking a family by name or number (booking/new patient)."""
    q = (request.args.get("q") or "").strip()
    if len(q) < 1:
        return jsonify({"families": []})
    like = f"%{q}%"
    rows = (
        Family.query.filter(db.or_(
            Family.family_name.ilike(like),
            Family.family_name_en.ilike(like),
            Family.family_number.ilike(like),
        )).order_by(Family.family_name).limit(15).all()
    )
    return jsonify({"families": [
        {"id": f.id, "name": f.display_name(),
         "number": f.family_number or "",
         "count": len(f.patients)} for f in rows
    ]})


@patients_bp.route("/families/<int:family_id>/edit", methods=["POST"])
@module_required(MODULE)
def family_update(family_id):
    """Rename / edit a family's details."""
    family = db.get_or_404(Family, family_id)
    name = (request.form.get("family_name") or "").strip()
    if not name:
        flash(t("common.required") + ": " + t("patients.family_name"), "danger")
    else:
        family.family_name = name
        family.family_name_en = (request.form.get("family_name_en") or "").strip() or None
        family.notes = (request.form.get("notes") or "").strip() or None
        db.session.commit()
        flash(t("patients.family_updated"), "success")
    patient_id = request.form.get("patient_id", type=int)
    if patient_id:
        return redirect(url_for("patients.view", patient_id=patient_id) + "#family")
    return redirect(url_for("patients.index"))


# --------------------------------------------------------------- helpers ---
def _patient_chips():
    """The one-click allergy and chronic-illness lists, for the form.

    Handed to every render of it rather than to one: the create screen and the
    edit screen are the same template, and a helper that reached only the
    first is how a feature ends up existing on half the paths that show it.
    """
    from app.utils import patient_chips

    return {"allergy_chips": patient_chips.chips("allergy"),
            "chronic_chips": patient_chips.chips("chronic")}


def _read_patient_form():
    return {
        "patient_number": (request.form.get("patient_number") or "").strip(),
        "auto_number": bool(request.form.get("auto_number")),
        "reference_number": (request.form.get("reference_number") or "").strip(),
        "full_name": (request.form.get("full_name") or "").strip(),
        "full_name_en": (request.form.get("full_name_en") or "").strip(),
        "date_of_birth_raw": (request.form.get("date_of_birth") or "").strip(),
        "gender": (request.form.get("gender") or "").strip(),
        "national_id": (request.form.get("national_id") or "").strip(),
        "own_phone": (request.form.get("own_phone") or "").strip(),
        "blood_type": (request.form.get("blood_type") or "").strip(),
        # What the child arrived with. Blank stays blank — an unrecorded birth
        # weight is not a zero, and an unrecorded gestation is not "term".
        "birth_weight_kg": (request.form.get("birth_weight_kg") or "").strip(),
        "gestation_weeks": (request.form.get("gestation_weeks") or "").strip(),
        "gestation_days": (request.form.get("gestation_days") or "").strip(),
        "birth_time": (request.form.get("birth_time") or "").strip(),
        "baseline_spo2": (request.form.get("baseline_spo2") or "").strip(),
        "allergies": (request.form.get("allergies") or "").strip(),
        "chronic_diseases": (request.form.get("chronic_diseases") or "").strip(),
        "notes": (request.form.get("notes") or "").strip(),
        "is_active": bool(request.form.get("is_active")),
        # Family selection.
        "family_id": request.form.get("family_id", type=int),
        "new_family_name": (request.form.get("new_family_name") or "").strip(),
    }


def _package_card(patient_id):
    """Every package this family ever bought, newest first — or an empty list.

    Empty for the whole of a clinic that never defined one, which is why the
    card draws nothing rather than an empty box.
    """
    from app.utils import packages as pkgs

    return pkgs.history(patient_id)


def _dental_summary(patient):
    """What this child's mouth needs, in the few lines a file tab can hold.

    ``None`` when the clinic does not do dentistry, so the tab is absent
    rather than empty — an empty tab labelled "teeth" on every paediatric file
    is furniture, and the module is off by default precisely because a
    paediatric clinic is not a dental one.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("dentistry"):
        return None

    from app.models import TreatmentPlan
    from app.models.dental import chart_for, outstanding

    drawn = chart_for(patient.id)
    plans = (TreatmentPlan.query
             .filter(TreatmentPlan.patient_id == patient.id,
                     TreatmentPlan.status.in_(("draft", "accepted")))
             .order_by(TreatmentPlan.id.desc()).all())
    return {"needs": outstanding(drawn), "plans": plans,
            "recorded": sum(1 for slots in drawn.values() if slots)}


def _validate_patient(form, existing):
    """Validate, parse the date, and assign the file number. Returns error str."""
    if not form["full_name"]:
        return t("common.required") + ": " + t("patients.full_name")
    if not Patient.valid_gender(form["gender"]):
        return t("common.required") + ": " + t("patients.gender")

    # Date of birth.
    if not form["date_of_birth_raw"]:
        return t("common.required") + ": " + t("patients.dob")
    try:
        form["date_of_birth"] = datetime.strptime(
            form["date_of_birth_raw"], "%Y-%m-%d"
        ).date()
    except ValueError:
        return t("patients.invalid_date")

    # Birth weight and gestation. Both optional; both refused rather than
    # silently coerced, because a birth weight of 32 is a gestation typed into
    # the wrong box and a chart would plot it without complaint.
    error = _read_birth_facts(form)
    if error:
        return error

    # File number: auto-generate or validate uniqueness of the manual one.
    if form["auto_number"] or not form["patient_number"]:
        if existing is not None:
            form["patient_number"] = existing.patient_number
        else:
            form["patient_number"] = generate_patient_number()
    else:
        dup = Patient.query.filter_by(patient_number=form["patient_number"])
        if existing is not None:
            dup = dup.filter(Patient.id != existing.id)
        if dup.first() is not None:
            return t("patients.number_taken")

    return None


def _read_birth_facts(form, ranges=((0.3, 7.0), (22, 45))):
    """Parse birth weight and gestation into the form, or return an error.

    The bounds are deliberately wide and deliberately present. Wide, because a
    400-gram survivor and a 6-kilo baby are both real and a program that
    refused them would be wrong about a child who exists. Present, because the
    two boxes sit next to each other: "36" typed into the weight box is a
    gestation, and a growth chart would plot it as a six-year-old's weight at
    birth without a murmur.
    """
    (w_lo, w_hi), (g_lo, g_hi) = ranges

    form["birth_weight_kg"] = None if not form.get("birth_weight_kg") else \
        _float_or(form["birth_weight_kg"])
    if form["birth_weight_kg"] is not None and \
            not (w_lo <= form["birth_weight_kg"] <= w_hi):
        return t("patients.birth_weight_range")

    form["gestation_weeks"] = None if not form.get("gestation_weeks") else \
        _int_or(form["gestation_weeks"])
    form["gestation_days"] = None if not form.get("gestation_days") else \
        _int_or(form["gestation_days"])

    if form["gestation_weeks"] is not None and \
            not (g_lo <= form["gestation_weeks"] <= g_hi):
        return t("patients.gestation_range")
    if form["gestation_days"] is not None and not (0 <= form["gestation_days"] <= 6):
        return t("patients.gestation_days_range")
    # Days without weeks is half a gestation and means nothing on its own.
    if form["gestation_weeks"] is None:
        form["gestation_days"] = None
    elif form["gestation_days"] is None:
        form["gestation_days"] = 0

    # The hour of birth. Blank becomes ``None`` and never midnight: the whole
    # point of recording it is that an assumed hour is wrong by up to twelve,
    # and a stored 00:00 is indistinguishable from a baby actually born then.
    # A saturation is a percentage, and one outside what a pulse oximeter can
    # report is a typo rather than a reading. Refused rather than stored,
    # because a baseline of 9 would put "below their usual" on every reading
    # this child ever has.
    raw_baseline = form.get("baseline_spo2") or ""
    if not raw_baseline:
        form["baseline_spo2"] = None
    else:
        form["baseline_spo2"] = _int_or(raw_baseline)
        if form["baseline_spo2"] is None or \
                not (50 <= form["baseline_spo2"] <= 100):
            return t("patients.baseline_spo2_range")

    raw_time = form.get("birth_time") or ""
    if not raw_time:
        form["birth_time"] = None
    else:
        try:
            hours, minutes = raw_time.split(":")[:2]
            form["birth_time"] = dtime(int(hours), int(minutes))
        except (ValueError, TypeError):
            return t("patients.birth_time_bad")
    return None


def _float_or(raw, default=None):
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return default


def _int_or(raw, default=None):
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return default


def _resolve_family(form):
    """Return a family id based on the form: existing, new, or None.

    A typed name is matched against the register before anything is created.
    A clinic found its imported siblings in two families and did the obvious
    thing — opened each child and typed the family name they wanted on both —
    which produced two family records with one name on them and left the
    children as far apart as before. Typing is how somebody says what the
    family is *called*; it should not be how a duplicate gets made.

    Matched on the folded name, like every other Arabic name comparison here:
    "أحمد" and "احمد" are one household, and so are "Mohammed Khafaga" and
    "mohammed khafaga". Folding is about spelling and nothing else — two
    families that wrote different names stay two families.
    """
    typed = form.get("new_family_name")
    if typed:
        from app.utils.history_import import normalise_arabic

        key = normalise_arabic(typed)
        for existing in Family.query.all():
            if normalise_arabic(existing.family_name or "") == key:
                return existing.id
        family = Family(family_name=typed)
        db.session.add(family)
        db.session.flush()
        return family.id
    return form.get("family_id") or None


# ------------------------------------------------------- bulk import -------
MAX_PREVIEW_ROWS = 200

# The one value in the doctor dropdown that is not a user id. Deliberately not
# a number, so it can never be confused with one, and deliberately checked
# against a constant in both places rather than spelt out twice.
CREATE_DOCTOR = "new"


def _backup_first(reason):
    """A copy before a list is imported (SECURITY_PLAN أ-١). False — and a
    message — when it could not be taken, and the import does not run."""
    from app.utils.backups import BackupFirstFailed, backup_before

    try:
        backup_before(reason)
    except BackupFirstFailed:
        flash(t("backups.before_failed"), "danger")
        return False
    return True


def _import_tmp_dir():
    path = os.path.join(current_app.instance_path, "import_tmp")
    os.makedirs(path, exist_ok=True)
    return path


def _analyze_rows(rows):
    """Validate parsed rows without writing anything (for the preview step).

    Returns (preview, valid_count) where preview is a per-row list with the
    resolved values and an ``ok``/``error`` status + reason.
    """
    from app.utils import patient_dedupe

    known = patient_dedupe.index()
    in_file = {}
    preview = []
    valid = 0
    for offset, row in enumerate(rows):
        line = offset + 2  # +1 header, 1-based
        name = (str(row.get("full_name")).strip() if row.get("full_name") else "")
        gender = parse_gender(row.get("gender"))
        dob = parse_date(row.get("date_of_birth"))

        reason = None
        if not name:
            reason = t("import.err_name")
        elif gender is None:
            reason = t("import.err_gender")
        elif dob is None:
            reason = t("import.err_dob")

        # Already in the register, or listed twice in this sheet. Not an
        # error — a second upload is the normal way a clinic adds a few
        # months — but it has to be visible *before* the import runs, or the
        # numbers afterwards are a surprise.
        duplicate = False
        if reason is None:
            duplicate = (patient_dedupe.match(row, dob, known) is not None
                         or patient_dedupe.match(row, dob, in_file) is not None)
            if not duplicate:
                for key in patient_dedupe.row_keys(row, dob):
                    in_file.setdefault(key, line)
                valid += 1
        preview.append({
            "line": line,
            "name": name or "—",
            "name_en": (row.get("full_name_en") or "").strip() or None,
            "gender": gender,
            "dob": dob.isoformat() if dob else (row.get("date_of_birth") or "—"),
            "family": (row.get("family_name") or "").strip() or None,
            "parent": (row.get("parent_name") or "").strip() or None,
            "ok": reason is None and not duplicate,
            "duplicate": duplicate,
            "reason": reason or (t("import.already_here") if duplicate else None),
        })
    return preview, valid


@patients_bp.route("/import", methods=["GET", "POST"])
@module_required(MODULE)
def bulk_import():
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename:
            flash(t("import.no_file"), "danger")
            return redirect(url_for("patients.bulk_import"))
        if not allowed_import_file(file.filename):
            flash(t("import.bad_format"), "danger")
            return redirect(url_for("patients.bulk_import"))

        headers, data_rows, error = read_matrix(file)
        if error == "unreadable":
            flash(t("import.unreadable"), "danger")
            return redirect(url_for("patients.bulk_import"))
        if error or not data_rows:
            flash(t("import.empty"), "warning")
            return redirect(url_for("patients.bulk_import"))

        # Stash the raw sheet (headers + rows) so the mapping step can rebuild
        # records however the user maps the columns. Dates -> ISO for JSON.
        token = uuid.uuid4().hex
        with open(os.path.join(_import_tmp_dir(), f"{token}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"headers": headers, "rows": data_rows, "filename": file.filename},
                      fh, ensure_ascii=False, default=_json_cell)

        return render_template(
            "patients/import_map.html",
            token=token, headers=headers, filename=file.filename,
            fields=import_fields(), required_keys=REQUIRED_KEYS,
            guess=guess_mapping(headers),
            sample=data_rows[:5], total=len(data_rows),
        )

    return render_template("patients/import.html")


def _load_import_tmp(token):
    """Return (path, payload) for a stashed import, or (None, None) if missing."""
    if not token.isalnum():
        return None, None
    tmp_path = os.path.join(_import_tmp_dir(), f"{token}.json")
    if not os.path.isfile(tmp_path):
        return None, None
    with open(tmp_path, encoding="utf-8") as fh:
        return tmp_path, json.load(fh)


@patients_bp.route("/import/map", methods=["POST"])
@module_required(MODULE)
def import_map():
    token = (request.form.get("token") or "").strip()
    tmp_path, payload = _load_import_tmp(token)
    # A freshly-stashed upload is a dict; older canonical payloads are a list.
    if payload is None or not isinstance(payload, dict):
        flash(t("import.session_expired"), "warning")
        return redirect(url_for("patients.bulk_import"))

    headers = payload["headers"]
    data_rows = payload["rows"]

    # Read the user's column choices: each field maps to a column index or "".
    mapping = {}
    for key, _required, _sample in import_fields():
        raw = (request.form.get(f"map_{key}") or "").strip()
        if raw == "":
            continue
        try:
            idx = int(raw)
        except ValueError:
            continue
        if 0 <= idx < len(headers):
            mapping[key] = idx

    missing = [k for k in REQUIRED_KEYS if k not in mapping]
    if missing:
        flash(t("import.map_required"), "danger")
        return render_template(
            "patients/import_map.html",
            token=token, headers=headers, filename=payload.get("filename", ""),
            fields=import_fields(), required_keys=REQUIRED_KEYS,
            guess=mapping or guess_mapping(headers),
            sample=data_rows[:5], total=len(data_rows), missing=missing,
        )

    rows = build_rows(data_rows, mapping)
    # Overwrite the stash with canonical rows for the confirm step.
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, default=_json_cell)

    preview, valid = _analyze_rows(rows)
    return render_template(
        "patients/import_preview.html",
        token=token, preview=preview[:MAX_PREVIEW_ROWS],
        total=len(rows), valid=valid, invalid=len(rows) - valid,
        shown=min(len(rows), MAX_PREVIEW_ROWS),
        filename=payload.get("filename", ""),
    )


def _json_cell(value):
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    return str(value)


@patients_bp.route("/import/confirm", methods=["POST"])
@module_required(MODULE)
def import_confirm():
    token = (request.form.get("token") or "").strip()
    tmp_path, rows = _load_import_tmp(token)
    # The confirm step expects canonical rows (a list) written by import_map.
    if rows is None or not isinstance(rows, list):
        flash(t("import.session_expired"), "warning")
        return redirect(url_for("patients.bulk_import"))
    if not _backup_first("preimport"):
        return redirect(url_for("patients.bulk_import"))

    result = _process_import(rows)
    db.session.commit()
    ActivityLog.record(
        "patient.import", user_id=current_user.id, entity="patient",
        detail=f"created={result['created']} skipped={len(result['errors'])}",
        ip_address=client_ip(),
    )
    db.session.commit()
    try:
        os.remove(tmp_path)
    except OSError:
        pass
    return render_template("patients/import_result.html", result=result)


@patients_bp.route("/import/template")
@module_required(MODULE)
def import_template():
    fmt = (request.args.get("fmt") or "xlsx").lower()
    if fmt == "csv":
        return Response(
            build_template_csv(),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": "attachment; filename=patients_template.csv"
            },
        )
    return send_file(
        build_template_workbook(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="patients_template.xlsx",
    )


def _process_import(rows):
    """Create patients/families/parents from parsed rows.

    Families are de-duplicated by name within the import (and matched against
    existing families) so siblings land in the same family record.
    """
    from app.utils import patient_dedupe
    from app.utils.imports import family_key

    created = 0
    errors = []
    # Re-uploading a sheet used to double the register: every row was written,
    # every time. The index is loaded once and the rows are walked in memory,
    # like the history import — a real sheet is thousands of rows and asking
    # per row is what makes an import look hung.
    known = patient_dedupe.index()
    in_file = {}                 # the same child listed twice in one sheet
    skipped = []
    # Keyed by the *folded* household key rather than the name as typed.
    #
    # Grouping by the raw name is what put one family into three records:
    # Egyptian names run child → father → grandfather → family and a sheet
    # records as many as whoever filled it knew, so "محمود سعيد أحمد" and
    # "محمود سعيد" are the same father written twice — and "أحمد" / "احمد" are
    # one name to every human being and two strings to a computer.
    #
    # Existing families are indexed the same way, so a second import next
    # month joins the family the first one made instead of building a parallel
    # one beside it.
    family_cache = {}
    for existing in Family.query.all():
        family_cache.setdefault(family_key(existing.family_name), existing)
    phone_family = {}        # guardian phone -> Family (siblings share a phone)
    family_has_parent = set()  # id(family) that already carries a guardian
    next_number = patient_number_allocator()

    def get_named_family(name):
        """The family for this guardian name, matched on the folded key.

        The *stored* name stays the fullest version anybody wrote — the key is
        for matching, and "محمود سعيد أحمد" is a better thing to read on a
        screen than the two words used to group by.
        """
        key = family_key(name)
        if not key:
            return None
        family = family_cache.get(key)
        if family is None:
            family = Family(family_name=name)
            db.session.add(family)
            family_cache[key] = family
        elif len((name or "").split()) > len((family.family_name or "").split()):
            family.family_name = name
        return family

    def cell(key):
        val = row.get(key)
        if val in (None, ""):
            return None
        return str(val).strip() or None

    # ``no_autoflush`` keeps SQLAlchemy from flushing the growing batch of
    # pending patients on every read, which is what made large imports crawl.
    with db.session.no_autoflush:
        for offset, row in enumerate(rows):
            line = offset + 2  # account for the header row (1-based)
            name = (row.get("full_name") or "").strip()
            if not name:
                errors.append({"line": line, "reason": t("import.err_name")})
                continue

            gender = parse_gender(row.get("gender"))
            if gender is None:
                errors.append({"line": line, "reason": t("import.err_gender")})
                continue

            dob = parse_date(row.get("date_of_birth"))
            if dob is None:
                errors.append({"line": line, "reason": t("import.err_dob")})
                continue

            # Guardian name: explicit, or derived from the child's name (father
            # = the name after the child's first name) and flagged for review.
            given_parent = (row.get("parent_name") or "").strip()
            derived_parent = derive_guardian_name(name)
            parent_name = given_parent or derived_parent
            phone = normalize_phone(row.get("parent_phone"))
            fam_name = (row.get("family_name") or "").strip()

            # Resolve family so siblings group: explicit family name → shared
            # guardian phone → the (given/derived) guardian name.
            if fam_name:
                family = get_named_family(fam_name)
            elif phone and phone in phone_family:
                family = phone_family[phone]
            elif phone:
                family = get_named_family(parent_name or name)
                phone_family[phone] = family
            elif parent_name:
                family = get_named_family(parent_name)
            else:
                family = None

            # Already here — from an earlier upload or from earlier in this
            # same sheet. Left exactly as it is: the request was the
            # increment, and overwriting a file somebody has since corrected
            # by hand is worse than importing nothing.
            existing_id = patient_dedupe.match(row, dob, known)
            twin = (None if existing_id is not None
                    else patient_dedupe.match(row, dob, in_file))
            if existing_id is not None or twin is not None:
                skipped.append({"line": line, "name": name,
                                "patient_id": existing_id, "twin": twin})
                continue

            patient = Patient(
                patient_number=next_number(),
                reference_number=cell("reference_number"),
                family=family,
                full_name=name,
                full_name_en=cell("full_name_en"),
                date_of_birth=dob,
                gender=gender,
                national_id=cell("national_id"),
                blood_type=cell("blood_type"),
                allergies=cell("allergies"),
                chronic_diseases=cell("chronic_diseases"),
                notes=cell("notes"),
                is_active=True,
            )
            db.session.add(patient)

            # One guardian per family — skip if the family already has one
            # (existing record or an earlier sibling in this import).
            if (parent_name and family is not None
                    and id(family) not in family_has_parent and not family.parents):
                relation = (row.get("parent_relation") or "father").strip().lower()
                category = (row.get("client_category") or "normal").strip().lower()
                db.session.add(Parent(
                    family=family,
                    relation=relation if Parent.valid_relation(relation) else "father",
                    full_name=parent_name,
                    auto_named=not given_parent,
                    phone=cell("parent_phone"),
                    phone_alt=cell("parent_phone_alt"),
                    national_id=cell("parent_national_id"),
                    email=cell("parent_email"),
                    occupation=cell("parent_occupation"),
                    nationality=cell("parent_nationality"),
                    address=cell("parent_address"),
                    client_category=category if Parent.valid_category(category) else "normal",
                ))
                family_has_parent.add(id(family))

            # Remembered by line, not by id: the patients are still pending
            # and flushing to get one would undo the batching that keeps a
            # ten-thousand-row import from crawling.
            for key in patient_dedupe.row_keys(row, dob):
                in_file.setdefault(key, line)
            created += 1

    return {"created": created, "errors": errors, "total": len(rows),
            "skipped": skipped}


# ==================================================== history import ========
# Bringing a clinic's old case history across from the program it used before.
# Same wizard as the patient import above — upload, map, preview, commit — so
# somebody who has done one recognises the other. The differences are all
# consequences of scale and of what the file cannot say:
#
#   * it attaches to patients that must already exist (an old services export
#     carries no date of birth, gender or phone, so it cannot create anybody);
#   * every lookup is done in bulk, because ten thousand rows resolved one at a
#     time is ten thousand round trips;
#   * and a second upload is *compared*, not appended.
def _history_cell(value):
    """JSON-safe cell that keeps the time of day.

    The patient import's serialiser formats dates as ``%Y-%m-%d``, which is
    right there and wrong here: the time is part of what tells two services on
    the same day apart, and dropping it makes 80 rows of a real export look
    like duplicates of each other.
    """
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dtime):
        return value.strftime("%H:%M:%S")
    return str(value)


def _history_ready():
    """Whether there are any patients for the history to attach to."""
    return Patient.query.limit(1).count() > 0


@patients_bp.route("/import/history", methods=["GET", "POST"])
@module_required(MODULE)
def history_import():
    from app.utils.history_import import guess_mapping, summary_columns
    from app.utils.history_import import fields as history_fields

    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename:
            flash(t("import.no_file"), "danger")
            return redirect(url_for("patients.history_import"))
        if not allowed_import_file(file.filename):
            flash(t("import.bad_format"), "danger")
            return redirect(url_for("patients.history_import"))

        headers, data_rows, error = read_matrix(file)
        if error == "unreadable":
            flash(t("import.unreadable"), "danger")
            return redirect(url_for("patients.history_import"))
        if error or not data_rows:
            flash(t("import.empty"), "warning")
            return redirect(url_for("patients.history_import"))

        # Parsed once and stashed: the mapping screen, the preview and the
        # commit all read this instead of re-reading the workbook three times.
        token = uuid.uuid4().hex
        with open(os.path.join(_import_tmp_dir(), f"{token}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"headers": headers, "rows": data_rows,
                       "filename": file.filename},
                      fh, ensure_ascii=False, default=_history_cell)

        return render_template(
            "patients/history_map.html", token=token, headers=headers,
            filename=file.filename, fields=history_fields(),
            guess=guess_mapping(headers), sample=data_rows[:5],
            total=len(data_rows),
            # Trailing columns that are a summary block rather than data — the
            # real export ends with "من تاريخ / إلى تاريخ / عدد الخدمات" laid
            # out like columns inside the same sheet.
            summary=sorted(summary_columns(headers, data_rows)))

    return render_template("patients/history_import.html",
                           ready=_history_ready())


@patients_bp.route("/import/history/map", methods=["POST"])
@module_required(MODULE)
def history_import_map():
    from app.utils.export import parse_date
    from app.utils.history_import import build_rows
    from app.utils.history_match import (classify, date_span, distinct_values,
                                         missing_patient_codes)

    token = (request.form.get("token") or "").strip()
    tmp_path, payload = _load_import_tmp(token)
    if payload is None:
        flash(t("import.session_expired"), "warning")
        return redirect(url_for("patients.history_import"))

    # Submitted the first time through and stored; coming back to change the
    # date range reuses it instead of asking again.
    mapping = _submitted_mapping(payload)
    if not mapping:
        flash(t("history_import.need_columns"), "danger")
        return redirect(url_for("patients.history_import"))

    records = build_rows(payload["rows"], mapping)
    # What the file covers is read off the file. Defaulting to all of it is the
    # case that needs no thought — a clinic leaving its old program wants
    # everything, and making it say so is a step that exists only to be got
    # wrong.
    span = date_span(records)
    links = payload.get("links") or {}
    start = parse_date(request.form.get("from"))
    end = parse_date(request.form.get("to"))
    records, counts = classify(records, start=start, end=end)

    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump({**payload, "mapping": mapping}, fh, ensure_ascii=False,
                  default=_history_cell)

    return render_template(
        "patients/history_preview.html", token=token, counts=counts,
        total=len(records), filename=payload.get("filename"),
        rows=[r for r in records
              if r["_state"] != "out_of_range"][:MAX_PREVIEW_ROWS],
        span=span, f_from=request.form.get("from", ""),
        f_to=request.form.get("to", ""), links=links,
        linked=sum(1 for v in links.values() if str(v).startswith("brand:")),
        missing_patients=missing_patient_codes(records),
        services=distinct_values(records, "service_name"),
        categories=distinct_values(records, "client_category"),
        doctors=distinct_values(records, "doctor_name"),
        # Named before anything is written. Creating users is the one part of
        # this import that adds people to the clinic rather than history, so it
        # is the part that must not happen quietly.
        new_doctors=_doctors_to_create(payload))


@patients_bp.route("/import/history/commit", methods=["POST"])
@module_required(MODULE)
def history_import_commit():
    from app.models import ImportBatch, ImportedService
    from app.utils.dose_infer import number_doses
    from app.utils.history_import import build_rows
    from app.utils.history_match import CHANGED, NEW, classify, doctor_key

    token = (request.form.get("token") or "").strip()
    tmp_path, payload = _load_import_tmp(token)
    if payload is None or not payload.get("mapping"):
        flash(t("import.session_expired"), "warning")
        return redirect(url_for("patients.history_import"))
    if not _backup_first("preimport"):
        return redirect(url_for("patients.history_import"))

    from app.utils.export import parse_date

    start = parse_date(request.form.get("from"))
    end = parse_date(request.form.get("to"))
    records = build_rows(payload["rows"], payload["mapping"])
    # The same range the preview was shown for, carried on the form — otherwise
    # somebody narrows the range, sees 400 rows, and imports ten thousand.
    records, counts = classify(records, start=start, end=end)

    batch = ImportBatch(kind="history", filename=payload.get("filename"),
                        created_by=current_user.id, rows_total=len(records),
                        # Asked on the preview, stored on the batch. Off unless
                        # somebody ticked it: replaying ten years as revenue
                        # counts a decade twice.
                        count_money=request.form.get("count_money") == "1")
    db.session.add(batch)
    db.session.flush()

    # Written with one bulk insert and one commit. Adding rows one at a time
    # here costs a round trip each — and on SQLite, committing per row costs a
    # disk sync each, which is the difference between a second and an hour.
    update_changed = request.form.get("update_changed") == "1"

    # What the clinic confirmed on the linking screen: "this name is that
    # brand". Resolved once into {name: (brand_id, vaccine_id)} rather than
    # per row — 9,908 rows carry 27 names.
    links = _resolved_links(payload.get("links") or {})
    # The same screen also links the rows that are not vaccines at all — كشف
    # and إستشارة are 7,476 of the real file — onto the services the clinic
    # already has, so imported history lands in the same catalogue as today's.
    service_links = _resolved_services(payload.get("links") or {})
    # The same "map onto what exists" rule, for the two columns that were
    # previously stored as text and therefore invisible to every report.
    doctor_links = _resolved_doctors(payload.get("doctor_links") or {})
    # And the doctors the file names that this clinic has no user for. Created
    # here rather than on the linking screen, so backing out at the preview
    # leaves nothing behind: users appear only alongside the history that
    # needed them.
    doctor_links.update(_created_doctors(payload))
    category_links = payload.get("category_links") or {}

    pending = []
    for record in records:
        if record["_state"] != NEW and not (update_changed
                                            and record["_state"] == CHANGED):
            continue
        if record["_state"] == CHANGED:
            ImportedService.query.filter_by(source_key=record["_key"]).delete()
        brand_id, vaccine_id = links.get(record["service_name"], (None, None))
        pending.append({
            "brand_id": brand_id, "vaccine_id": vaccine_id,
            "service_id": service_links.get(record["service_name"]),
            # Without this a decade of a doctor's work sits outside the
            # commission reports, the doctor filter and the statements — every
            # one of which joins on doctor_id.
            "doctor_id": doctor_links.get(doctor_key(record)),
            "batch_id": batch.id, "patient_id": record["_patient_id"],
            "service_date": record["service_date"],
            "service_time": record["service_time"],
            "source_name": record["service_name"][:255],
            "quantity": record["quantity"], "price": record["price"],
            "doctor_share": record["doctor_share"],
            "paid_cash": record["paid_cash"],
            "paid_company": record["paid_company"],
            "client_category": (category_links.get(record["client_category"])
                                or (record["client_category"] or "")[:30]
                                or None),
            "source_key": record["_key"], "source_row": record["source_row"][:40],
            "notes": record["notes"] or None,
        })

    # Dose numbers last, over the whole set at once — the number depends on the
    # patient's other doses of the *same vaccine*, so it cannot be worked out a
    # row at a time. Numbering per brand instead would restart the course every
    # time a clinic switched product, and the schedule would then chase a child
    # for doses they have already had.
    number_doses(pending)
    for row in pending:
        row["vaccine_brand_id"] = row.pop("brand_id")
        row.pop("vaccine_id", None)

    if pending:
        db.session.bulk_insert_mappings(ImportedService, pending)

    # And the vaccinations become real vaccination records. Without this the
    # import is a wall of text beside the file that already ignores it: the
    # schedule counts PatientVaccine rows, so a child whose whole course was
    # imported would be chased by the reminder screen for doses they have had.
    made = _record_imported_doses(pending, batch.id)

    batch.rows_added = len(pending)
    batch.notes = f"vaccinations: {made}" if made else None
    batch.rows_skipped = (counts["same"] + counts["out_of_range"]
                          + (0 if update_changed else counts["changed"]))
    batch.rows_rejected = counts["rejected"]
    ActivityLog.record("history.import", user_id=current_user.id,
                       entity="import_batch", entity_id=batch.id,
                       detail=f"{len(pending)} rows from {payload.get('filename')}",
                       ip_address=client_ip())
    db.session.commit()

    try:
        os.remove(tmp_path)
    except OSError:
        pass

    flash(t("history_import.done").replace("{n}", str(len(pending))), "success")
    return redirect(url_for("patients.history_import"))


@patients_bp.route("/import/history/missing", methods=["POST"])
@module_required(MODULE)
def history_missing_patients():
    """The unknown patients in the file, as a patient-import sheet to fill in.

    The honest answer to "what happens to a child in the file who is not in the
    program yet" has two halves, and only the first was built.

    **Their history is not lost.** Nothing is imported for them, and nothing is
    thrown away either: the rows stay in the file, and a re-upload after the
    patients exist picks them up, because a second upload compares instead of
    appending. So the fix is always available and never urgent.

    **But "import those patients first" was a sentence, not a path.** A
    services export has no date of birth, gender or phone — so the patients
    cannot be created from it, and telling somebody to go and type eighty-seven
    children by hand is how a clinic decides to skip its own history.

    This meets it halfway: the file the clinic uploads to the *patient* import,
    already carrying the code and the name from their own export, with the
    columns only they can fill left blank. **The date of birth is deliberately
    one of those.** It drives every vaccination due date and every growth
    centile, so a guessed one would be a wrong dose date for a real child —
    the one thing worth more than the convenience.
    """
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    from app.utils.history_import import build_rows
    from app.utils.history_match import classify, missing_patient_codes
    from app.utils.imports import IMPORT_COLUMNS

    token = (request.form.get("token") or "").strip()
    _tmp_path, payload = _load_import_tmp(token)
    if payload is None or not payload.get("mapping"):
        flash(t("import.session_expired"), "warning")
        return redirect(url_for("patients.history_import"))

    records, _counts = classify(build_rows(payload["rows"], payload["mapping"]))
    missing = missing_patient_codes(records, limit=None)
    if not missing:
        flash(t("history_import.no_missing"), "info")
        return redirect(url_for("patients.history_import"))

    wb = Workbook()
    ws = wb.active
    ws.title = "Patients"
    headers = [c[0] for c in IMPORT_COLUMNS]
    ws.append(headers)
    fill = PatternFill("solid", fgColor="198754")
    font = Font(color="FFFFFF", bold=True)
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col)
        cell.fill, cell.font = fill, font
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[cell.column_letter].width = 22

    # The old program's code goes in `reference_number`, which is the column
    # the history import matches on afterwards. Putting it anywhere else would
    # produce patients the second upload still cannot find.
    ref_at = headers.index("reference_number")
    name_at = headers.index("full_name")
    for entry in missing:
        row = [""] * len(headers)
        row[ref_at] = entry["code"]
        row[name_at] = entry["name"]
        ws.append(row)

    info = wb.create_sheet("تعليمات")
    for line in (t("history_import.missing_sheet_1"),
                 t("history_import.missing_sheet_2"),
                 t("history_import.missing_sheet_3")):
        info.append([line])
    info.column_dimensions["A"].width = 110

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True, download_name="missing_patients.xlsx")


@patients_bp.route("/import/history/template")
@module_required(MODULE)
def history_import_template():
    """A template with the expected columns and a sample row.

    A convenience, not a requirement: the real export this was built against
    maps 16 of its 17 columns with nobody renaming anything, and that has to
    stay the normal case. The template is for a clinic whose program exports
    something unrecognisable, or one typing its history in by hand.
    """
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    from app.utils.history_import import fields as history_fields

    wb = Workbook()
    ws = wb.active
    ws.title = "history"
    columns = history_fields()
    ws.append([label for _k, _r, label in columns])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDEEDD")
    ws.append(["1", "2024-03-15", "10:30", "1043", "أحمد محمد", "1",
               "د. سارة أحمد", "كشف", "", "الكشف", "نقدي", "200", "80",
               "200", "0", "1", ""])
    for index, _col in enumerate(columns, start=1):
        ws.column_dimensions[ws.cell(row=1, column=index).column_letter].width = 22
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True, download_name="history_template.xlsx")


@patients_bp.route("/import/history/link", methods=["POST"])
@module_required(MODULE)
def history_import_link():
    """Confirm what each of the file's service names actually is.

    The step that makes the vaccinations real. 9,908 rows carry 27 distinct
    names, so this screen is 27 rows: each with the catalogue's best guess and
    a confidence, and the clinic changes what it disagrees with.

    Nothing is matched automatically into the records. A matcher that wrote its
    own guesses into ten years of vaccination history would be one nobody could
    trust, and the case it gets wrong is a child recorded as having had a
    vaccine they did not.
    """
    from app.utils.history_import import build_rows
    from app.utils.history_match import distinct_values, doctor_entries
    from app.utils.vaccine_match import suggest_all

    token = (request.form.get("token") or "").strip()
    tmp_path, payload = _load_import_tmp(token)
    if payload is None:
        flash(t("import.session_expired"), "warning")
        return redirect(url_for("patients.history_import"))

    # The column mapping arrives here the first time through, from the mapping
    # screen, and is stored — coming back to change a link must not send
    # somebody through the columns again.
    mapping = _submitted_mapping(payload)
    if not mapping:
        flash(t("history_import.need_columns"), "danger")
        return redirect(url_for("patients.history_import"))
    if mapping != (payload.get("mapping") or {}):
        payload["mapping"] = mapping
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, default=_history_cell)

    records = build_rows(payload["rows"], mapping)
    names = distinct_values(records, "service_name")
    # Grouped by the source's own doctor code where the file has one: a name is
    # typed several ways across ten years, and one row per spelling would offer
    # the clinic the same person three times — then create three users.
    doctors = doctor_entries(records)
    categories = distinct_values(records, "client_category")

    # Saving the screen: store what the clinic chose and go on to the preview.
    if request.form.get("confirm") == "1":
        links = {}
        for index, row in enumerate(names):
            choice = (request.form.get(f"link_{index}") or "").strip()
            if choice:
                links[row["value"]] = choice
        doctor_links = {}
        # Keyed by the doctor's *key* — the code when the file has one — and
        # the name is stored beside it so the preview can say who is about to
        # be created without re-reading the file.
        doctor_names = {}
        for index, row in enumerate(doctors):
            choice = (request.form.get(f"doc_{index}") or "").strip()
            if choice:
                doctor_links[row["key"]] = choice
                doctor_names[row["key"]] = row["value"]
        category_links = {}
        for index, row in enumerate(categories):
            choice = (request.form.get(f"cat_{index}") or "").strip()
            if choice:
                category_links[row["value"]] = choice
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump({**payload, "links": links,
                       "doctor_links": doctor_links,
                       "doctor_names": doctor_names,
                       "category_links": category_links},
                      fh, ensure_ascii=False, default=_history_cell)
        return history_import_map()

    # Every column that points at something in the program is matched against
    # what exists first — the file's doctor and its "التعاقد" as much as its
    # vaccine names. Creating is never the default.
    from app.utils.history_match import normalise_arabic
    from app.utils.name_match import suggest_doctors, suggest_services
    from app.utils.client_categories import active_categories, ensure_seeded

    ensure_seeded()
    category_rows = active_categories()
    by_category = {normalise_arabic(c.display_name("ar")): c.key
                   for c in category_rows}
    by_category.update({normalise_arabic(c.key): c.key for c in category_rows})

    # Two catalogues per name, not one. 7,476 of the real file's rows are كشف
    # and إستشارة — services the clinic already has, priced and commissioned —
    # and offering only "a plain service" threw that away: the row kept its
    # text and pointed at nothing, so it never reached a revenue report.
    name_values = [row["value"] for row in names]
    vaccine_hits = suggest_all(name_values)
    service_hits = suggest_services(name_values)

    return render_template(
        "patients/history_link.html", token=token, names=names,
        suggestions=vaccine_hits, service_suggestions=service_hits,
        best_link=_best_link(name_values, vaccine_hits, service_hits),
        saved=payload.get("links") or {},
        filename=payload.get("filename"),
        # Every brand and every service, for the rows the matcher could not
        # place. Loaded once — a select per row, not a query per row.
        brands=_brand_choices(), services=_service_choices(),
        doctors=doctors, doctor_choices=_doctor_choices(),
        doctor_hits=suggest_doctors([row["value"] for row in doctors]),
        saved_doctors=payload.get("doctor_links") or {},
        # "Create an inactive user" is the last option, never the default —
        # matching what exists comes first, and nothing is written until the
        # preview has named who is about to be created.
        create_doctor_choice=CREATE_DOCTOR,
        categories=categories, category_choices=category_rows,
        category_guess={row["value"]: by_category.get(
            normalise_arabic(row["value"])) for row in categories},
        saved_categories=payload.get("category_links") or {})


def _best_link(values, vaccine_hits, service_hits):
    """``{name: (choice, confidence)}`` — the one proposal per row.

    A name is scored against both catalogues, and the higher score wins. The
    tie goes to the **vaccine**, because a vaccination row carries a dose
    number and a course: linking it to the "vaccination fee" service instead
    would price it correctly and still leave the child's schedule unaware the
    dose happened.
    """
    out = {}
    for value in values:
        vaccine = (vaccine_hits.get(value) or [None])[0]
        service = (service_hits.get(value) or [None])[0]
        if vaccine and (not service or vaccine["score"] >= service["score"]):
            out[value] = (f"brand:{vaccine['brand_id']}", vaccine["confidence"])
        elif service:
            out[value] = (f"service:{service['service_id']}",
                          service["confidence"])
    return out


def _service_choices():
    """``[(service_id, name)]`` for the "which service is this?" dropdown."""
    from app.models import Service

    lang = getattr(g, "lang", "ar")
    rows = Service.query.filter(Service.is_active.is_(True)).all()
    return sorted(((s.id, s.display_name(lang)) for s in rows),
                  key=lambda row: row[1])


def _doctor_choices():
    """``[(user_id, name)]`` for the "who is this doctor?" dropdown."""
    from app.utils.appointments import list_doctors

    lang = getattr(g, "lang", "ar")
    return [(u.id, u.display_name(lang)) for u in list_doctors()]


def _submitted_mapping(payload):
    """The column mapping for this upload: from the form, else what was stored.

    Required columns are checked here rather than in each step, so a wizard
    entered halfway — somebody re-posting to change one link — cannot proceed
    on a mapping that never existed.
    """
    mapping = {}
    for key in request.form:
        if not key.startswith("col_"):
            continue
        value = (request.form.get(key) or "").strip()
        if value != "":
            mapping[key[4:]] = int(value)
    if not mapping:
        mapping = {k: int(v) for k, v in (payload.get("mapping") or {}).items()}
    if any(k not in mapping
           for k in ("service_date", "patient_code", "service_name")):
        return {}
    return mapping


def _brand_choices():
    """``[(brand_id, label)]`` for the "which vaccine is this?" dropdown."""
    from app.models import Vaccine, VaccineBrand

    vaccines = {v.id: v for v in Vaccine.query.all()}
    out = []
    for brand in VaccineBrand.query.order_by(VaccineBrand.name).all():
        vaccine = vaccines.get(brand.vaccine_id)
        label = f"{vaccine.name_ar} — {brand.name}" if vaccine else brand.name
        out.append((brand.id, label))
    return sorted(out, key=lambda row: row[1])


def _resolved_services(links):
    """``{service name in the file: service id}`` from the confirmed choices.

    Only ids that still exist are kept, for the same reason as the doctors: a
    mapping saved against a service somebody has since deleted would write a
    dangling reference into ten years of history.
    """
    from app.models import Service

    wanted = {}
    for name, choice in links.items():
        choice = str(choice or "")
        if not choice.startswith("service:"):
            continue
        try:
            wanted[name] = int(choice.split(":", 1)[1])
        except ValueError:
            continue
    if not wanted:
        return {}
    real = {s.id for s in Service.query.filter(
        Service.id.in_(set(wanted.values()))).all()}
    return {name: sid for name, sid in wanted.items() if sid in real}


def _resolved_links(links):
    """``{service name: (brand_id, vaccine_id)}`` from the confirmed choices.

    The vaccine comes from the brand rather than being stored beside it,
    because the dose number is counted per *vaccine* and a brand that was
    re-filed under a different vaccine must not leave old links pointing at
    the wrong course.
    """
    from app.models import VaccineBrand

    wanted = {}
    for name, choice in links.items():
        if not str(choice).startswith("brand:"):
            continue
        try:
            wanted[name] = int(str(choice).split(":", 1)[1])
        except ValueError:
            continue
    if not wanted:
        return {}
    brands = {b.id: b.vaccine_id for b in VaccineBrand.query.filter(
        VaccineBrand.id.in_(set(wanted.values()))).all()}
    return {name: (brand_id, brands.get(brand_id))
            for name, brand_id in wanted.items() if brand_id in brands}


def _record_imported_doses(rows, batch_id):
    """Turn the linked import rows into real vaccination records.

    The schedule, the reminders and the certificate all read ``PatientVaccine``.
    An imported dose that stays outside that table is history the program can
    show and cannot *use* — the reminder screen would still chase the child for
    a dose they had in 2023.

    Three things this deliberately does not do:

    * **It does not touch the fridge.** ``inventory_id`` stays empty: the vial
      was used years ago at another program, and deducting it now would invent
      a stock movement that never happened here.
    * **It does not overwrite what the clinic already recorded.** A dose the
      nurse entered by hand outranks one inferred from dates, so an existing
      record for the same patient, vaccine and dose number is left alone.
    * **It does not hide where it came from.** ``import_batch_id`` marks these
      as the doses whose numbering was *inferred* rather than observed — which
      is exactly the set a doctor may need to correct, and what makes an import
      undoable without touching anything typed since.
    """
    from app.models import PatientVaccine

    wanted = [r for r in rows if r.get("vaccine_brand_id") and r.get("dose_number")]
    if not wanted:
        return 0

    # One query for everything already on file, rather than one per dose.
    patient_ids = {r["patient_id"] for r in wanted}
    existing = {
        (pid, vid, dose) for pid, vid, dose in
        db.session.query(PatientVaccine.patient_id, PatientVaccine.vaccine_id,
                         PatientVaccine.dose_number)
        .filter(PatientVaccine.patient_id.in_(patient_ids),
                PatientVaccine.event_type == "given").all()}

    from app.models import VaccineBrand
    brand_vaccine = {
        b.id: b.vaccine_id for b in VaccineBrand.query.filter(
            VaccineBrand.id.in_({r["vaccine_brand_id"] for r in wanted})).all()}

    doses = []
    for row in wanted:
        vaccine_id = brand_vaccine.get(row["vaccine_brand_id"])
        if not vaccine_id:
            continue
        key = (row["patient_id"], vaccine_id, row["dose_number"])
        if key in existing:
            continue
        existing.add(key)
        doses.append({
            "patient_id": row["patient_id"], "vaccine_id": vaccine_id,
            "brand_id": row["vaccine_brand_id"],
            "dose_number": row["dose_number"],
            "given_date": row["service_date"], "event_type": "given",
            "given_outside": False, "import_batch_id": batch_id,
        })
    if doses:
        db.session.bulk_insert_mappings(PatientVaccine, doses)
    return len(doses)


@patients_bp.route("/import/history/batches")
@module_required(MODULE)
def history_batches():
    """Every history import this clinic has run, newest first."""
    from app.models import ImportBatch

    return render_template(
        "patients/history_batches.html",
        batches=(ImportBatch.query.filter_by(kind="history")
                 .order_by(ImportBatch.id.desc()).limit(50).all()))


@patients_bp.route("/import/history/batches/<int:batch_id>/undo",
                   methods=["POST"])
@module_required(MODULE)
def history_batch_undo(batch_id):
    """Take back one import — and nothing else.

    Ten thousand rows written against real data needs a way back, and the only
    kind worth having is one that is *exact*. Every row this import created
    carries its batch, so undoing removes what it added and leaves untouched
    everything the clinic has entered or corrected since.

    Two things are deliberately kept:

    * **A dose the clinic has since corrected.** If a doctor changed the number,
      the date, or marked it given elsewhere, that is their record now — not the
      import's — and deleting it would throw away the review the whole import
      was built to invite.
    * **The batch row itself.** "This import was undone, by whom, when" is part
      of the history of the file, and a clinic asking six months later why a
      decade of vaccinations is missing deserves an answer.
    """
    from app.models import ImportBatch, ImportedService, PatientVaccine

    batch = db.get_or_404(ImportBatch, batch_id)
    if batch.rows_added == 0 and batch.notes == "undone":
        flash(t("history_import.already_undone"), "info")
        return redirect(url_for("patients.history_batches"))

    # Doses the clinic has corrected since are theirs, not the import's.
    kept = 0
    doses = PatientVaccine.query.filter_by(import_batch_id=batch.id).all()
    for dose in doses:
        if dose.given_outside or dose.outside_place or dose.lot_number:
            dose.import_batch_id = None
            kept += 1
        else:
            db.session.delete(dose)

    removed = ImportedService.query.filter_by(batch_id=batch.id).delete(
        synchronize_session=False)

    batch.rows_added = 0
    batch.notes = "undone"
    ActivityLog.record("history.import.undo", user_id=current_user.id,
                       entity="import_batch", entity_id=batch.id,
                       detail=f"-{removed} rows, {len(doses) - kept} doses, "
                              f"{kept} kept",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("history_import.undone").replace("{n}", str(removed)), "success")
    return redirect(url_for("patients.history_batches"))


@patients_bp.route("/imported/<int:row_id>/edit", methods=["POST"])
@module_required(MODULE)
def imported_service_edit(row_id):
    """Correct one line of imported history.

    Asked for as "add these services to the patient files and edit them there
    one at a time". Ten years of somebody else's data will have wrong dates,
    wrong prices and names that mean nothing here, and a clinic that cannot fix
    a line in its own file does not trust the file.
    """
    from app.models import ImportedService

    row = db.get_or_404(ImportedService, row_id)
    name = (request.form.get("source_name") or "").strip()
    if name:
        row.source_name = name[:255]
    when = (request.form.get("service_date") or "").strip()
    if when:
        try:
            row.service_date = datetime.strptime(when, "%Y-%m-%d").date()
        except ValueError:
            pass
    price = request.form.get("price", type=float)
    if price is not None and price >= 0:
        row.price = price
    row.notes = (request.form.get("notes") or "").strip() or None

    ActivityLog.record("history.row.edit", user_id=current_user.id,
                       entity="patient", entity_id=row.patient_id,
                       detail=f"{row.source_name} {row.service_date}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("history_import.row_saved"), "success")
    return redirect(url_for("patients.view", patient_id=row.patient_id)
                    + "#history")


@patients_bp.route("/imported/<int:row_id>/delete", methods=["POST"])
@module_required(MODULE)
def imported_service_delete(row_id):
    """Remove one line of imported history.

    Deleting the whole import is a different button on a different screen. This
    is for the single row that should never have been there — a duplicate in
    the old program, a service billed to the wrong child years ago.
    """
    from app.models import ImportedService

    row = db.get_or_404(ImportedService, row_id)
    patient_id = row.patient_id
    ActivityLog.record("history.row.delete", user_id=current_user.id,
                       entity="patient", entity_id=patient_id,
                       detail=f"{row.source_name} {row.service_date}",
                       ip_address=client_ip())
    db.session.delete(row)
    db.session.commit()
    flash(t("history_import.row_removed"), "info")
    return redirect(url_for("patients.view", patient_id=patient_id)
                    + "#history")


def _created_doctors(payload):
    """Make the users the clinic asked for, and return ``{key: user id}``.

    Written into the same transaction as the rows, so a clinic that abandons
    the import does not leave a list of half-created doctors behind.
    """
    from app.utils.import_doctors import create_all

    names = payload.get("doctor_names") or {}
    wanted = {key: (names.get(key) or "").strip()
              for key, choice in (payload.get("doctor_links") or {}).items()
              if str(choice) == CREATE_DOCTOR}
    wanted = {k: v for k, v in wanted.items() if v}
    if not wanted:
        return {}

    made = create_all(sorted(set(wanted.values())))
    for name, user in made.items():
        ActivityLog.record("history.doctor.create", user_id=current_user.id,
                           entity="user", entity_id=user.id,
                           detail=name, ip_address=client_ip())
    return {key: made[name].id for key, name in wanted.items() if name in made}


def _doctors_to_create(payload):
    """The names the clinic asked to be made into users, in file order."""
    names = payload.get("doctor_names") or {}
    return [names.get(key) or key
            for key, choice in (payload.get("doctor_links") or {}).items()
            if str(choice) == CREATE_DOCTOR]


@patients_bp.route("/<int:patient_id>/siblings/link", methods=["POST"])
@module_required(MODULE)
def sibling_link(patient_id):
    """Attach an existing patient to this child's family.

    The action that was missing. Creating a second file for a child who
    already has one is the expensive mistake here — it splits a vaccination
    history in half, and the half the next receptionist finds is the empty one.

    A child who is already filed with **another** family is refused rather
    than moved: that is a merge, and a merge is not a one-click button on a
    list of suggestions.
    """
    from app.models import Family

    patient = db.get_or_404(Patient, patient_id)
    other = db.session.get(Patient, request.form.get("sibling_id", type=int))
    if other is None or other.id == patient.id:
        flash(t("common.not_found"), "danger")
        return redirect(url_for("patients.view", patient_id=patient.id) + "#family")
    # A child who already has a family used to be refused here, on the
    # reasoning that joining two households is a merge of two sets of parents
    # and not a one-click button. A clinic showed me why that was wrong, with
    # names: "عمر محمد السيد خفاجة" and "ميرال محمد السيد خفاجه" arrived from
    # one import in two families, because the import split them. The screen
    # then suggested each to the other and refused every attempt to act on the
    # suggestion — and renaming either family changed nothing, because the
    # problem was never the name.
    #
    # The commonest case is not two real households. It is one household the
    # program itself divided, and refusing the merge left the only way out as
    # deleting a family by hand. So it merges, and says what it did.
    merged_from = None
    if other.family_id and other.family_id != patient.family_id:
        merged_from = other.family

    # This child may have no family row yet — the commonest case of all, since
    # a family is created the first time somebody records a parent.
    if not patient.family_id:
        family = Family(family_name=patient.full_name)
        db.session.add(family)
        db.session.flush()
        patient.family_id = family.id

    other.family_id = patient.family_id
    other.family_auto = False          # a person looked at both files

    # If that emptied the family they came from, carry its guardians across
    # and remove the shell. Leaving it behind would keep the parents' phone
    # numbers attached to a household with no children in it — invisible on
    # every screen, and still turning up in searches.
    db.session.flush()          # so the old family's child list is current
    if merged_from is not None and not merged_from.patients:
        known = {(p.phone or "").strip() for p in (patient.family.parents or [])
                 if (p.phone or "").strip()}
        for parent in list(merged_from.parents):
            # Moved through the collections, not by reassigning the id.
            # ``Family.parents`` cascades delete-orphan, so a parent that is
            # still in the old family's list when it is deleted goes with it —
            # setting `family_id` alone silently loses the guardian's phone
            # number, which is the one thing the merge was supposed to keep.
            merged_from.parents.remove(parent)
            if parent.phone and (parent.phone or "").strip() in known:
                db.session.delete(parent)   # the same guardian, twice
            else:
                patient.family.parents.append(parent)
        db.session.delete(merged_from)
    ActivityLog.record("patient.sibling.link", user_id=current_user.id,
                       entity="patient", entity_id=patient.id,
                       detail=f"{other.patient_number} → family {patient.family_id}",
                       ip_address=client_ip())
    db.session.commit()
    name = other.display_name(getattr(g, "lang", "ar"))
    flash(t("siblings.merged" if merged_from is not None else "siblings.linked")
          .replace("{name}", name), "success")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#family")


@patients_bp.route("/<int:patient_id>/siblings/unlink", methods=["POST"])
@module_required(MODULE)
def sibling_unlink(patient_id):
    """Take a child back out of the family — because linking the wrong one is
    a thing that happens, and an action with no way back is one people avoid
    using at all."""
    patient = db.get_or_404(Patient, patient_id)
    other = db.session.get(Patient, request.form.get("sibling_id", type=int))
    if other is None or other.family_id != patient.family_id:
        flash(t("common.not_found"), "danger")
        return redirect(url_for("patients.view", patient_id=patient.id) + "#family")

    other.family_id = None
    # Clear the marker too: a child linked again by hand tomorrow must not
    # still be labelled as the program's guess.
    other.family_auto = False
    ActivityLog.record("patient.sibling.unlink", user_id=current_user.id,
                       entity="patient", entity_id=patient.id,
                       detail=other.patient_number, ip_address=client_ip())
    db.session.commit()
    flash(t("siblings.unlinked"), "info")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#family")


@patients_bp.route("/<int:patient_id>/siblings/search")
@module_required(MODULE)
def sibling_search(patient_id):
    """JSON: patients who could be linked as a sibling of this one."""
    from flask import jsonify

    from app.utils.patients import apply_patient_search, patient_hint

    patient = db.get_or_404(Patient, patient_id)
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"patients": []})
    rows = (apply_patient_search(
        Patient.query.filter(Patient.is_active.is_(True),
                             Patient.id != patient.id), q)
        .order_by(Patient.full_name).limit(15).all())
    lang = getattr(g, "lang", "ar")
    mine = ((patient.family.family_name or "").strip()
            if patient.family else "")
    out = []
    for p in rows:
        theirs = ((p.family.family_name or "").strip()
                  if p.family_id and p.family else "")
        out.append({
            "id": p.id, "full_name": p.display_name(lang),
            "patient_number": p.patient_number,
            # Said on the row rather than found out after pressing: linking a
            # child who already has a family joins two households, which is
            # not what the button looks like it does.
            "in_family": bool(p.family_id and p.family_id != patient.family_id),
            "family_name": theirs or None,
            # …unless both records carry the same typed name, which is one
            # household the program divided. Saying "another family" there
            # reads as the program being wrong.
            "same_name": bool(theirs and mine and theirs == mine
                              and p.family_id != patient.family_id),
            "hint": patient_hint(p, lang)})
    return jsonify({"patients": out})


def _resolved_doctors(links):
    """``{name in the file: user id}`` from the confirmed choices.

    Only ids that still exist are kept: a mapping saved against a user who has
    since been deleted would write a dangling reference into ten years of
    history, and a dangling doctor is worse than none — the reports would count
    the work and be unable to say whose it was.
    """
    from app.models import User

    wanted = {}
    for name, choice in links.items():
        choice = str(choice or "").strip()
        if not choice.isdigit():
            continue
        wanted[name] = int(choice)
    if not wanted:
        return {}
    real = {u.id for u in User.query.filter(
        User.id.in_(set(wanted.values()))).all()}
    return {name: uid for name, uid in wanted.items() if uid in real}


@patients_bp.route("/families/<int:family_id>/delete", methods=["POST"])
@module_required(MODULE)
def family_delete(family_id):
    """Remove a family, leaving its children as unattached files.

    Needed because the history import links by the father's name, and a run
    over messy data produces families that should never have existed —
    somebody else's children under one man's name. Until now the only way out
    was to unlink each child one at a time and leave the empty shell behind.

    The children are kept, always. A family is a grouping, not a container:
    deleting the grouping must never take a patient's file with it, so the
    rows are detached first and the empty family is what gets removed.
    """
    from app.models import Family

    family = db.get_or_404(Family, family_id)
    freed = list(family.patients)
    for patient in freed:
        patient.family_id = None
    # Parents belong to the family rather than to any one child, so they go
    # with it — there is nothing left for them to describe.
    for parent in list(getattr(family, "parents", []) or []):
        db.session.delete(parent)
    db.session.delete(family)
    ActivityLog.record("patient.family.delete", user_id=current_user.id,
                       entity="family", entity_id=family_id,
                       detail=f"{len(freed)} freed", ip_address=client_ip())
    db.session.commit()
    flash(t("patients.family_deleted").replace("{n}", str(len(freed))), "info")
    patient_id = request.form.get("patient_id", type=int)
    if patient_id:
        return redirect(url_for("patients.view", patient_id=patient_id) + "#family")
    return redirect(url_for("patients.index"))


@patients_bp.route("/<int:patient_id>/siblings/auto", methods=["POST"])
@module_required(MODULE)
def sibling_auto_link(patient_id):
    """Link the one candidate that matches on both signals.

    Offered as a press rather than done silently on save. The import already
    groups children by their father's name and gets it wrong on real data;
    doing more of that automatically, invisibly, is how a clinic ends up
    distrusting every family on the screen. One press, one child, and the link
    it makes says it was the program's.
    """
    from app.utils.siblings import auto_link

    patient = db.get_or_404(Patient, patient_id)
    if not patient.family_id:
        flash(t("siblings.need_family"), "warning")
        return redirect(url_for("patients.view", patient_id=patient.id) + "#family")

    other = auto_link(patient)
    if other is None:
        flash(t("siblings.no_certain_match"), "info")
    else:
        ActivityLog.record("patient.sibling.auto_link", user_id=current_user.id,
                           entity="patient", entity_id=patient.id,
                           detail=other.patient_number, ip_address=client_ip())
        db.session.commit()
        flash(t("siblings.auto_linked").replace(
            "{name}", other.display_name(getattr(g, "lang", "ar"))), "success")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#family")


# --------------------------------------------------- the child's operations -
@patients_bp.route("/<int:patient_id>/surgeries", methods=["GET", "POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def surgeries(patient_id):
    """The child's operations — several, each with its date, name, type and
    hospital or surgeon (the surgery review, 10 Dec 2026). The visit works out
    the post-operative day from them (``utils/surgeries``)."""
    from app.models import PatientSurgery
    from app.utils import surgeries as _surg

    patient = db.get_or_404(Patient, patient_id)
    back = _safe_next(request.values.get("next"))
    if request.method == "POST":
        sid = request.form.get("surgery_id", type=int)
        row = None
        if sid:
            row = db.get_or_404(PatientSurgery, sid)
            if row.patient_id != patient.id:
                abort(404)
        if request.form.get("action") == "delete" and row is None:
            abort(400)      # a delete names the row it deletes
        try:
            if request.form.get("action") == "delete" and row is not None:
                _surg.remove(row, current_user)
                flash(t("surgeries.deleted"), "info")
            else:
                _surg.save(patient, request.form, current_user, row)
                flash(t("surgeries.saved"), "success")
            db.session.commit()
        except _surg.SurgeryError as exc:
            db.session.rollback()
            flash(t("surgeries.err_" + str(exc)), "danger")
        return redirect(url_for("patients.surgeries", patient_id=patient.id,
                                next=back) if back else
                        url_for("patients.surgeries", patient_id=patient.id))
    edit = request.args.get("edit", type=int)
    return render_template("patients/surgeries.html", patient=patient,
                           rows=_surg.operations(patient.id), back=back,
                           edit=edit)


# ------------------------------------- newborn screen + emergency plan -----
# The genetics and metabolic review (10 Dec 2026): one record per child for
# each, edited here and shown beside the genetics and newborn panels.
@patients_bp.route("/<int:patient_id>/metabolic", methods=["GET", "POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def metabolic(patient_id):
    from app.models import PLAN_SEVERITIES, SCREEN_STATUSES
    from app.utils import metabolic as _met

    patient = db.get_or_404(Patient, patient_id)
    back = _safe_next(request.values.get("next"))
    if request.method == "POST":
        what = request.form.get("what")
        if what == "screen":
            err = _met.save_screen(patient.id, request.form, current_user.id)
        elif what == "plan":
            err = _met.save_plan(patient.id, request.form, request.files.get("file"),
                                 current_user.id)
        else:
            abort(400)
        if err:
            flash(t(err), "warning")
        else:
            flash(t("metabolic.saved"), "success")
        here = url_for("patients.metabolic", patient_id=patient.id,
                       **({"next": back} if back else {}))
        return redirect(here + ("#plan" if what == "plan" else "#screen"))
    status, screen_row = _met.status_of(patient.id)
    return render_template(
        "patients/metabolic.html", patient=patient, back=back,
        status=status, screen=screen_row, plan=_met.plan_of(patient.id),
        needs_plan=_met.metabolic_reason(patient.id),
        statuses=SCREEN_STATUSES, severities=PLAN_SEVERITIES,
        source_nbs=_met.SOURCE_NBS, source_plan=_met.SOURCE_PLAN)


# ------------------------------------------------------------- Apgar -----
# The NICU review (12 Dec 2026): the Apgar score per minute, one record per
# child, read by the newborn panel and the incubators' board (``utils/apgar``).
@patients_bp.route("/<int:patient_id>/apgar", methods=["GET", "POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def apgar(patient_id):
    from app.models import APGAR_MINUTES, APGAR_SIGNS
    from app.utils import apgar as _apgar

    patient = db.get_or_404(Patient, patient_id)
    back = _safe_next(request.values.get("next"))
    here = url_for("patients.apgar", patient_id=patient.id,
                   **({"next": back} if back else {}))
    if request.method == "POST":
        try:
            _apgar.save(patient.id, request.form, current_user.id)
            db.session.commit()
            flash(t("apgar.saved"), "success")
        except _apgar.ApgarError as exc:
            db.session.rollback()
            key, minute = exc.args[0]
            flash(t("apgar." + key, minute=minute), "danger")
        return redirect(here)
    return render_template(
        "patients/apgar.html", patient=patient, back=back,
        rows=_apgar.rows(patient.id), minutes=APGAR_MINUTES, signs=APGAR_SIGNS,
        levels=_apgar.SIGN_LEVELS, source_table=_apgar.SOURCE_TABLE,
        source_use=_apgar.SOURCE_USE)


@patients_bp.route("/<int:patient_id>/emergency-plan/print")
@module_required(MODULE)
@capability_required("patient_medical")
def emergency_plan_print(patient_id):
    from app.utils import metabolic as _met

    patient = db.get_or_404(Patient, patient_id)
    plan = _met.plan_of(patient.id)
    if plan is None:
        abort(404)
    return render_template("patients/emergency_plan_print.html",
                           patient=patient, plan=plan)


# ------------------------------------------- loyalty points — LOYALTY_PLAN ن-٢ ----
def _loyalty_card(patient):
    """The points strip on the file's money tab — ``None`` while the clinic
    has not turned points on, so nothing is worked out and nothing shows."""
    from app.models import LoyaltyRedemption
    from app.utils import loyalty as ly

    if not current_user.is_authenticated or not (current_user.can("cashier") or current_user.can_access("finance")):
        return None
    if not ly.cfg()["on"]:
        return None
    b = ly.balance(patient)
    b["history"] = (LoyaltyRedemption.query.filter_by(unit=b["unit"]["unit"])
                    .order_by(LoyaltyRedemption.id.desc()).limit(20).all())
    if b["unit"]["kind"] == "family":
        b["names"] = {p.id: p.display_name(getattr(g, "lang", "ar"))
                      for p in Patient.query.filter(Patient.id.in_(b["unit"]["pids"])).all()}
    return b


@patients_bp.route("/<int:patient_id>/loyalty/redeem", methods=["POST"])
@module_required(MODULE)
def loyalty_redeem(patient_id):
    """«استبدال»: a reward taken with points, for whoever takes money. The
    reward must be on, in its dates, under its limit and within the balance —
    all checked again here, never trusted from the page."""
    from app.models import ActivityLog, LoyaltyRedemption
    from app.utils import loyalty as ly

    patient = Patient.query.get_or_404(patient_id)
    if not current_user.can_collect:
        abort(403)
    back = url_for("patients.view", patient_id=patient.id) + "#loyalty"
    b = ly.balance(patient)
    if not b["cfg"]["on"]:
        flash(t("loyalty.err_off"), "error")
        return redirect(back)
    rw = next((r for r in b["rewards"] if r["key"] == request.form.get("reward")), None)
    if rw is None:
        flash(t("loyalty.err_not_live"), "error")
    elif rw["maxed"]:
        flash(t("loyalty.err_maxed", n=rw["taken"]), "error")
    elif b["balance"] < rw["cost"]:
        flash(t("loyalty.err_short", have=b["balance"], need=rw["cost"]), "error")
    elif rw["kind"] == "disc":
        # LOYALTY_PLAN.md ن-٣ — a discount goes on the bill, at the till, so
        # the points and the money it took off are written together.
        flash(t("loyalty.err_disc_at_till"), "warning")
    else:
        import re as _re
        note = _re.sub(r"[<>`]", "", request.form.get("note") or "").strip()[:120] or None
        title = ((rw.get("icon") or "") + " " + rw.get("ar", "")).strip()[:120]
        row = LoyaltyRedemption(unit=b["unit"]["unit"], patient_id=patient.id, reward=rw["key"], title=title,
                                points=rw["cost"], value=rw["value"], note=note, by_user_id=current_user.id)
        db.session.add(row)
        db.session.flush()
        ActivityLog.record("loyalty.redeem", user_id=current_user.id, entity="patient", entity_id=patient.id,
                           detail=f"#{row.id} {rw['cost']} → {title}"[:400], ip_address=client_ip())
        db.session.commit()
        flash(t("loyalty.redeemed_" + (rw["kind"] if rw["kind"] in ("disc", "cert") else "other"),
                pts=rw["cost"], left=b["balance"] - rw["cost"], value=f"{rw['value']:g}",
                name=rw.get("ar", "")), "success")
    return redirect(back)


@patients_bp.route("/<int:patient_id>/loyalty/<int:rid>/cancel", methods=["POST"])
@module_required(MODULE)
def loyalty_cancel(patient_id, rid):
    """«إلغاء» for the admin: the points come back; the row stays, crossed out."""
    from datetime import datetime as _dt

    from app.models import ActivityLog, LoyaltyRedemption

    patient = Patient.query.get_or_404(patient_id)
    if not current_user.is_admin:
        abort(403)
    row = LoyaltyRedemption.query.get_or_404(rid)
    if row.status == "ok" and row.unit in (f"p:{patient.id}", f"f:{patient.family_id}"):
        row.status, row.cancelled_by, row.cancelled_at = "cancel", current_user.id, _dt.utcnow()
        ActivityLog.record("loyalty.cancel", user_id=current_user.id, entity="patient", entity_id=patient.id,
                           detail=f"#{row.id} {row.points} ← {row.title or row.reward}"[:400], ip_address=client_ip())
        db.session.commit()
        flash(t("loyalty.cancelled"), "success")
    return redirect(url_for("patients.view", patient_id=patient.id) + "#loyalty")
