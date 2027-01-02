"""Visit / examination module (Phase 4).

Vital signs, chief complaint, clinical exam, ICD-10/11 diagnoses (working /
secondary / final), and visit completion — which also closes a linked
appointment and mirrors growth measurements into growth_records.
"""
from datetime import datetime

from flask import (
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user
from sqlalchemy import or_

from app.blueprints.visits import visits_bp
from app.extensions import db
from app.i18n import t
from app.models import (
    INVESTIGATION_KINDS,
    ActivityLog,
    Appointment,
    Diagnosis,
    Feedback,
    GrowthRecord,
    Investigation,
    Patient,
    PatientAttachment,
    Service,
    Setting,
    User,
    Visit,
    VisitInvestigation,
    VisitMedication,
    VisitService,
    VitalSigns,
)
from app.utils import whatsapp as wa
from app.utils.decorators import capability_required, client_ip, module_required
from app.utils.paging import paginate
from app.utils import vital_bands
from app.utils.icd import available_versions
from app.utils import phrases
from app.utils.uploads import ATTACHMENT_KINDS, save_document
from app.utils.clock import local_today
from app.utils import order_check as _order_check
from app.models.visit import SIDES as _SIDES

MODULE = "visits"


def _visit_chips(field, user=None):
    """This doctor's quick phrases for a visit field.

    The phrases themselves, the storage format and the doctor-versus-clinic
    fallback all live in ``app.utils.phrases`` now. They used to be spelt out
    in three files, which is how the settings screen came to show the
    signed-in doctor's list under a heading that said "the clinic's".
    """
    return phrases.for_user(user if user is not None else current_user, field)


def _float(name):
    raw = (request.form.get(name) or "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _int(name):
    raw = (request.form.get(name) or "").strip()
    if not raw:
        return None
    try:
        return int(float(raw))
    except ValueError:
        return None


# --------------------------------------------------------------- index -----
def _filtered_visits():
    """الزيارات اللي فلاتر الشاشة بتوصفها.

    *"فى مستشفى بيجلها الاف الزيارات مش طبيعي ان الناس تقعد تدور على
    زيارة."* القايمة كانت صفحات بالترتيب وبس — يعني زيارة من أسبوعين
    لدكتورة معيّنة كانت بتتلاقى بالتقليب.

    فالفلاتر هي التلاتة اللي حد فاكرهم فعلاً: **الطفل** (بالاسم أو رقم
    الملف أو التليفون — نفس البحث اللي في كل شاشة مرضى، مش نسخة تانية
    منه)، **والطبيب**، **والفترة**.

    **وقفل الخصوصية بيفضل فوق الفلاتر، مش جنبها.** طبيب مقفول على
    زياراته بس (`doctor_locked_id`) ما يقدرش يوسّع اللي بيشوفه باختيار
    طبيب تاني من الفلتر: الشرطين بيتجمعوا بـ«و»، و«و» ما بتوسّعش أبداً.
    """
    from app.utils.export import parse_date
    from app.utils.patients import apply_patient_search
    from app.utils.privacy import doctor_locked_id

    query = Visit.query
    locked = doctor_locked_id()
    if locked:
        query = query.filter(or_(Visit.doctor_id == locked,
                                 Visit.doctor_id.is_(None)))

    doctor_id = request.args.get("doctor_id", type=int)
    if doctor_id:
        query = query.filter(Visit.doctor_id == doctor_id)

    start = parse_date(request.args.get("from"))
    end = parse_date(request.args.get("to"))
    # «من ١٥ لـ١» غلطة كتابة مش طلب فاضي — قايمة فاضية هنا شكلها زي
    # «مفيش زيارات»، وده كدب.
    if start and end and start > end:
        start, end = end, start
    if start:
        query = query.filter(Visit.visit_date >= start)
    if end:
        query = query.filter(Visit.visit_date <= end)

    needle = (request.args.get("q") or "").strip()
    if needle:
        query = apply_patient_search(
            query.join(Patient, Visit.patient_id == Patient.id), needle)
    return query


@visits_bp.route("/")
@module_required(MODULE)
def index():
    # The list prints each visit's patient, its diagnoses and whether it was
    # referred out — ``is_referred`` reads ``Visit.referrals``, which was one
    # query per row (25 of a page's 40, 9 Dec 2026) until it came with them.
    from sqlalchemy.orm import selectinload

    from app.utils.appointments import list_doctors

    pagination = paginate(
        _filtered_visits()
        .options(selectinload(Visit.patient),
                 selectinload(Visit.diagnoses),
                 selectinload(Visit.referrals))
        .order_by(Visit.created_at.desc()))
    return render_template(
        "visits/list.html", visits=pagination.items, pagination=pagination,
        doctors=list_doctors(),
        f_q=(request.args.get("q") or "").strip(),
        f_from=request.args.get("from", ""), f_to=request.args.get("to", ""),
        f_doctor=request.args.get("doctor_id", type=int),
        filtered=any(request.args.get(k)
                     for k in ("q", "from", "to", "doctor_id")),
    )


# --------------------------------------------------------------- start -----
@visits_bp.route("/start/<int:patient_id>")
@module_required(MODULE)
def start(patient_id):
    """Create (or reopen) an open visit for a patient and go to the record."""
    patient = db.get_or_404(Patient, patient_id)
    appointment_id = request.args.get("appointment_id", type=int)

    visit = (
        Visit.query.filter_by(patient_id=patient.id, status="open")
        .order_by(Visit.created_at.desc())
        .first()
    )
    if visit is None:
        doctor_id = current_user.id
        if appointment_id:
            appt = db.session.get(Appointment, appointment_id)
            if appt:
                doctor_id = appt.doctor_id
        visit = Visit(
            patient_id=patient.id,
            doctor_id=doctor_id,
            appointment_id=appointment_id,
        )
        db.session.add(visit)
        ActivityLog.record(
            "visit.start", user_id=current_user.id, entity="visit",
            entity_id=None, detail=patient.patient_number, ip_address=client_ip(),
        )
        db.session.commit()
    return redirect(url_for("visits.record", visit_id=visit.id))


# -------------------------------------------------------------- record -----
def _stamp_consultation_start(visit):
    """Mark the consultation as begun, because the doctor just opened it.

    The appointment has carried a ``started_at`` column for a long time and it
    was almost always empty: the only thing that set it was a status button on
    the board, and in a running clinic nobody stops to press it. So the timing
    reports were averaging a field that barely existed.

    Opening the record is the honest moment. It is the doctor's own action, it
    happens exactly when the consultation starts, and nobody at the front desk
    can move it earlier or later.

    Three guards, each for a way the stamp would otherwise lie:

    * **Only the visit's own doctor.** An admin or a colleague opening the
      file to look something up is not the start of a consultation — and with
      the privacy policy off, plenty of people can open it.
    * **Only once.** A doctor opens and closes the screen several times in one
      consultation; the first time is the one that means anything.
    * **Only from a status that precedes it.** A completed appointment
      reopened next week to fix a typo must not be dragged back into today.
    """
    appt = visit.appointment
    if appt is None or appt.started_at is not None:
        return
    if current_user.id != visit.doctor_id:
        return
    if not appt.can_transition_to("in_progress"):
        return
    appt.apply_status("in_progress")
    # Opening the visit is calling them in: the families behind move up.
    from app.utils import queue_turns
    queue_turns.after_change(appt, user_id=current_user.id,
                             lang=getattr(g, "lang", "ar"))
    db.session.commit()


@visits_bp.route("/<int:visit_id>/side-reading/<int:measurement_id>", methods=["POST"])
@module_required(MODULE)
def move_side_reading(visit_id, measurement_id):
    """An old single-box reading moved to the side (eye or ear) the doctor
    says it was — the owner, 8 Dec 2026: «الطبيب ينقلها بإيده». Only this
    child's readings, only from a box the catalogue split; the value, visit
    and time stay (utils/sides)."""
    from app.models import Measurement
    from app.utils import sides
    from app.utils.privacy import can_see_visit

    visit = db.get_or_404(Visit, visit_id)
    if not can_see_visit(visit):
        flash(t("visits.not_yours"), "warning")
        return redirect(url_for("visits.index"))
    row = db.session.get(Measurement, measurement_id)
    side = request.form.get("side")
    if row is not None and row.patient_id == visit.patient_id and sides.move(row, side, current_user.id):
        db.session.commit()
        flash(t("sides.moved", side=t("sides." + side)), "success")
    else:
        flash(t("sides.not_moved"), "warning")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#panel")


@visits_bp.route("/<int:visit_id>/record", methods=["GET", "POST"])
@module_required(MODULE)
def record(visit_id):
    from app.utils.privacy import can_see_visit

    visit = db.get_or_404(Visit, visit_id)
    if not can_see_visit(visit):
        flash(t("visits.not_yours"), "warning")
        return redirect(url_for("visits.index"))

    _stamp_consultation_start(visit)

    if request.method == "POST":
        visit.chief_complaint = (request.form.get("chief_complaint") or "").strip()
        visit.clinical_exam = (request.form.get("clinical_exam") or "").strip()
        visit.plan = (request.form.get("plan") or "").strip()
        visit.notes = (request.form.get("notes") or "").strip()

        _save_vitals(visit)
        _save_panel(visit)
        # SCORAD worked out from its parts (30 Nov) — after the panel, so the
        # finished calculation is what the box holds.
        from app.utils import panels as _panels, scorad as _scorad
        from app.utils.facility import module_enabled as _on
        if _on("panels"):
            _keys = (_panels.for_doctor(visit.doctor)
                     + ([visit.specialty_panel] if visit.specialty_panel else []))
            _scorad.save(visit, request.form, _keys, current_user.id)
            # EASI from its parts (the dermatology review, 2 Dec).
            from app.utils import easi as _easi
            _easi.save(visit, request.form, _keys, current_user.id)
            # Urine ml/kg/h from the amount, the hours and today's weight
            # (the kidney review, 30 Nov).
            from app.utils import per_kg_hour as _pkh
            _pkh.save(visit, _keys, current_user.id)
            # Days of fever from the day it began (the infection review, 9 Dec).
            from app.utils import days_from as _days_from
            _days_from.save(visit, _keys, current_user.id)
            # The post-operative day from the child's latest operation (the
            # surgery review, 10 Dec): day 0 is the day of the operation.
            from app.utils import surgeries as _surgeries
            _surgeries.fill_visit(visit, _keys, current_user.id,
                                  typed=request.form.get("m_" + _surgeries.FIELD))
            # The leg-length difference from each leg, the largest Cobb angle
            # from each curve (the orthopaedics review, 9 Dec).
            from app.utils import from_boxes as _fb
            _fb.save(visit, _keys, current_user.id)
            # JADAS-10 and cJADAS-10 from their parts (the rheumatology
            # review, 9 Dec).
            from app.utils import jadas as _jadas
            _jadas.save(visit, _keys, current_user.id)
            # The AAPD caries-risk factors ticked (1 Dec), kept beside the
            # level the doctor chose.
            from app.utils import caries_risk as _cra
            _cra.save(visit, request.form, _keys, current_user.id)
        # An answer tapped in the heart card (22 Dec 2026): the finding a
        # rule asked for, saved with the rest of the visit.
        answered = []
        for value in request.form.getlist("cardio_answer")[:10]:
            if value:
                from app.utils import cardio_followup as _cf
                got = _cf.record_answer(visit, value, current_user.id)
                if got:
                    answered.append(got)
        # Assessment tools (ب-٤): each one finished is kept as a reading.
        from app.utils import visit_scores
        visit_scores.save(visit, request.form, current_user.id)
        # The ready visits the doctor filled this one from (ب-١) — counted, so
        # the ones used most come first.
        used_vt = [int(x) for x in (request.form.get("visit_templates_used") or "").split(",")
                   if x.strip().isdigit()][:20]
        if used_vt:
            from app.utils import visit_templates
            visit_templates.used(set(used_vt), current_user)
        # And the rest of a ready visit the doctor kept ticked: its tests,
        # the follow-up and what the family is told — only where empty.
        rest = None
        if any(k in request.form for k in ("vt_test", "vt_days", "vt_family")):
            from app.utils import visit_templates
            rest = visit_templates.apply_rest(visit, request.form, current_user)
        ActivityLog.record(
            "visit.update", user_id=current_user.id, entity="visit",
            entity_id=visit.id, ip_address=client_ip(),
        )
        db.session.commit()
        flash(t("visits.saved"), "success")
        if rest and (rest["tests"] or rest["followup"] or rest["family"]):
            flash(t("visit_tpl.rest_done", n=rest["tests"]), "info")
        if answered:
            from app.utils import cardio_followup as _cf
            lang = getattr(g, "lang", "ar")
            flash(t("cardio_ans.saved", what="، ".join(f"{_cf.cond_label(c, lang)} — {v}"
                                                       for c, v in answered)), "success")
            return redirect(url_for("visits.record", visit_id=visit.id) + "#panel")
        return redirect(url_for("visits.record", visit_id=visit.id))

    # Continuity context: what the doctor should see when the patient returns
    # for the follow-up consultation — the recent visits (to follow treatment
    # progress / changes across consultations).
    recent_visits = (
        Visit.query.filter(Visit.patient_id == visit.patient_id,
                           Visit.id != visit.id,
                           Visit.visit_date <= visit.visit_date)
        .order_by(Visit.visit_date.desc(), Visit.id.desc())
        .limit(3).all()
    )
    # Investigations requested in earlier visits that still have no result —
    # the doctor reviews/fills them now, in the consultation.
    #
    # "Still has no result" and not "is in the first state": once the lab
    # bench exists an order sits in `collected` while the sample is on the
    # bench, and asking for `requested` alone dropped exactly the orders a
    # clinic running its own lab is most likely to be waiting on.
    from app.models.visit import INVESTIGATION_OPEN

    pending_investigations = (
        VisitInvestigation.query.filter(
            VisitInvestigation.patient_id == visit.patient_id,
            VisitInvestigation.visit_id != visit.id,
            VisitInvestigation.status.in_(INVESTIGATION_OPEN),
        ).order_by(VisitInvestigation.created_at.desc()).all()
    )
    recent_attachments = (
        PatientAttachment.query.filter(
            PatientAttachment.patient_id == visit.patient_id,
            PatientAttachment.visit_id != visit.id,
        ).order_by(PatientAttachment.created_at.desc()).limit(5).all()
    )
    # Files on this child's record answering nothing yet — what the doctor
    # picks from when the matcher couldn't be sure (a report sent with no
    # caption, a scan taken at the desk).
    linkable_files = (
        PatientAttachment.query.filter(
            PatientAttachment.patient_id == visit.patient_id,
            PatientAttachment.investigation_id.is_(None),
        ).order_by(PatientAttachment.created_at.desc()).limit(20).all()
    )
    procedure_services = (
        Service.query.filter(Service.is_active.is_(True),
                             Service.category.in_(("procedure", "lab", "radiology")))
        .order_by(Service.name).all()
    )
    # What this doctor actually performs, first — and everything else still
    # underneath it. Split by the *visit's* doctor, not by whoever is logged
    # in: reception opening Dr X's visit is choosing from Dr X's list.
    from app.utils import patient_meds as _meds
    from app.utils.doctor_services import split as _split_services
    my_services, other_services = _split_services(visit.doctor, procedure_services)
    # Vaccination snapshot for the visit tab, framed as "what can I give now"
    # (received history + in-stock optional vaccines + out-of-stock suggestions).
    from app.models import Vaccine
    from app.utils.vaccines import visit_vaccine_panel
    vac_panel = visit_vaccine_panel(visit.patient, getattr(g, "lang", "ar"))
    # **Every vaccine, not only the mandatory ones.** The panel suggests what
    # is age-appropriate and in stock; everything else — an optional vaccine
    # given early or late, a travel or rabies dose, a brand the clinic carries
    # for one family — had no way in from this tab at all. The endpoint behind
    # it always accepted any vaccine and any brand; only the dropdown was
    # narrow, so a doctor searching for a trade name here found nothing and
    # had to leave the visit to give a jab.
    from sqlalchemy.orm import selectinload

    from app.models import VaccineBrand

    # The batches come with the brands because the row shows whether each one
    # is in stock, and `brand.stock` sums its batches: without this the tab
    # costs one query per brand on a page a doctor opens all day.
    addable_vaccines = (Vaccine.query
                        .options(selectinload(Vaccine.brands)
                                 .selectinload(VaccineBrand.batches))
                        .filter_by(is_discontinued=False)
                        .order_by(Vaccine.sort_order).all())
    # Medication reconciliation reference: the patient's recent meds.
    from app.utils.meds import recent_medications
    recent_meds = recent_medications(visit.patient_id)
    # أ-١٢ «من البيت من آخر زيارة»: what the family sent from the heart check.
    from app.utils import parents_cards
    home_summary = (parents_cards.visit_summary(visit)
                    if current_user.can("patient_medical") else None)
    # Informed consent, where it is actually needed: what this visit calls for
    # (a procedure, a study, a vaccine) and what the file already has signed.
    from app.utils.consent import (all_statements as consent_statements,
                                   default_guardian, visit_status)
    consent = visit_status(visit)
    consent_guardian = default_guardian(visit.patient)
    # Devices the doctor can run in this visit, with what each one charges —
    # so "book an echo" and "the echo is on the bill" are the same action.
    from app.models import MedicalDevice
    study_devices = []
    for dev in (MedicalDevice.query.filter_by(is_active=True)
                .order_by(MedicalDevice.name).all()):
        svc = next((sv for sv in dev.services if sv.is_active), None)
        charged_row = next((vs for vs in visit.services
                            if svc and vs.service_id == svc.id), None)
        study_devices.append({
            "device": dev, "service": svc,
            "price": (svc.price_for(visit.doctor) if svc else None),
            "charged": charged_row is not None,
            # Already on an invoice? then the cashier has taken it — the study
            # screen says so instead of leaving the doctor to wonder.
            "invoiced": bool(charged_row and charged_row.invoice_id),
            "consumables": [(c.item.display_name(getattr(g, "lang", "ar")), c.quantity)
                            for c in (svc.consumables if svc else []) if c.item],
        })
    # Medicines written in this visit + their safety check (dose for this
    # child's weight/age, and interactions between what's on the list).
    from app.utils.rx_safety import check as rx_check
    med_safety = rx_check(visit.medications, patient=visit.patient,
                          lang=getattr(g, "lang", "ar"))
    # Which of them already printed on a prescription for this visit — so the
    # room list and the prescription read as one thing, not two parallel lists.
    prescribed_names = {(" ".join((it.drug_name or "").split())).lower()
                        for rx in visit.prescriptions for it in rx.items}
    # The same judgement the nurse's station makes, in front of the person who
    # decides. The numbers were already on this screen — a red-tinted input box
    # says "38.7 is high" but not "38.7 is high *for a child this age*", and the
    # age band is the whole point. A doctor who has read the thermometer still
    # benefits from the line that names the rule, and one who is half-way
    # through a busy morning benefits from it more.
    from app.utils.red_flags import assess_visit
    red_flag = assess_visit(visit)
    from app.utils import ai
    # The specialty panel: this visit's own, else the doctor's default. One
    # screen with a panel on it rather than a screen per specialty — see
    # app/utils/panels.py for why.
    from app.utils import cardio as _cardio
    from app.utils import endo as _endo
    from app.utils import neonatal as _neonatal
    from app.utils import immune_vaccines as _immune_vx
    from app.utils import apgar as _apgar
    from app.utils import metabolic as _metabolic
    from app.utils import eyes as _eyes
    from app.utils import sides as _sides
    from app.utils import glasses as _glasses
    from app.utils import peak_flow as _peak
    from app.utils import scorad as _scorad_calc
    from app.utils import easi as _easi_calc
    from app.utils import from_boxes as _from_boxes
    from app.utils import jadas as _jadas_calc
    from app.utils.growth import acfa as _growth_acfa
    from app.utils import blood_care as _blood_care
    from app.utils import caries_risk as _cra_form
    from app.utils import lab_series as _lab_series
    from app.utils import panel_alerts as _panel_alerts
    from app.utils import panels as _panels
    from app.utils import series as _series

    from app.utils.facility import module_enabled

    panel_key, panel_meta = _panels.for_visit(visit, visit.doctor,
                                              getattr(g, "lang", "ar"))

    # Only the panels this doctor works, and only if the clinic uses panels at
    # all. A general paediatric practice gets no section here — not an empty
    # picker, not a disabled control, nothing: the module is what decides
    # whether the ground exists, and the doctor's own list decides what stands
    # on it.
    #
    # A visit already recorded under a panel keeps it in the list even if the
    # doctor no longer works it, because the readings are on the screen and a
    # tab that vanishes from under saved data is how it stops being reachable.
    panel_on = module_enabled("panels")
    mine = _panels.for_doctor(visit.doctor) if panel_on else []
    if panel_on and panel_key and panel_key not in mine:
        mine = mine + [panel_key]

    # GAHAR ICD.10 evidence 4 — the clinic's fall screening, only where the
    # hospital switched it on and wrote its criteria; otherwise nothing.
    from app.utils import fall_screen

    fall_on = fall_screen.on()
    # «طوارئ المستشفى عندنا» — offered only where the hospital runs its own
    # emergency department.
    er_here = module_enabled("emergency")
    from app.utils import patient_patterns
    from app.utils import emergency as _er

    # «عادتك مع التشخيص ده» — the visit's own doctor, his own habits (ج-٣).
    from app.utils import doctor_patterns
    habits = doctor_patterns.for_visit(visit, current_user)
    doctor_patterns.note_shown(visit, current_user, habits)

    return render_template(
        "visits/record.html", visit=visit, recent_visits=recent_visits,
        # «مش في الدليل؟ ضيفه» under the medicine field (ب-١٤).
        quick_add=_quick_add_on(), drug_forms=_drug_forms(),
        er_count=patient_patterns.er_visits(visit.patient_id) if er_here else 0,
        habits=habits,
        fall_on=fall_on, er_here=er_here,
        er_sent=_er.sent_from(visit) if er_here else None,
        **_payer_bits(visit),
        er_services=_er_services() if er_here else [],
        fall_criteria=fall_screen.criteria() if fall_on else [],
        fall_row=fall_screen.for_visit(visit.id) if fall_on else None,
        # A test the lab answers line by line is typed line by line here too
        # — the paper a family brought, by the same form and the same ranges
        # the bench uses — and this visit's numbers drawn against the child's
        # history, whichever of the two wrote them.
        analyte_sheet=_analyte_sheet, visit_curves=_visit_curves(visit),
        # The paper on the order, read by the assistant into that same form —
        # offered only where the clinic switched the assistant on and agreed
        # to send it a child's papers.
        lab_papers=_lab_papers, ai_reads_papers=_ai_reads_papers(),
        # One paper read onto every waiting test (`lab_read.read_many`).
        child_papers=lambda: _child_papers(visit.patient),
        # `ICD.17` — كل طلب بيقول هو مين وليه، واللي ناقص بيتقفل على سطره.
        order_missing=_order_check.missing,
        order_orderer=_order_check.orderer,
        order_needs_confirm=_order_check.needs_confirmation,
        sides=_SIDES,
        can_confirm_orders=User.sees_patients(current_user.role,
                                              current_user.is_practitioner),
        panel_key=panel_key, panel=panel_meta,
        panel_choices=_panels.choices(getattr(g, "lang", "ar")),
        panel_readings=_panels.all_readings(visit),
        # Each field's answer at the child's last visit, beside its box —
        # copied into today's only by the doctor's press, and only for a
        # choice (DOCTOR_EASE_PLAN.md أ-٢).
        panel_last=_panels.last_values(visit), panel_carries=_panels.carries,
        panel_flag_groups=_panels.flag_groups,
        voice_on=Setting.get("voice_dictation", "0") == "1",
        # The doctor's own panel templates, and the shared ones (أ-٣).
        panel_tpls=_panel_tpls(mine),
        score_tools=_score_tools(mine), score_state=_score_state(visit, mine),
        aftercare_state=_aftercare_state(visit),
        # Referral to a doctor (ب-٨): this visit's, and the ones made to
        # whoever is seeing the child now.
        docref=_doctor_referral_state(visit),
        # Ready visits for common complaints (ب-١), and the ready
        # prescriptions one can open with.
        visit_tpls=_visit_tpls(), rx_presets_mine=_rx_presets(),
        rx_repeat_offers=_rx_repeat_offers(visit),
        # Every panel, so picking one from the menu shows its fields at once
        # instead of asking for a save first. See panels.every_panel_for.
        panel_on=panel_on,
        panel_mine=mine,
        # The panel the screen opens on: the one this visit was already
        # recorded under, else this doctor's own default.
        panel_start=(panel_key or _panels.default_for_doctor(visit.doctor)
                     if panel_on else ""),
        # **And whether it starts open at all.**
        #
        # Working a panel and opening every visit on it are two different
        # statements. A doctor who sees newborns sometimes said the first;
        # assuming the second put a neonatology form in front of them for
        # every child with a cough. So the section is there, folded, and one
        # press opens it — asked for as *"عايزه يفتح عادي صفحة الزيارة بتاعتنا
        # عادي ويبقى عنده القالب لو الحالة مطلوبه"*.
        #
        # A visit already recorded under a panel opens on it regardless: the
        # readings are in there, and folding away what somebody wrote is not
        # tidying.
        panel_open=bool(panel_key or (_panels.default_for_doctor(visit.doctor)
                                      if panel_on else "")),
        # A borrowed box (the neurologist's milestones, from the
        # developmental panel) is shown once: by its owner when both are here.
        panel_all=[dict(p, meta=dict(p["meta"], fields=_panels.on_screen(p["meta"].get("fields", []),
                                                                         [k for k in mine if k != p["key"]])))
                   for p in _panels.every_panel_for(visit, visit.vitals, getattr(g, "lang", "ar"))
                   if p["key"] in mine],
        # The tests each panel follows, with this child's newest result beside
        # each — so "order the HbA1c" and "what was his last one" are one look
        # instead of a trip to the patient file and back. Keyed by catalogue
        # id: the panel names its tests by code, and matching a hand-typed
        # name into that list would be the guess the code exists to avoid.
        #
        # Keyed off `mine`, which is already empty when the module is off, so
        # there is no second module check here. A guard no test can tell from
        # its absence is not protection, it is decoration.
        panel_charts={key: _panels.chart_tests(key, getattr(g, "lang", "ar"))
                      for key in mine},
        panel_chart_latest=(_lab_series.latest_by_investigation(visit.patient_id)
                            if mine else {}),
        # The conditions each panel follows, and which of them this child is
        # already on — so a chip that has been pressed says so instead of
        # inviting a second copy of the same problem onto the list.
        panel_conditions={key: _panels.conditions_for(key,
                                                      getattr(g, "lang", "ar"))
                          for key in mine},
        # The case history each specialty keeps for this child — written once
        # and shown on every visit, rather than retyped into each one.
        panel_history=(_panels.history_for(visit.patient_id, mine)
                       if mine else {}),
        panel_problems=(_panels.problems_already_on(visit.patient_id, mine)
                        if mine else set()),
        # What the specialty asked to be warned about, and what actually ran.
        # Two different things, and the screen says which: an alert declared
        # and not implemented shows nothing rather than an all-clear, because
        # "we did not look" and "we looked and it is fine" are different
        # answers and merging them would be the more dangerous one.
        panel_alerts=(_panel_alerts.evaluate(visit.patient_id, mine)
                      if mine else []),
        # ...and what the rest are waiting for, to somebody who can supply it.
        # A clinic that has never written its numbers down is one settings
        # screen away from eleven more alerts, and nothing said so.
        panel_alerts_waiting=(_panel_alerts.waiting(mine)
                              if mine and current_user.is_admin else {}),
        # The last echo/device reading for the fields the catalogue links to
        # one. Shown beside the box and never filled into it: the vitals were
        # taken minutes ago, an echo was taken whenever it was taken.
        panel_last_study=_series.last_study_readings_everywhere(
            visit.patient_id, getattr(g, "lang", "ar")),
        # The two paediatric-cardiology subtractions: arm-to-leg gradient and
        # the pre/post-ductal pair. Computed and shown, never stored — they
        # are a function of readings that *are* stored, and a saved copy would
        # be a second answer able to disagree with the numbers above it.
        cardio=_cardio.read(
            {code: row.value_num
             for code, row in _panels.all_readings(visit).items()},
            visit.patient, visit.visit_date,
            weight_kg=getattr(visit.vitals, "weight_kg", None),
            height_cm=getattr(visit.vitals, "height_cm", None),
            bsa_formula=getattr(_panels.all_readings(visit).get("bsa_formula"),
                                "value_text", None),
            # The coronary Z model: today's choice, else the one this child
            # was last read on, so a follow-up stays on the same model.
            cz_model=_cardio.chosen_model(
                visit.patient_id,
                getattr(_panels.all_readings(visit).get("cz_model"), "value_text", None))),
        # After an intervention: the date the cardiologist wrote (from any
        # visit) and the days since; and the devices the theatre recorded in
        # this child — shown on the heart panel, never written into it.
        # BSA on a panel that names its formula (oncology, 9 Dec: Mosteller).
        panel_bsa=([dict(b, key=k, weight=getattr(visit.vitals, "weight_kg", None),
                         height=getattr(visit.vitals, "height_cm", None))
                    for k in mine for meta in [_panels.panel(k) or {}] if meta.get("bsa")
                    for b in _cardio.bsa(getattr(visit.vitals, "weight_kg", None),
                                         getattr(visit.vitals, "height_cm", None), meta["bsa"])]
                   if panel_on else []),
        cardio_after=(_cardio.after_intervention(visit.patient_id, visit.visit_date)
                      if panel_on and "cardiology" in mine else None),
        cardio_next=(_cardio_next(visit.patient_id)
                     if panel_on and "cardiology" in mine else None),
        red_flag=red_flag,
        med_safety=med_safety, prescribed_names=prescribed_names,
        study_devices=study_devices, consent=consent,
        consent_guardian=consent_guardian,
        consent_statements=consent_statements(),
        pending_investigations=pending_investigations,
        recent_attachments=recent_attachments, linkable_files=linkable_files,
        procedure_services=procedure_services, recent_meds=recent_meds,
        home_summary=home_summary,
        parents_card_doors=parents_cards.doors_for(current_user),
        sugar_door=_sugar_door(visit),
        # Medication reconciliation (GAHAR): the child's ongoing medicines and
        # what has already been decided about each at *this* encounter.
        ongoing_meds=_meds.current(visit.patient),
        reviewed_meds=_meds.reviewed_ids(visit.patient, visit),
        meds_reconciled=_meds.reconciled(visit.patient, visit),
        # The laboratory's «then order» suggestions waiting on the doctor.
        reflex_open=_reflex().open_for_visit(visit.id),
        my_services=my_services, other_services=other_services,
        vac_panel=vac_panel, addable_vaccines=addable_vaccines,
        complaint_chips=_visit_chips("complaint"),
        exam_chips=_visit_chips("exam"),
        plan_chips=_visit_chips("plan"),
        # The codes the browser expands as the doctor types: "نورمال" and a
        # space becomes the paragraph they wrote once.
        phrase_codes=phrases.codes(current_user, getattr(g, "lang", "ar")),
        # Only the classifications this machine actually holds. ICD-11 joins
        # the list the moment it is imported, and stays out of it until then.
        icd_versions=available_versions(),
        ai_ready=ai.is_ready(),
        # Both, because the button has two reasons to be absent and they are
        # not the same reason: no provider configured is the clinic's IT, a
        # switch left off is the clinic's policy.
        ai_dx_suggest=ai.is_ready() and ai.dx_suggestion_enabled(),
        # ...and which of the two is closed, for the one line that says so.
        #
        # The screen used to show nothing at all when either gate was shut,
        # reasoning that a doctor mid-consultation can do nothing about
        # either. That is true of a doctor and false of the person who owns
        # the clinic, and it is the owner who goes looking: *"انا مش لاقي
        # اقتراح التشخيص فى الزيارة بالذكاء الصناعي"*. A feature that exists,
        # is switched off by default, and says nothing anywhere about how to
        # switch it on is a feature nobody has.
        #
        # So the note is shown to whoever can actually act on it and to
        # nobody else — the original reasoning, kept, with the audience
        # corrected. `None` means "say nothing".
        ai_dx_off=(None if (ai.is_ready() and ai.dx_suggestion_enabled())
                   or not current_user.is_admin
                   else ("provider" if not ai.is_ready() else "switch")),
        # The age-banded ranges the vitals boxes colour themselves by. Sent
        # rather than written into the template, so this screen and anything
        # on the server that judges a reading are reading the same table.
        # A way into this child's tooth chart, when the clinic does
        # dentistry.
        dental_chart_url=_dental_chart_url(visit),
        # Growth velocity, target height and insulin per kilogram beside
        # the endocrinology panel (29 Nov) — computed, never stored.
        # The panel that asks for them names them (``calcs`` in the catalogue)
        # — the code does not know which specialty that is.
        endo_key=_endo.panel_asking(mine) if panel_on else None,
        endo=(_endo.read(visit) if panel_on and _endo.panel_asking(mine) else None),
        # The newborn panel (2 Dec): the ages — chronological, corrected,
        # gestation at birth, postmenstrual and where Fenton ends — and
        # weight gain in g/kg/day by the exponential model only.
        # The eye panel (8 Dec): each eye's spherical equivalent, and the old
        # single-box readings the doctor moves to an eye by hand.
        eyes_key=_eyes.panel_asking(mine) if panel_on else None,
        eyes_se=(_eyes.read(visit) if panel_on and _eyes.panel_asking(mine) else None),
        # The measurements over the visits (9 Dec): acuity in lines, the
        # spherical equivalent and axial length with their rate a year.
        eyes_trend=(_eyes.trend(visit.patient_id, visit.visit_date) if panel_on and _eyes.panel_asking(mine) else None),
        # The glasses prescription has a sheet of its own (9 Dec): a door to
        # it when this visit wrote a Sph for either eye.
        glasses_ready=(_glasses.read(visit) is not None if panel_on and _eyes.panel_asking(mine) else False),
        # Old single-box readings of a field split by side, per panel — each
        # moved to its side by the doctor (utils/sides, 8 Dec).
        side_old=(_sides.for_visit(visit.patient_id, mine) if panel_on else []),
        neo_key=_neonatal.panel_asking(mine) if panel_on else None,
        # The immunology review (9 Dec): the next IVIG day from the child's
        # own interval, and the CDC table 8-1 row with the live vaccines it
        # names (utils/immune_vaccines).
        immune=(_immune_vx.for_visit(visit.patient_id, mine) if panel_on else None),
        immune_hold=_immune_vx.hold_map(visit.patient_id, getattr(g, "lang", "ar")),
        immune_rows_all=_immune_vx.rows_for(visit.patient_id),
        neo=(_neonatal.read(visit) if panel_on and _neonatal.panel_asking(mine) else None),
        # The genetics and metabolic review (10 Dec): the child's one newborn-
        # screen record — in full by genetics, a summary by the newborn
        # panel — and the centre's emergency plan (utils/metabolic).
        metabolic=(_metabolic.for_visit(visit.patient_id, mine) if panel_on else None),
        apgar_card=(_apgar.for_visit(visit.patient_id, mine) if panel_on else None),
        # Today's PEF as a share of the child's own best (30 Nov) — the
        # panel that asks names it in the catalogue's ``calcs``.
        # SCORAD's parts and result for the boxes the catalogue works out.
        scorad_state=_scorad_calc.state(visit, mine) if panel_on else {},
        easi_state=_easi_calc.state(visit, mine) if panel_on else {},
        # Boxes worked out from other boxes (the orthopaedics review, 9 Dec):
        # for the leg-length difference, which leg is the shorter.
        from_boxes=_from_boxes.for_visit(visit, mine) if panel_on else {},
        jadas_state=_jadas_calc.for_visit(visit, mine) if panel_on else {},
        easi_regions=_easi_calc.REGIONS, easi_signs=_easi_calc.SIGNS,
        easi_sign_values=_easi_calc.SIGN_VALUES, easi_source=_easi_calc.SOURCE,
        easi_bands_source=_easi_calc.BANDS_SOURCE,
        panel_days_since=_panels.days_since,
        # Arm circumference on the WHO curve, 3 to 60 months (1 Dec).
        acfa_state=({code: _growth_acfa(
                        getattr(visit.patient, "gender", None), getattr(visit.patient, "date_of_birth", None),
                        visit.visit_date, row.value_num)
                     for code, row in _panels.all_readings(visit).items()
                     if row.value_num is not None and any(
                         (_panels.field_map(k).get(code) or {}).get("calc") == "acfa" for k in mine)}
                    if panel_on else {}),
        # A family of medicines per kg on the newest weight, where a panel
        # names one (``per_kg_of`` — the chelator, 1 Dec).
        per_kg_of=([dict(meta["per_kg_of"], key=k, rows=_blood_care.per_kg(visit.patient_id, meta["per_kg_of"]["atc"]))
                    for k in mine for meta in [_panels.panel(k) or {}] if meta.get("per_kg_of")]
                   if panel_on else []),
        cra=_cra_form.state(visit, mine, getattr(g, "lang", "ar")) if panel_on else None,
        # The child's operations with their post-operative day (10 Dec).
        surgeries=(_surgeries_for_visit(visit, mine) if panel_on else None),
        # A box's name by its code, for an alert that says which box spoke.
        panel_field_label=lambda code: ((_panels.field_labels().get(code) or {}).get(
            "label_" + getattr(g, "lang", "ar")) or (_panels.field_labels().get(code) or {}).get("label_ar")
            or code),
        scorad_signs=_scorad_calc.SIGNS, scorad_source=_scorad_calc.SOURCE,
        scorad_bands_source=_scorad_calc.BANDS_SOURCE,
        peak_key=_peak.panel_asking(mine) if panel_on else None,
        peak=(_peak.read(visit) if panel_on and _peak.panel_asking(mine) else None),
        # dmft / DMFT counted from the chart, with how it went (29 Nov).
        dental_counts=_dental_counts(visit),
        vital_bands=vital_bands.table(),
        vital_fixed=vital_bands.FIXED,
    )


def _payer_bits(visit):
    """The payer's form for this visit and what on it waits for an approval
    (CONTRACTS_PLAN.md ع-٣, ع-٤) — nothing for a child with no valid card."""
    from app.utils import payer_forms

    card = visit.patient.active_coverage if visit.patient is not None else None
    if card is None or not card.is_valid_on(visit.visit_date):
        return {"payer_forms_here": [], "payer_asks": []}
    return {"payer_forms_here": payer_forms.forms_for(card.payer, "outpatient"),
            "payer_asks": payer_forms.asks_for(visit.patient, visit=visit)}


def _dental_counts(visit):
    """dmft / DMFT as the chart stood on each charted day, up to this visit;
    ``[]`` where the clinic does no dentistry or the child was never charted."""
    from app.models.dental import dmft_history
    from app.utils.facility import module_enabled

    if not module_enabled("dentistry"):
        return []
    return dmft_history(visit.patient_id, upto=visit.visit_date)


def _dental_chart_url(visit):
    """The way into this child's tooth chart, or ``None``.

    ``None`` when the clinic does not do dentistry, so the button is absent
    rather than pointing at a module that answers 404. The chart, the plans
    and the per-tooth history were all built and nothing in the program linked
    to any of them — least of all the screen the doctor is standing on.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("dentistry"):
        return None
    return url_for("dentistry.chart", patient_id=visit.patient_id)


def _visit_clinical_text(visit, anonymize=True):
    """Flatten a visit's saved structured data into plain text for the AI.
    Sends clinical content only; the patient's name is withheld when the AI
    anonymize option is on (age/sex is enough clinical context)."""
    p = visit.patient
    yrs, mos = p.age_parts
    who = "A child" if anonymize else p.full_name
    lines = [f"{who}, {yrs}y {mos}m, {p.gender}."]
    v = visit.vitals
    if v:
        vit = []
        if v.weight_kg:
            vit.append(f"weight {v.weight_kg}kg")
        if v.height_cm:
            vit.append(f"height {v.height_cm}cm")
        if v.head_circ_cm:
            vit.append(f"head circ {v.head_circ_cm}cm")
        if v.temperature_c:
            vit.append(f"temp {v.temperature_c}C")
        if v.pulse_bpm:
            vit.append(f"pulse {v.pulse_bpm}")
        if v.resp_rate:
            vit.append(f"resp {v.resp_rate}")
        if v.spo2:
            vit.append(f"SpO2 {v.spo2}%")
        if vit:
            lines.append("Vitals: " + ", ".join(vit) + ".")
    if visit.chief_complaint:
        lines.append("Chief complaint: " + visit.chief_complaint)
    if visit.clinical_exam:
        lines.append("Examination: " + visit.clinical_exam)
    dx = [d.title for d in visit.diagnoses if d.title]
    if dx:
        lines.append("Diagnoses: " + "; ".join(dx))
    meds = [it.drug_name for rx in getattr(visit, "prescriptions", [])
            for it in rx.items if it.drug_name]
    if meds:
        lines.append("Medications: " + "; ".join(meds))
    invs = [i.name for i in visit.investigations if i.name]
    if invs:
        lines.append("Investigations: " + "; ".join(invs))
    if visit.plan:
        lines.append("Plan: " + visit.plan)
    if visit.notes:
        lines.append("Notes: " + visit.notes)
    return "\n".join(lines)


@visits_bp.route("/<int:visit_id>/ai-summary", methods=["POST"])
@module_required(MODULE)
def ai_summary(visit_id):
    """Draft a concise clinical visit summary from the saved notes, using the
    clinic's configured AI provider. Never auto-saved — it's returned for the
    doctor to review, edit and paste into the notes/plan."""
    from app.utils import ai
    from app.utils.privacy import can_see_visit

    visit = db.get_or_404(Visit, visit_id)
    if not can_see_visit(visit):
        return jsonify({"ok": False, "error": "forbidden"}), 403
    if not ai.is_ready():
        return jsonify({"ok": False, "error": "not_configured"})

    if not (visit.chief_complaint or visit.clinical_exam or visit.diagnoses
            or visit.plan or visit.notes or visit.vitals):
        return jsonify({"ok": False, "error": "empty"})

    lang_name = "Arabic" if getattr(g, "lang", "ar") == "ar" else "English"
    system = (
        f"You are a pediatric clinical scribe. Write a concise, professional visit "
        f"summary in {lang_name} from the structured notes provided, under short "
        f"headings: Chief complaint, Examination, Assessment, Plan. Only use what is "
        f"in the notes — never invent findings, medications, doses or diagnoses. "
        f"This is a draft for the treating doctor to review and edit."
    )
    text = _visit_clinical_text(visit, anonymize=ai.anonymize_enabled())
    res = ai.chat([{"role": "user", "content": text}], system=system,
                  feature="visit_summary")
    if res.get("ok"):
        ActivityLog.record("visit.ai_summary", user_id=current_user.id,
                           entity="visit", entity_id=visit.id, ip_address=client_ip())
        db.session.commit()
    return jsonify(ai.as_json(res))


# ------------------------------------------------------- nurse station -----
@visits_bp.route("/station")
@module_required(MODULE)
def station():
    """Nurse vitals station: today's checked-in queue with a quick vitals entry
    per child, so weight/height/temp/… are captured before the doctor sees them.
    Saving pre-fills the open visit the doctor then continues."""
    from app.models import Appointment

    from app.utils.patients import apply_patient_search
    from app.utils.red_flags import assess

    from app.models import NursingStation

    today = local_today()
    # Which station this screen is standing at. A nurse serving three of eight
    # عيادات was shown all eight and had to find their children in somebody
    # else's list every time.
    #
    # The scope hangs off the **station**, not the nurse: staff rotate, and a
    # preference stored on the person walks off with them the day they cover
    # another shift. The choice is remembered per user only so nobody re-picks
    # it every morning — the switcher on the screen changes it in one press.
    stations = (NursingStation.query.filter_by(is_active=True)
                .order_by(NursingStation.sort_order, NursingStation.id).all())
    asked = request.args.get("station", type=int)
    station = None
    if asked:
        station = next((s for s in stations if s.id == asked), None)
    elif current_user.nursing_station_id:
        station = next((s for s in stations
                        if s.id == current_user.nursing_station_id), None)
    if asked and station is not None and current_user.nursing_station_id != station.id:
        current_user.nursing_station_id = station.id
        db.session.commit()

    appts = (Appointment.query
             .filter(Appointment.appt_date == today,
                     Appointment.status.in_(("waiting", "in_progress")))
             .order_by(Appointment.appt_time)
             .all())
    if station is not None:
        # Rooms, resolved to today's doctors. A station with no rooms yet
        # covers nobody rather than everybody — see the model for why.
        mine = station.doctor_ids_on(today)
        appts = [a for a in appts if a.doctor_id in mine]
    # A nurse looking for one child should not scroll a morning's list. The
    # search narrows what is already here rather than opening the register —
    # somebody not checked in today is not somebody this station can weigh.
    query = (request.args.get("q") or "").strip()
    if query:
        matched = {p.id for p in apply_patient_search(Patient.query, query).all()}
        appts = [a for a in appts if a.patient_id in matched]

    rows = []
    for a in appts:
        v = (Visit.query.filter_by(patient_id=a.patient_id, status="open")
             .order_by(Visit.created_at.desc()).first())
        vitals = v.vitals if v else None
        # Read the moment they are saved rather than when the child's turn
        # comes. The numbers were always in the file; nobody was reading them.
        flag = assess(a.patient, vitals,
                      " ".join(filter(None, [a.reason,
                                             getattr(v, "chief_complaint", "")])))
        rows.append({"appt": a, "patient": a.patient, "visit": v,
                     "vitals": vitals, "flag": flag,
                     "done": bool(vitals and vitals.has_growth)})
    # The ones that should not still be sitting there come first. Nothing is
    # reordered anywhere else — this is a nurse's worklist, not the queue.
    order = {"urgent": 0, "watch": 1}
    rows.sort(key=lambda r: (order.get(r["flag"]["level"], 2),
                             r["appt"].appt_time))
    return render_template("visits/station.html", rows=rows, today=today,
                           q=query, stations=stations, station=station)


@visits_bp.route("/station/<int:appointment_id>/vitals", methods=["POST"])
@module_required(MODULE)
def station_vitals(appointment_id):
    """Record (or update) a waiting child's vitals from the nurse station.

    Reuses the open visit if one exists (so the doctor continues the same
    encounter) or opens one attached to the appointment; then upserts vitals via
    the shared helper, which also mirrors the growth measurements."""
    from app.models import Appointment

    appt = db.get_or_404(Appointment, appointment_id)
    visit = (Visit.query.filter_by(patient_id=appt.patient_id, status="open")
             .order_by(Visit.created_at.desc()).first())
    if visit is None:
        visit = Visit(patient_id=appt.patient_id, doctor_id=appt.doctor_id,
                      appointment_id=appt.id)
        db.session.add(visit)
        db.session.flush()
    _save_vitals(visit)
    # The nurse hears the story the guardian tells at the scale, and it is
    # usually fuller than the one line booked at reception. Appended rather
    # than replaced: "متابعة" typed a week ago is not wrong, it is just not
    # all of it — and the red-flag read depends on those words.
    typed = (request.form.get("reason") or "").strip()
    if typed and typed != (appt.reason or "").strip():
        appt.reason = typed[:200]
    # The moment the nurse is done — it splits the wait at reception from the
    # wait at the doctor's door, which are two different queues with two
    # different causes. Stamped once: the nurse may correct a weight later,
    # and a correction is not a second visit to the station.
    if appt.vitals_at is None:
        appt.vitals_at = datetime.utcnow()
    ActivityLog.record(
        "visit.vitals_station", user_id=current_user.id, entity="visit",
        entity_id=visit.id, detail=appt.patient.patient_number,
        ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("visits.station_saved", name=appt.patient.display_name(g.get("lang", "ar"))),
          "success")
    return redirect(url_for("visits.station"))


def _save_panel(visit):
    """Store what the specialty panels were given, and only what they describe.

    Every field name is checked against the catalogue before anything is
    written. A form posts names; without that check a crafted request could
    invent a code and the child's file would carry a reading no catalogue
    describes and no screen can label.

    A blank clears the reading rather than leaving the previous one attached.
    Correcting a visit by emptying a box is exactly the moment a stale value
    would survive, and a stale measurement on a chart is worse than a gap
    because a gap is visible.

    **More than one panel per visit.** A doctor may work several — general
    paediatrics with a gastroenterology or a cardiology interest — and a child
    seen once does not come back for a second visit per panel. So every panel
    on the screen is saved, not only the one the tabs happened to be showing
    when the doctor pressed save. Nothing had to change in the database for
    that: `Measurement.panel` already stamps each reading with the panel it
    came from, so the rows say for themselves which panels this visit used.
    `visit.specialty_panel` keeps meaning what it always meant — the panel the
    visit was opened under — and is no longer the whole answer.

    Which panels count as "on the screen" is worked out here and never read
    from the form. The form is the doctor's answers, not the list of questions
    they were allowed to be asked, and a posted list of panels would let a
    crafted request write into a panel this clinic does not use.
    """
    from app.models import Measurement
    from app.utils import panels
    from app.utils.facility import module_enabled

    # A clinic that has switched the module off is not shown these fields at
    # all, so nothing here was answered. Returning is not laziness: the
    # alternative is reading an empty form as "the doctor cleared every box"
    # and deleting readings a clinic can still see the moment it switches the
    # module back on. Off means not asked, never erased.
    if not module_enabled("panels"):
        return

    # The panels whose boxes were on the screen: this doctor's own, plus
    # whatever this visit was already recorded under — a panel dropped from
    # the doctor's list still shows its saved readings, and a save must be
    # able to correct them rather than freezing them.
    #
    # Both halves come from the database. Neither is read from the form, and
    # the posted key below is checked against this list rather than added to
    # it: a request that named a panel would otherwise be a request that
    # granted itself one.
    active = list(panels.for_doctor(visit.doctor))
    stamped = (visit.specialty_panel or "").strip()
    if stamped and panels.panel(stamped) is not None and stamped not in active:
        active.append(stamped)

    chosen = (request.form.get("specialty_panel") or "").strip()[:40]
    if chosen not in active:
        chosen = ""      # a panel this doctor does not work is not one of theirs

    if chosen:
        visit.specialty_panel = chosen
    # else: leave the stamp alone. A visit opened under a panel keeps saying so.

    if not active:
        return

    # code -> (field, panel). The chosen panel is laid down last so that if a
    # clinic ever extends the catalogue with a code two panels share, the panel
    # the doctor was looking at owns it.
    fields = {}
    for key in [k for k in active if k != chosen] + ([chosen] if chosen else []):
        for code, field in panels.field_map(key).items():
            # A borrowed box is the owner's reading, stamped with its panel.
            fields[code] = (field, field.get("borrowed_from") or key)

    existing = {row.code: row for row in
                Measurement.query.filter_by(visit_id=visit.id).all()}

    # The case history each specialty keeps for this child. Saved with the
    # visit because that is where it is edited, but stored against the
    # **patient**: the same text is on the next visit already written.
    for key in active:
        if f"panel_history_{key}" in request.form:
            panels.save_history(visit.patient_id, key,
                                request.form.get(f"panel_history_{key}"),
                                current_user.id)

    # The templates the doctor filled this visit from (أ-٣) — counted, so the
    # ones used most come first next time.
    used = [int(x) for x in (request.form.get("panel_templates_used") or "").split(",")
            if x.strip().isdigit()][:20]
    if used:
        from app.utils import panel_templates
        panel_templates.used(set(used), current_user)

    # A field shown only when another answer calls for it is saved only then
    # — the same rule as on the screen, so a crafted post or a stale box
    # cannot keep «سبب التخدير الكلي» on a visit with no anaesthesia.
    answers = {code: (request.form.get(f"m_{code}") or "").strip() for code in fields}
    for code, (field, key) in fields.items():
        raw = answers[code] if panels.shown(field, answers) else ""
        if field.get("type") == "flag" and raw not in panels.FLAG_VALUES:
            raw = ""        # a symptom is «yes», «no», or not asked — nothing else
        row = existing.get(code)
        if not raw:
            if row is not None:
                db.session.delete(row)
            continue
        if field.get("type") == "number":
            num, outside = panels.check_number(field, _number(raw))
            if outside:
                # Outside the range the clinic called sensible (ق-١): a typo,
                # most likely. Not written; the box keeps what it had.
                lo, hi = outside
                flash(t("panels.out_of_range",
                        field=field.get(f"label_{getattr(g, 'lang', 'ar')}") or field.get("label_ar") or code,
                        low="%g" % lo if lo is not None else "—",
                        high="%g" % hi if hi is not None else "—"), "warning")
                continue
        if row is None:
            row = Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                              code=code, panel=key,
                              recorded_by=current_user.id)
            db.session.add(row)
        row.panel = key
        row.unit = field.get("unit")
        # A number where the catalogue says number, a word where it says word.
        # `_number` returns None for prose rather than zero — the same rule the
        # lab results follow, and for the same reason: zero is a reading.
        if field.get("type") == "number":
            row.value_num = num
            row.value_text = None if row.value_num is not None else raw[:80]
        else:
            row.value_num = None
            row.value_text = raw[:80]


def _save_vitals(visit):
    """Upsert the visit's vitals and mirror growth measurements."""
    vitals = visit.vitals or VitalSigns(visit_id=visit.id)
    vitals.weight_kg = _float("weight_kg")
    vitals.height_cm = _float("height_cm")
    vitals.head_circ_cm = _float("head_circ_cm")
    vitals.temperature_c = _float("temperature_c")
    vitals.pulse_bpm = _int("pulse_bpm")
    vitals.resp_rate = _int("resp_rate")
    vitals.spo2 = _int("spo2")
    vitals.bp_systolic = _int("bp_systolic")
    vitals.bp_diastolic = _int("bp_diastolic")
    vitals.bp_arm = (request.form.get("bp_arm") or "").strip()[:10] or None
    if visit.vitals is None:
        db.session.add(vitals)
        visit.vitals = vitals

    # Mirror weight/height/head into a growth record for this visit.
    if vitals.has_growth:
        gr = GrowthRecord.query.filter_by(visit_id=visit.id).first()
        if gr is None:
            gr = GrowthRecord(patient_id=visit.patient_id, visit_id=visit.id,
                              source="visit")
            db.session.add(gr)
        gr.record_date = visit.visit_date
        gr.weight_kg = vitals.weight_kg
        gr.height_cm = vitals.height_cm
        gr.head_circ_cm = vitals.head_circ_cm
        gr.bmi = vitals.bmi


# ----------------------------------------------------------- diagnoses -----
@visits_bp.route("/<int:visit_id>/diagnoses", methods=["POST"])
@module_required(MODULE)
def add_diagnosis(visit_id):
    visit = db.get_or_404(Visit, visit_id)
    # Bilingual snapshot: the hidden title_ar/title_en come from the ICD pick;
    # a manually-typed title falls back to the visible field.
    title = (request.form.get("title_ar") or request.form.get("title") or "").strip()
    title_en = (request.form.get("title_en") or "").strip()
    if not title:
        flash(t("common.required") + ": " + t("visits.diagnosis"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#dx")

    dx_type = (request.form.get("dx_type") or "working").strip()
    version = (request.form.get("icd_version") or "10").strip()
    db.session.add(Diagnosis(
        visit_id=visit.id,
        code=(request.form.get("code") or "").strip() or None,
        title=title,
        title_en=title_en or None,
        icd_version=version if Diagnosis.valid_version(version) else "10",
        dx_type=dx_type if Diagnosis.valid_type(dx_type) else "working",
    ))
    db.session.commit()
    flash(t("visits.diagnosis_added"), "success")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#dx")


@visits_bp.route("/diagnoses/<int:dx_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_diagnosis(dx_id):
    dx = db.get_or_404(Diagnosis, dx_id)
    visit_id = dx.visit_id
    db.session.delete(dx)
    db.session.commit()
    flash(t("visits.diagnosis_removed"), "info")
    return redirect(url_for("visits.record", visit_id=visit_id) + "#dx")


# -------------------------------------------- investigations (labs/imaging) -
@visits_bp.route("/investigations/search")
@module_required(MODULE)
def investigation_search():
    """Autocomplete for ordering lab tests / imaging in the visit."""
    q = (request.args.get("q") or "").strip()
    kind = (request.args.get("kind") or "").strip()
    if len(q) < 1:
        return jsonify([])
    like = f"%{q}%"
    query = Investigation.query.filter(Investigation.is_active.is_(True)).filter(
        or_(Investigation.name_ar.ilike(like), Investigation.name_en.ilike(like))
    )
    if kind in INVESTIGATION_KINDS:
        query = query.filter(Investigation.kind == kind)
    rows = query.order_by(Investigation.name_ar).limit(15).all()
    # **Does this clinic do it here?** — carried with the pick so the room
    # can mark the order without anybody being asked a question the catalogue
    # has already answered.
    return jsonify([{"id": x.id, "name": x.display_name(), "name_ar": x.name_ar,
                     "name_en": x.name_en or "", "kind": x.kind,
                     "in_house": x.in_house is not False,
                     "category": x.category or ""} for x in rows])


def _reflex():
    from app.utils import lab_reflex

    return lab_reflex


@visits_bp.route("/reflex/<int:hit_id>", methods=["POST"])
@module_required(MODULE)
def reflex_answer(hit_id):
    """The doctor's answer to the laboratory's suggestion: order it, or no."""
    from app.models import LabReflexHit

    hit = db.get_or_404(LabReflexHit, hit_id)
    visit_id = hit.order.visit_id
    if hit.status == "open":
        if request.form.get("answer") == "order":
            placed = _reflex().place(hit.order, hit.rule, current_user,
                                     ordered_by=current_user.id)
            hit.status, hit.new_order_id = "ordered", placed.id
            flash(t("lab_reflex.ordered"), "success")
        else:
            hit.status = "dismissed"
            flash(t("lab_reflex.dismissed"), "success")
        hit.decided_by = current_user.id
        db.session.commit()
    return redirect(url_for("visits.record", visit_id=visit_id) + "#inv")


@visits_bp.route("/<int:visit_id>/investigations", methods=["POST"])
@module_required(MODULE)
def add_investigation(visit_id):
    """Order a lab test / imaging study during the visit."""
    visit = db.get_or_404(Visit, visit_id)
    # Bilingual snapshot: hidden name_ar/name_en come from the catalogue pick;
    # a manually-typed name falls back to the visible field.
    name = (request.form.get("name_ar") or request.form.get("name") or "").strip()
    name_en = (request.form.get("name_en") or "").strip()
    # **The catalogue's own list, not a copy of it.** This read
    # `("lab", "imaging")` after a third kind was added, so a doctor who
    # picked «تشخيصي» in the room got the order filed as a lab — an echo
    # back on the bench, which is the exact bug the third kind was added to
    # fix. The dropdown offers what `INVESTIGATION_KINDS` says; so does this.
    posted = request.form.get("kind")
    kind = posted if posted in INVESTIGATION_KINDS else "lab"
    inv_id = request.form.get("investigation_id", type=int) or None

    # A chip on the specialty panel sends the catalogue id and nothing else,
    # because a button can carry exactly one value — and because the name and
    # the kind are the catalogue's to state, not the browser's. Looked up here
    # rather than posted, which is both the smaller message and the more
    # trustworthy one.
    if inv_id and not name:
        row = db.session.get(Investigation, inv_id)
        if row is not None:
            name = (row.name_ar or "").strip()
            name_en = (row.name_en or "").strip()
            kind = row.kind if row.kind in INVESTIGATION_KINDS else kind
        else:
            inv_id = None

    if not name:
        flash(t("visits.inv_need_name"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#inv")

    # Let the doctor grow the catalogue: a typed-but-unknown test can be saved
    # to the investigations list so it shows up next time (idempotent by name).
    if inv_id is None and request.form.get("add_to_catalog"):
        existing = Investigation.query.filter_by(name_ar=name, kind=kind).first()
        if existing is None:
            existing = Investigation(name_ar=name, name_en=name_en or None,
                                     kind=kind, is_active=True)
            db.session.add(existing)
            db.session.flush()
        inv_id = existing.id

    # **Where it is going to be done**, and in the ordinary case nobody is
    # asked: a test this clinic does not do is written «outside» from the
    # catalogue's own answer. The box on the form is the exception — the
    # family who would rather go elsewhere for something the clinic does
    # have — and it is one press. See `app.utils.labs.goes_outside`.
    from app.utils import labs as _labs

    asked = request.form.get("done_outside")
    catalogue = db.session.get(Investigation, inv_id) if inv_id else None
    outside = _labs.goes_outside(catalogue,
                                 asked=(asked == "1") if asked is not None
                                 else None)
    # `ICD.17` (هـ) — الناحية للأشعة بس، ومن القايمة بس. اللي جاي فاضي
    # بيتساب فاضي ويتقال ناقص على سطر الطلب — مش بيترفض: الطلب الساعة
    # تلاتة الفجر بيتكتب، والبرنامج اللي بيرفضه بيتلفّ حواليه بالورق.
    from app.models.visit import SIDES

    side = (request.form.get("laterality") or "").strip()
    db.session.add(VisitInvestigation(
        visit_id=visit.id, patient_id=visit.patient_id,
        investigation_id=inv_id, kind=kind, name=name, name_en=name_en or None,
        request_notes=(request.form.get("request_notes") or "").strip() or None,
        done_outside=outside,
        outside_place=((request.form.get("outside_place") or "").strip()[:160]
                       or None) if outside else None,
        # (أ) و(و) — **من اللوج، مش من فورم**: صفر كتابة، وما بيتزوّرش.
        ordered_by=current_user.id,
        laterality=side if (kind == "imaging" and side in SIDES) else None,
        # GAHAR DAS.14 (أ) — «special marking for urgent tests». One box;
        # unticked is «nobody said», which the lab reads as routine.
        urgent=True if request.form.get("urgent") == "1" else None,
    ))
    # From «عادتك» (SMART_PATTERNS ج-٣): counted as taken.
    from app.utils import doctor_patterns
    doctor_patterns.note_taken(visit, current_user, request.form, "test", inv_id)
    db.session.commit()
    flash(t("visits.inv_added"), "success")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#inv")


# ------------------------------------------------ medicines in the visit ----
def _search_age_months():
    """The age of the child the search is being run for, when we know it.

    Passed as ``patient_id`` by the screen doing the asking. Absent is a real
    answer — a search with no patient behind it ranks on the text alone, which
    is exactly what it did before.
    """
    from app.models import Patient
    from app.utils.dosing import age_months_of

    patient_id = request.args.get("patient_id", type=int)
    if not patient_id:
        return None
    patient = db.session.get(Patient, patient_id)
    return age_months_of(patient) if patient is not None else None


@visits_bp.route("/drugs/search")
@module_required(MODULE)
def drug_search():
    """Autocomplete for writing a medicine inside the visit (brand or
    ingredient), carrying the dosing rule so the room can check it live.

    Same search the prescription writer uses — see
    :mod:`app.utils.drug_search` for why there is only one of them now.
    """
    from app.utils.drug_search import search_drugs

    return jsonify(search_drugs(request.args.get("q"),
                                age_months=_search_age_months(),
                                lang=getattr(g, "lang", "ar"), limit=12))


@visits_bp.route("/<int:visit_id>/reconcile/<int:med_id>", methods=["POST"])
@module_required(MODULE)
def reconcile_medication(visit_id, med_id):
    """Record the decision taken about one ongoing medicine at this visit.

    Continue is stored like the others rather than skipped. Storing only the
    stops and changes would leave a medicine somebody deliberately continued
    and a medicine nobody looked at with the same trace — nothing — and
    reconciliation is precisely the claim that the whole list was looked at.
    """
    from app.models import PatientMedication
    from app.utils import patient_meds as meds

    visit = db.get_or_404(Visit, visit_id)
    row = db.get_or_404(PatientMedication, med_id)
    if row.patient_id != visit.patient_id:
        flash(t("visits.not_yours"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#meds")

    saved = meds.review(row, (request.form.get("decision") or "").strip(),
                        user=current_user, visit=visit,
                        note=request.form.get("note"))
    flash(t("meds.reviewed") if saved else t("meds.bad_decision"),
          "success" if saved else "danger")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#meds")


@visits_bp.route("/<int:visit_id>/medications", methods=["POST"])
@module_required(MODULE)
def add_medication(visit_id):
    """Write a medicine during the visit. It carries over to the prescription,
    and its dose/interactions are checked against this child on the spot."""
    from app.models import Drug, GenericDrug

    visit = db.get_or_404(Visit, visit_id)
    name = (request.form.get("name") or "").strip()
    drug = db.session.get(Drug, request.form.get("drug_id", type=int)) \
        if request.form.get("drug_id", type=int) else None
    generic_id = request.form.get("generic_id", type=int) or (
        drug.generic_id if drug is not None else None)
    if not name and drug is not None:
        name = drug.label(getattr(g, "lang", "ar"))
    if not name:
        flash(t("visits.med_need_name"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#meds")
    med = VisitMedication(
        visit_id=visit.id, patient_id=visit.patient_id,
        drug_id=drug.id if drug is not None else None,
        generic_id=(generic_id
                    if generic_id and db.session.get(GenericDrug, generic_id)
                    else None),
        name=name,
        dose=(request.form.get("dose") or "").strip() or None,
        frequency=(request.form.get("frequency") or "").strip() or None,
        duration=(request.form.get("duration") or "").strip() or None,
        instructions=(request.form.get("instructions") or "").strip() or None,
    )
    db.session.add(med)
    from app.utils import doctor_patterns
    doctor_patterns.note_taken(visit, current_user, request.form, "drug", med.drug_id)
    db.session.commit()
    # Say it now, in the room: a dose flag or a clash with what's already written.
    from app.utils.rx_safety import check as rx_check
    result = rx_check(visit.medications, patient=visit.patient,
                      lang=getattr(g, "lang", "ar"))
    for line in result["lines"]:
        if line["name"] != med.name:
            continue
        alg = line.get("allergy")
        if alg:
            # The loudest warning in the room: the file says this child reacts
            # to it. Never a block — the doctor decides, knowingly.
            flash(t("allergy.flash_" + alg["level"])
                  .replace("{drug}", med.name)
                  .replace("{allergy}", alg["allergy"]), "danger")
        for w in line["warnings"]:
            flash(f"{med.name}: " + t("drugbook.warn_" + w), "warning")
    for r in result["interactions"]:
        a, b = r.pair_names(getattr(g, "lang", "ar"))
        msg = t("rx.interaction_line").replace("{a}", a).replace("{b}", b)
        if r.note:
            msg += " — " + r.note
        if r.alternative:
            msg += " · " + t("rx.alternative") + ": " + r.alternative
        flash(msg, "danger" if r.severity == "severe" else "warning")
    flash(t("visits.med_added"), "success")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#meds")


@visits_bp.route("/medications/<int:med_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_medication(med_id):
    med = db.get_or_404(VisitMedication, med_id)
    visit_id = med.visit_id
    db.session.delete(med)
    db.session.commit()
    flash(t("visits.med_removed"), "info")
    return redirect(url_for("visits.record", visit_id=visit_id) + "#meds")


@visits_bp.route("/<int:visit_id>/services", methods=["POST"])
@module_required(MODULE)
def add_service(visit_id):
    """Add a chargeable procedure/service performed during the visit."""
    visit = db.get_or_404(Visit, visit_id)
    service = db.session.get(Service, request.form.get("service_id", type=int))
    if service is None:
        flash(t("visits.proc_need"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#proc")
    db.session.add(VisitService(
        visit_id=visit.id, service_id=service.id,
        name=service.display_name(getattr(g, "lang", "ar")),
        quantity=max(request.form.get("quantity", type=int) or 1, 1),
        notes=(request.form.get("notes") or "").strip() or None,
    ))
    ActivityLog.record("visit.add_service", user_id=current_user.id, entity="visit",
                       entity_id=visit.id, detail=service.name, ip_address=client_ip())
    db.session.commit()
    flash(t("visits.proc_added"), "success")
    _warn_if_already_on_a_plan(visit, service)
    return redirect(url_for("visits.record", visit_id=visit.id) + "#proc")


def _warn_if_already_on_a_plan(visit, service):
    """Say so when this work is already billed on an accepted dental plan.

    There are two ways to charge for a filling: a treatment plan, which raises
    one invoice for the agreed total when the family accepts it, and a
    procedure on the visit, which goes on the visit's own bill. Nothing joined
    them. A child on a plan that includes a filling on 55, whose dentist then
    adds "filling, primary tooth" to the visit that did it, is billed for that
    filling twice — and the program said nothing either time.

    **A warning, not a refusal.** It can genuinely be extra work outside the
    plan: a second tooth found on the day, a repair, something the family
    agreed to there and then. The dentist is the one who knows which, and a
    block would have them delete the plan line to get past it, which loses the
    record of what was agreed.
    """
    if not service or not service.id:
        return
    from app.utils.facility import module_enabled

    if not module_enabled("dentistry"):
        return
    from app.models import TreatmentPlan, TreatmentPlanItem

    clash = (TreatmentPlanItem.query
             .join(TreatmentPlan)
             .filter(TreatmentPlan.patient_id == visit.patient_id,
                     TreatmentPlan.status.in_(("accepted", "done")),
                     TreatmentPlanItem.service_id == service.id,
                     TreatmentPlanItem.status != "dropped")
             .first())
    if clash is None:
        return
    where = f" — {clash.tooth}" if clash.tooth else ""
    flash(t("visits.proc_on_a_plan").replace("{what}", service.name + where),
          "warning")


@visits_bp.route("/services/<int:vs_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_service(vs_id):
    vs = db.get_or_404(VisitService, vs_id)
    visit_id = vs.visit_id
    db.session.delete(vs)
    db.session.commit()
    flash(t("visits.proc_removed"), "info")
    return redirect(url_for("visits.record", visit_id=visit_id) + "#proc")


def _interval_message(vaccine, warn):
    """The warning in words, with the dates in it — "too soon" on its own
    leaves the doctor to go and look up when the last one was."""
    return t("vaccinations.interval_warn",
             vaccine=vaccine.display_name(getattr(g, "lang", "ar")),
             dose=warn["previous_dose"], days=warn["days"],
             date=warn["previous_date"].isoformat(), min=warn["minimum"])


@visits_bp.route("/<int:visit_id>/give-vaccine", methods=["POST"])
@module_required(MODULE)
def give_vaccine(visit_id):
    """Administer a vaccine dose during the visit: deduct stock + record the
    dose. Billing is handled automatically by the cashier, which sweeps up
    recently-given uncharged doses — so we never bill here (no double charge).
    """
    from app.models import Vaccine
    from app.utils.vaccines import (administer_dose, chosen_brand,
                                    interval_warning)

    visit = db.get_or_404(Visit, visit_id)
    vaccine = db.session.get(Vaccine, request.form.get("vaccine_id", type=int))
    if vaccine is None:
        flash(t("vaccinations.no_brand"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")

    brand_id = request.form.get("brand_id", type=int)
    req_brand = next((b for b in vaccine.brands if b.id == brand_id), None)
    # Deliberately mixing brands is allowed, but flag it so it's never silent.
    locked, is_locked = chosen_brand(visit.patient_id, vaccine)
    if is_locked and not vaccine.is_seasonal and req_brand and locked and req_brand.id != locked.id:
        lang = getattr(g, "lang", "ar")
        flash(t("vaccinations.brand_mixed_warn", old=locked.display_name(lang),
                new=req_brand.display_name(lang)), "warning")
    # Too soon after the last dose of this same vaccine — the thing that let
    # two doses go into one visit without a word. Read before the record is
    # written, because afterwards "the last dose" is the one being given.
    too_soon = interval_warning(visit.patient_id, vaccine)
    # A live vaccine the CDC table 8-1 row of this child names (the
    # immunology review, 9 Dec): never silently. The button asked first; a
    # post without that answer — an old tab, a script — is sent back with
    # the reason, and an answered one is logged with who answered it.
    from app.utils import immune_vaccines as _immune_vx

    immune = _immune_vx.hold_for(visit.patient_id, vaccine)
    if immune and not request.form.get("immune_confirmed"):
        flash(_immune_vx.message(vaccine, immune, getattr(g, "lang", "ar")), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")
    # A course vaccine (rabies) is given from its course: opened on the card
    # in this same tab, with the protocol the doctor chooses.
    from app.utils import vaccine_protocols

    if vaccine_protocols.protocols_for(vaccine) and not request.form.get("given_outside") \
            and vaccine_protocols.open_course(visit.patient_id, vaccine.id) is None:
        flash(t("vcourse.err_need_protocol"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")
    pv, result = administer_dose(
        visit.patient, vaccine, brand=req_brand,
        dose_number=request.form.get("dose_number", type=int),
        doctor_id=visit.doctor_id or current_user.id,
        given_outside=bool(request.form.get("given_outside")),
    )
    if pv is None:
        flash(t(f"vaccinations.{result}"),
              {"dose_exists": "warning", "all_done": "info"}.get(result, "danger"))
        return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")

    if too_soon:
        flash(_interval_message(vaccine, too_soon), "warning")
    if immune:
        ActivityLog.record("vaccine.immune_confirmed", user_id=current_user.id,
                           entity="patient", entity_id=visit.patient_id,
                           detail=f"{vaccine.code}: " + ", ".join(
                               f["row"]["key"] + "/" + f["level"] for f in immune),
                           ip_address=client_ip())
    ActivityLog.record("visit.give_vaccine", user_id=current_user.id, entity="visit",
                       entity_id=visit.id, detail=f"{vaccine.code}#{pv.dose_number}",
                       ip_address=client_ip())
    db.session.commit()
    # COGS for the consumed dose (W3): Dr 5020 / Cr 1040 at batch cost.
    # Best-effort — a bookkeeping hiccup must never block care.
    try:
        from app.utils import accounting as acct
        acct.post_dose_cogs(pv, user_id=current_user.id)
    except Exception:  # noqa: BLE001
        db.session.rollback()
    flash(t("visits.vac_given"), "success")

    # The message to the family. It used to be written only by the
    # vaccinations screen, so a dose given here — which is where most of them
    # are given — told the parent nothing about the next one.
    from app.utils.vaccine_notify import notify_dose

    _, reason = notify_dose(visit.patient, vaccine, pv.brand, pv.dose_number,
                            pv.given_date, user_id=current_user.id,
                            lang=getattr(g, "lang", "ar"))
    db.session.commit()
    if reason:
        flash(t("crm.not_sent", why=t("crm.reason_" + reason)), "warning")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")


@visits_bp.route("/<int:visit_id>/vaccine-course", methods=["POST"])
@module_required(MODULE)
def vaccine_course_start(visit_id):
    """Open a rabies course from the visit — the bite is seen here, and the
    doctor picks the protocol here (``utils/vaccine_protocols``)."""
    from app.models import Vaccine
    from app.utils import vaccine_protocols

    visit = db.get_or_404(Visit, visit_id)
    vaccine = db.get_or_404(Vaccine, request.form.get("vaccine_id", type=int))
    try:
        course = vaccine_protocols.start(visit.patient, vaccine, request.form, current_user)
    except vaccine_protocols.CourseError as why:
        db.session.rollback()
        flash(t("vcourse.err_" + str(why)), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")
    ActivityLog.record("vaccine.course_start", user_id=current_user.id, entity="visit",
                       entity_id=visit.id, detail=f"{vaccine.code}:{course.protocol}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("vcourse.started"), "success")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")


@visits_bp.route("/<int:visit_id>/plan-dose", methods=["POST"])
@module_required(MODULE)
def plan_dose(visit_id):
    """The doctor sets/updates the expected date of an upcoming dose — their
    schedule wins over the computed one (shows on the tab, prints, reminders)."""
    from datetime import date as _date

    from app.models import Vaccine
    from app.utils.vaccines import plan_dose as _plan

    visit = db.get_or_404(Visit, visit_id)
    vaccine = db.session.get(Vaccine, request.form.get("vaccine_id", type=int))
    dose_number = request.form.get("dose_number", type=int)
    raw = (request.form.get("planned_date") or "").strip()
    try:
        on_date = _date.fromisoformat(raw)
    except ValueError:
        on_date = None
    if vaccine is None or not dose_number or on_date is None:
        flash(t("visits.vac_plan_bad"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")
    row = _plan(visit.patient, vaccine, dose_number, on_date)
    if row is None:
        flash(t("vaccinations.no_brand"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")
    ActivityLog.record("visit.plan_dose", user_id=current_user.id, entity="visit",
                       entity_id=visit.id,
                       detail=f"{vaccine.code}#{dose_number}={on_date.isoformat()}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("visits.vac_plan_saved"), "success")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#vac")


_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")


def _number(raw):
    """A form field as a float, or ``None``.

    ``None`` for blank *and* for anything that is not a number, deliberately.
    A doctor who types "7.2 %" into the value box has said something true and
    the program does not have to guess which half is the number: the text box
    beside it holds exactly that sentence, and a value parsed out of prose is
    a point on a chart nobody checked. Arabic digits are digits («١٢٫٣»).
    """
    raw = (raw or "").strip().translate(_ARABIC_DIGITS)
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _analyte_sheet(order):
    """The lab's lines for this order, or ``[]`` for a test of one number."""
    from app.utils import lab_results

    return lab_results.sheet(order) if lab_results.measured(order) else []


def _lab_papers(order):
    from app.utils import lab_read

    return lab_read.papers(order)


def _child_papers(patient):
    from app.utils import lab_read

    return lab_read.readable_papers(patient)


def _ai_reads_papers():
    from app.utils import ai

    try:
        return bool(ai.get_config().get("enabled")
                    and ai.patient_context_enabled())
    except Exception:          # noqa: BLE001 - a settings read never breaks a visit
        return False


def _visit_curves(visit):
    """The child's curves that have a point from this visit."""
    from app.utils import series

    if visit is None or not visit.investigations:
        return []
    return [c for c in series.curves_for(visit.patient_id, getattr(g, "lang", "ar"))
            if any(p.get("visit_id") == visit.id for p in c["points"])]


@visits_bp.route("/investigations/<int:inv_id>/read-paper", methods=["POST"])
@module_required(MODULE)
def read_paper(inv_id):
    """The assistant reads the paper on this order into the line-by-line
    form — and stops there. The page it returns is the form, filled and
    marked, beside the paper; nothing is written until a person presses save
    (``lab_read``)."""
    from app.models import PatientAttachment
    from app.utils import lab_read, lab_results

    inv = db.get_or_404(VisitInvestigation, inv_id)
    back = url_for("visits.record", visit_id=inv.visit_id) + "#inv"
    lines = lab_results.sheet(inv) if lab_results.measured(inv) else []
    paper = db.session.get(PatientAttachment,
                           request.form.get("attachment_id", type=int) or 0)
    try:
        # A test answered line by line fills its lines; a scan's report or a
        # test of one value fills the report — the same review, either way.
        proposed = (lab_read.read(inv, paper, lines) if lines
                    else lab_read.read_report(inv, paper))
    except lab_read.ReadError as err:
        key = str(err)
        if key.startswith("ai:"):
            from app.utils import ai

            flash(ai.error_sentence(key[3:]), "error")
        else:
            flash(t(f"lab_read.err_{key}"), "error")
        return redirect(back)
    return render_template("visits/read_paper.html", order=inv, paper=paper,
                           lines=lines, proposed=proposed, back=back,
                           save_url=url_for("visits.result_investigation", inv_id=inv.id),
                           is_pdf=lab_read.readable(paper) == "application/pdf")


def _sugar_door(visit):
    """``{"waiting": n}`` when the visit's child has glucose reports from the
    page or the diabetes card asks for them (أ-١٦), else ``None``."""
    try:
        from app.utils import sugar_report as sr

        if not current_user.can("patient_medical"):
            return None
        rows = sr.papers(visit.patient_id)
        if not rows and not sr.asked(visit.patient):
            return None
        return {"waiting": sum(1 for _, done in rows if done is None), "panel": sr.panel_key()}
    except Exception:  # noqa: BLE001 — a door never breaks the visit
        return None


@visits_bp.route("/<int:visit_id>/sugar-report", methods=["GET", "POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def sugar_report(visit_id):
    """«تقرير جهاز السكر» (PARENTS_ONLINE_PLAN.md أ-١٦): the glucose
    device's report the family sent from the child's page, beside the boxes
    for its numbers. The assistant may read them off it; the doctor checks
    and confirms, and only then the time in range goes into this visit's
    panel."""
    from app.models import PatientAttachment
    from app.utils import lab_read
    from app.utils import sugar_report as sr
    from app.utils.facility import module_enabled
    from app.models.sugar_report import FIELDS

    if not module_enabled("panels"):
        abort(404)
    visit = db.get_or_404(Visit, visit_id)
    rows = sr.papers(visit.patient_id)
    chosen = request.values.get("paper", type=int)
    paper, done = next(((a, d) for a, d in rows if a.id == chosen), (None, None))
    if paper is None and rows:
        paper, done = next(((a, d) for a, d in rows if d is None), rows[0])
    here = url_for("visits.sugar_report", visit_id=visit.id, paper=paper.id if paper else None)
    proposed, values = {}, dict(done.values or {}) if done else {}
    if request.method == "POST":
        action = request.form.get("action", "")
        if paper is None:
            abort(400)
        if action == "read":
            try:
                proposed = sr.read(visit.patient, paper)
            except lab_read.ReadError as err:
                key = str(err)
                if key.startswith("ai:"):
                    from app.utils import ai
                    flash(ai.error_sentence(key[3:]), "error")
                else:
                    flash(t(f"lab_read.err_{key}"), "error")
                return redirect(here)
            values = dict(proposed)
        elif action == "confirm":
            typed = {k: request.form.get(k, "") for k in FIELDS}
            from_ai = [k for k in request.form.get("from_ai", "").split(",") if k]
            try:
                sr.confirm(visit, paper, typed, current_user, from_ai=from_ai)
            except sr.ConfirmError as err:
                db.session.rollback()
                flash(t(f"sugar_report.err_{err}"), "warning")
                return redirect(here)
            db.session.commit()
            flash(t("sugar_report.confirmed"), "success")
            return redirect(here)
        else:
            abort(400)
    return render_template("visits/sugar_report.html", visit=visit, rows=rows, paper=paper,
                           done=done, proposed=proposed, values=values, fields=FIELDS,
                           history=sr.history(visit.patient_id), asked=sr.asked(visit.patient),
                           ai_ready=_ai_reads_papers(),
                           is_pdf=bool(paper) and lab_read.readable(paper) == "application/pdf")


def _waiting_orders(patient_id):
    from app.models.visit import INVESTIGATION_OPEN

    return (VisitInvestigation.query
            .filter(VisitInvestigation.patient_id == patient_id,
                    VisitInvestigation.status.in_(INVESTIGATION_OPEN))
            .order_by(VisitInvestigation.created_at.desc()).limit(25).all())


@visits_bp.route("/<int:visit_id>/read-paper-all", methods=["POST"])
@module_required(MODULE)
def read_paper_all(visit_id):
    """One paper — a report the family brought — read by the assistant onto
    every test still waiting for this child, into one page to check and save
    (``lab_read.read_many``). Nothing is written by the reading."""
    from app.models import PatientAttachment
    from app.utils import lab_read
    from app.utils.uploads import save_document

    visit = db.get_or_404(Visit, visit_id)
    back = url_for("visits.record", visit_id=visit.id) + "#inv"
    paper = None
    upload = request.files.get("file")
    if upload is not None and upload.filename:
        stored = save_document(upload)
        if not stored:
            flash(t("visits.att_bad_type"), "warning")
            return redirect(back)
        paper = PatientAttachment(patient_id=visit.patient_id, visit_id=visit.id,
                                  filename=stored, original_name=upload.filename,
                                  kind="result", uploaded_by=current_user.id)
        db.session.add(paper)
        db.session.commit()
    else:
        paper = db.session.get(PatientAttachment, request.form.get("attachment_id", type=int) or 0)
    orders = _waiting_orders(visit.patient_id)
    try:
        proposed = lab_read.read_many(visit.patient, paper, orders)
    except lab_read.ReadError as err:
        key = str(err)
        if key.startswith("ai:"):
            from app.utils import ai

            flash(ai.error_sentence(key[3:]), "error")
        else:
            flash(t(f"lab_read.err_{key}"), "error")
        return redirect(back)
    from app.utils import lab_results

    return render_template("visits/read_paper_all.html", visit=visit, paper=paper,
                           orders=orders, proposed=proposed, back=back,
                           sheets={o.id: (lab_results.sheet(o) if lab_results.measured(o) else [])
                                   for o in orders},
                           is_pdf=lab_read.readable(paper) == "application/pdf")


@visits_bp.route("/<int:visit_id>/save-paper-all", methods=["POST"])
@module_required(MODULE)
def save_paper_all(visit_id):
    """Save what the doctor checked, test by test, through each test's own
    save — the ticked tests only."""
    from app.models import PatientAttachment
    from app.utils import lab_results, labs

    visit = db.get_or_404(Visit, visit_id)
    saved = 0
    first = None
    for raw in request.form.getlist("orders"):
        if not str(raw).isdigit():
            continue
        inv = db.session.get(VisitInvestigation, int(raw))
        if inv is None or inv.patient_id != visit.patient_id:
            continue
        if not request.form.get(f"o{inv.id}_use"):
            continue
        p = f"o{inv.id}_"
        if lab_results.measured(inv):
            entries = {int(k[len(p) + 2:]): v for k, v in request.form.items()
                       if k.startswith(p + "a_") and k[len(p) + 2:].isdigit()}
            if not any((v or "").strip() for v in entries.values()):
                continue
            lab_results.save(inv, entries, user=current_user)
        else:
            value = _number(request.form.get(p + "result_value"))
            text = request.form.get(p + "result_text") or ""
            if value is None and not text.strip():
                continue
            labs.record(inv, value=value, unit=request.form.get(p + "result_unit"),
                        low=_number(request.form.get(p + "result_low")),
                        high=_number(request.form.get(p + "result_high")),
                        text=text, comment=inv.result_comment or "", user=current_user)
        saved += 1
        first = first or inv
    paper = db.session.get(PatientAttachment, request.form.get("attachment_id", type=int) or 0)
    if (first is not None and paper is not None and paper.patient_id == visit.patient_id
            and paper.investigation_id is None):
        # The paper is kept on the first test it answered, where the order's
        # files are read from.
        paper.investigation_id = first.id
    db.session.commit()
    flash(t("lab_read.saved_many", n=saved), "success" if saved else "warning")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#inv")


@visits_bp.route("/investigations/<int:inv_id>/result", methods=["POST"])
@module_required(MODULE)
def result_investigation(inv_id):
    """Record the result text + the doctor's interpretation/comment."""
    from app.utils import labs
    from app.utils.safe_redirect import same_site_path

    inv = db.get_or_404(VisitInvestigation, inv_id)
    from app.utils import lab_results

    if lab_results.measured(inv):
        # Line by line, as the lab writes it — the same values, ranges, flags
        # and critical check, so a CBC typed off a paper draws the same
        # curves as one the hospital's bench wrote.
        entries = {int(k[2:]): v for k, v in request.form.items()
                   if k.startswith("a_") and k[2:].isdigit()}
        lab_results.save(inv, entries, user=current_user,
                         text=request.form.get("result_text") or "")
        inv.result_comment = (request.form.get("result_comment") or "").strip() or None
        db.session.commit()
        flash(t("visits.inv_result_saved"), "success")
        nxt = same_site_path(request.form.get("next"))
        if nxt:
            return redirect(nxt)
        return redirect(request.referrer
                        or (url_for("visits.record", visit_id=inv.visit_id) + "#inv"))
    # **One door.** The doctor typing in what a paper report said and the lab
    # bench writing what it measured are the same act, and they were two
    # copies of it — the half that drifts is always the one that decides
    # whether the order counts as finished, which is what the ward, the
    # results inbox and the bill all read.
    #
    # Blank clears the number and its range with it: a stale value on a curve
    # is worse than a gap, because a gap is visible.
    labs.record(inv,
                value=_number(request.form.get("result_value")),
                unit=request.form.get("result_unit"),
                low=_number(request.form.get("result_low")),
                high=_number(request.form.get("result_high")),
                text=request.form.get("result_text") or "",
                comment=request.form.get("result_comment") or "",
                user=current_user)
    db.session.commit()
    flash(t("visits.inv_result_saved"), "success")
    # The review of a paper the assistant read says where to go back to —
    # its own page was a POST and cannot be returned to.
    nxt = same_site_path(request.form.get("next"))
    if nxt:
        return redirect(nxt)
    # Return to the page the result was entered from (e.g. the follow-up
    # consultation reviewing a previous visit's pending test).
    return redirect(request.referrer or (url_for("visits.record", visit_id=inv.visit_id) + "#inv"))


def _quick_add_on():
    from app.utils import drug_quickadd as dq
    # The box talks to the prescription screens' routes: only for whoever
    # may open them, and whom the clinic lets add.
    return dq.may_add(current_user) and current_user.can_access("prescriptions")


def _drug_forms():
    from app.models.prescription import DRUG_FORMS
    return DRUG_FORMS


@visits_bp.route("/results")
@module_required(MODULE)
def results():
    """The results that came back and nobody has read.

    Everything needed to deal with one is on its row: what was asked for, the
    file itself, how long it has been sitting there — and the family's
    conversation, because the answer to "the film is here" is usually
    something the doctor has to say to them, not a note to themselves.
    """
    from app.utils.privacy import doctor_locked_id
    from app.utils.results_inbox import arrived_unread

    # Reports families sent from their page (أ-٨) are taken in first — at
    # most every five minutes, and never an error on this screen.
    from app.utils import parents_uploads
    parents_uploads.maybe_pull()
    mine = request.args.get("scope", "mine") != "all"
    doctor_id = doctor_locked_id() or (current_user.id if mine else None)
    # An admin or a receptionist has no films of their own to read; showing
    # them an empty list would look broken rather than scoped.
    if not current_user.is_practitioner and not doctor_locked_id():
        doctor_id = None
        mine = False
    rows = arrived_unread(doctor_id=doctor_id)
    from app.utils import lab_share

    return render_template("visits/results.html", rows=rows, mine=mine,
                           lab_share_count=(lab_share.to_see_count(doctor_id)
                                            if lab_share.on() else 0),
                           can_scope=bool(doctor_locked_id() is None
                                          and current_user.is_practitioner))


@visits_bp.route("/investigations/<int:inv_id>/decide", methods=["POST"])
@module_required(MODULE)
def decide_on_result(inv_id):
    """Read the result, decide, tell the family — and write it in the file.

    One action because it is one thought. Splitting it would leave the three
    halves able to disagree: an order marked read with no decision, a message
    sent with nothing recorded, a note in the file the family never heard.
    """
    from app.utils.teleconsult import message_for, record_decision

    order = db.get_or_404(VisitInvestigation, inv_id)
    decision = (request.form.get("decision") or "").strip()
    note = (request.form.get("note") or "").strip() or None
    new_test = {"name": request.form.get("test_name"),
                "kind": request.form.get("test_kind"),
                "notes": request.form.get("test_notes")}

    visit, error = record_decision(
        order, current_user, decision, note=note, new_test=new_test,
        result_text=request.form.get("result_text"),
        result_comment=request.form.get("result_comment"))
    if visit is None:
        flash(t(f"teleconsult.{error}"), "danger")
        return redirect(url_for("visits.results"))

    # Tell the family, from the clinic's number. Best-effort: the record of
    # the decision is the part that must not be lost, and a provider outage
    # must never cost it.
    lang = getattr(g, "lang", "ar")
    body = (request.form.get("message") or "").strip() \
        or message_for(order, decision, note, lang)
    phone = order.patient.contact_phone if order.patient else None
    sent = False
    if body and phone:
        try:
            wa.send(body, phone, patient_id=order.patient_id,
                    user_id=current_user.id)
            sent = True
        except Exception:  # noqa: BLE001 - never lose the record over a send
            pass

    ActivityLog.record("visit.teleconsult", user_id=current_user.id,
                       entity="visit", entity_id=visit.id,
                       detail=f"{decision}:{order.id}", ip_address=client_ip())
    db.session.commit()
    flash(t("teleconsult.recorded" if sent else "teleconsult.recorded_no_send"),
          "success" if sent else "warning")
    return redirect(url_for("visits.results"))


@visits_bp.route("/investigations/<int:inv_id>/attach", methods=["POST"])
@module_required(MODULE)
def attach_to_investigation(inv_id):
    """Tie a file already on the child's record to the order it answers.

    The matcher links what it is sure of and leaves the rest alone; this is
    how a person settles the rest — the report sent with no caption, the film
    the matcher gave to the wrong one of two outstanding orders, the scan
    reception took at the desk. A link made here is signed, so the screen can
    tell a doctor's decision apart from the program's guess.
    """
    inv = db.get_or_404(VisitInvestigation, inv_id)
    att = db.session.get(PatientAttachment,
                         request.form.get("attachment_id", type=int))
    # Only this child's files: an order must never be able to reach across
    # into another patient's record.
    if att is None or att.patient_id != inv.patient_id:
        flash(t("visits.inv_file_not_found"), "danger")
        return redirect(url_for("visits.record", visit_id=inv.visit_id) + "#inv")
    att.investigation_id = inv.id
    att.linked_by = current_user.id
    att.linked_at = datetime.utcnow()
    ActivityLog.record("visit.link_result", user_id=current_user.id,
                       entity="investigation", entity_id=inv.id,
                       detail=str(att.id), ip_address=client_ip())
    db.session.commit()
    flash(t("visits.inv_file_linked"), "success")
    return redirect(request.referrer
                    or (url_for("visits.record", visit_id=inv.visit_id) + "#inv"))


@visits_bp.route("/attachments/<int:att_id>/unlink", methods=["POST"])
@module_required(MODULE)
def unlink_attachment(att_id):
    """Take a file off an order — the match was wrong, or it answered another
    question. The file stays on the child's record; only the link goes."""
    att = db.get_or_404(PatientAttachment, att_id)
    inv = att.investigation
    att.investigation_id = None
    att.linked_by = None
    att.linked_at = None
    ActivityLog.record("visit.unlink_result", user_id=current_user.id,
                       entity="investigation",
                       entity_id=inv.id if inv else None, detail=str(att.id),
                       ip_address=client_ip())
    db.session.commit()
    flash(t("visits.inv_file_unlinked"), "info")
    fallback = (url_for("visits.record", visit_id=inv.visit_id) + "#inv"
                if inv else url_for("patients.view", patient_id=att.patient_id))
    return redirect(request.referrer or fallback)


@visits_bp.route("/investigations/<int:inv_id>/where", methods=["POST"])
@module_required(MODULE)
def move_investigation(inv_id):
    """Here, or somewhere else — said after the order was already written.

    «طلب إيكو، المكان فيه إيكو، بس المريض عايز يعمله بره» is a conversation
    that happens *after* the order exists, and the family changes its mind
    the other way just as often. So this flips, rather than being a decision
    taken once at the moment of ordering and then frozen.

    **Refused once there is an answer.** A result already on the row is a
    result somebody read from a report, and where it was done is then part of
    what happened rather than a plan that can be revised. It would also put
    an answered order back on a bench that has nothing left to do with it.
    """
    inv = db.get_or_404(VisitInvestigation, inv_id)
    if inv.status == "resulted":
        flash(t("visits.inv_where_too_late"), "warning")
        return redirect(url_for("visits.record", visit_id=inv.visit_id) + "#inv")
    inv.done_outside = request.form.get("done_outside") == "1"
    # Cleared when it comes back in-house: the place it *was* going to be done
    # is not a fact about an order being done here, and leaving it behind
    # would print a lab's name on a test drawn in this building.
    inv.outside_place = ((request.form.get("outside_place") or "")
                         .strip()[:160] or None) if inv.done_outside else None
    db.session.commit()
    flash(t("visits.inv_where_saved"), "success")
    return redirect(url_for("visits.record", visit_id=inv.visit_id) + "#inv")


@visits_bp.route("/investigations/<int:inv_id>/side", methods=["POST"])
@module_required(MODULE)
def investigation_side(inv_id):
    """`ICD.17` (هـ) — الناحية على طلب اتكتب من غيرها.

    **على نفس السطر اللي بيقول إنها ناقصة**: اللي شاف الفجوة هو اللي
    بيقفلها، مش بيتبعت لشاشة تانية يدوّر فيها على الطلب.
    """
    from app.utils import order_check

    inv = db.get_or_404(VisitInvestigation, inv_id)
    try:
        order_check.set_side(inv, request.form.get("laterality"))
    except ValueError:
        flash(t("orders.bad_side"), "error")
        return redirect(url_for("visits.record", visit_id=inv.visit_id) + "#inv")
    db.session.commit()
    flash(t("orders.side_saved"), "success")
    return redirect(url_for("visits.record", visit_id=inv.visit_id) + "#inv")


@visits_bp.route("/investigations/<int:inv_id>/confirm", methods=["POST"])
@module_required(MODULE)
def confirm_investigation(inv_id):
    """`ICD.17` (و) — الطبيب بيأكّد طلب حد تاني دخّله.

    واللي دخّله ما يأكّدوش، والمأكّد لازم يكون بيشوف مرضى — الاتنين في
    ``order_check.confirm``، والرفض بيقول السبب.
    """
    from app.utils import order_check

    inv = db.get_or_404(VisitInvestigation, inv_id)
    try:
        order_check.confirm(inv, current_user)
    except PermissionError:
        flash(t("orders.cannot_confirm"), "error")
        return redirect(url_for("visits.record", visit_id=inv.visit_id) + "#inv")
    db.session.commit()
    flash(t("orders.confirmed"), "success")
    return redirect(url_for("visits.record", visit_id=inv.visit_id) + "#inv")


@visits_bp.route("/requests/incomplete")
@module_required(MODULE)
def incomplete_requests():
    """`ICD.17` دليل ٣ — *a process to evaluate the completeness of orders*.

    الطلبات الناقصة في آخر ٣٠ يوم، ولكل واحد إيه اللي ناقص ولينك لزيارته
    — اللي بيراجع بيفتح الزيارة ويقفل الفجوة من هناك.

    **وقفل الخصوصية فوقها**: طبيب مقفول على زياراته بيشوف طلباته بس، زي
    قايمة الزيارات بالظبط.
    """
    from app.utils import order_check
    from app.utils.privacy import doctor_locked_id

    rows = order_check.incomplete(days=30)
    locked = doctor_locked_id()
    if locked:
        rows = [(row, gaps) for row, gaps in rows
                if row.visit is not None
                and row.visit.doctor_id in (None, locked)]
    return render_template("visits/incomplete_requests.html", rows=rows,
                           orderer=order_check.orderer)


@visits_bp.route("/investigations/<int:inv_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_investigation(inv_id):
    inv = db.get_or_404(VisitInvestigation, inv_id)
    visit_id = inv.visit_id
    db.session.delete(inv)
    db.session.commit()
    flash(t("visits.inv_removed"), "info")
    return redirect(url_for("visits.record", visit_id=visit_id) + "#inv")


# ---------------------------------------------- patient file attachments ----
@visits_bp.route("/<int:visit_id>/attachments", methods=["POST"])
@module_required(MODULE)
def upload_attachment(visit_id):
    """Upload a result/report file to the patient's file from the visit."""
    visit = db.get_or_404(Visit, visit_id)
    file = request.files.get("file")
    if not file or not file.filename:
        flash(t("visits.att_need_file"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#files")
    stored = save_document(file)
    if not stored:
        flash(t("visits.att_bad_type"), "warning")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#files")

    kind = request.form.get("kind")
    db.session.add(PatientAttachment(
        patient_id=visit.patient_id, visit_id=visit.id,
        filename=stored, original_name=file.filename,
        kind=kind if kind in ATTACHMENT_KINDS else "report",
        label=(request.form.get("label") or "").strip() or None,
        uploaded_by=current_user.id,
    ))
    db.session.commit()
    flash(t("visits.att_uploaded"), "success")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#files")


@visits_bp.route("/attachments/<int:att_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_attachment(att_id):
    att = db.get_or_404(PatientAttachment, att_id)
    visit_id = att.visit_id
    # The file stays, so «رجّعه» in the record trail brings it back (أ-٥ (٥)).
    db.session.delete(att)
    db.session.commit()
    flash(t("visits.att_removed"), "info")
    fallback = url_for("visits.record", visit_id=visit_id) + "#files" if visit_id else url_for("visits.index")
    return redirect(request.referrer or fallback)


def _survey_unsent(visit, reason):
    """Record that the post-visit survey did not go out, and why.

    The row is returned, not swallowed: a caller that wants to tell the doctor
    "the survey did not go, and here is why" needs the reason, and a caller
    that only wants to know whether anything was sent can read the status.
    """
    from app.models import MessageLog

    log = MessageLog(patient_id=visit.patient_id, body="",
                     to_phone=visit.patient.contact_phone if visit.patient else None,
                     template_type="feedback", status="skipped", error=reason,
                     created_by=getattr(current_user, "id", None))
    db.session.add(log)
    return log


def _send_feedback_survey(visit, force=False):
    """Queue/send a post-visit satisfaction survey.

    Auto path (``force=False``): only when the ``feedback`` type is active and
    no survey exists yet for the visit. Manual path (``force=True``): always,
    reusing the visit's existing survey token if there is one. Returns the
    MessageLog, or None when skipped.
    """
    patient = visit.patient
    if not force and wa.type_is_off("feedback"):
        # Switched off deliberately. A clinic that has simply never opened the
        # templates screen still gets the survey, with the built-in wording —
        # treating "not set up" as "off" is how a clinic ends up never asking
        # a single family how the visit went.
        return _survey_unsent(visit, "type_off")
    phone = patient.contact_phone if patient else None
    if not phone:
        # A file with no number on it. Recorded rather than dropped: "the
        # message after the visit is not generated" was reported as a fault in
        # the program, and this is one of the two things it actually was.
        return _survey_unsent(visit, "missing_phone")

    fb = Feedback.query.filter_by(visit_id=visit.id).first()
    if fb is None:
        fb = Feedback(patient_id=visit.patient_id, visit_id=visit.id,
                      doctor_id=visit.doctor_id, token=Feedback.new_token(),
                      created_by=current_user.id)
        db.session.add(fb)
    elif not force:                                        # already sent
        return None

    # {link} depends on the survey delivery mode: the built-in page, an
    # external form (Google Form — works when the program is LAN-only), or
    # nothing (inline mode: the questions ride inside the message itself and
    # the patient just replies on WhatsApp). One sender for a visit and a
    # stay alike, so the two cannot drift (``utils/feedback.deliver``).
    from app.utils.feedback import deliver
    return deliver(fb, patient, doctor=visit.doctor, user_id=current_user.id,
                   lang=getattr(g, "lang", "ar"))


@visits_bp.route("/<int:visit_id>/send-survey", methods=["POST"])
@module_required(MODULE)
def send_survey(visit_id):
    """Manually send (or re-send) the satisfaction survey for a visit."""
    visit = db.get_or_404(Visit, visit_id)
    log = _send_feedback_survey(visit, force=True)
    db.session.commit()
    if log is None:
        flash(t("visits.survey_no_phone"), "warning")
    elif log.status == "skipped":
        # No number on the file, or a family that asked not to be messaged —
        # two different things, and the screen used to call both "no phone".
        flash(t("crm.not_sent", why=t("crm.reason_" + (log.error or "missing_phone"))),
              "warning")
    elif log.status == "link":
        flash(t("visits.survey_link_ready"), "success")
    else:
        flash(t("visits.survey_sent"), "success")
    return redirect(request.referrer or url_for("visits.view", visit_id=visit.id))


# ------------------------------------------------- nursing and referral -----
@visits_bp.route("/<int:visit_id>/nurse-instructions", methods=["POST"])
@module_required(MODULE)
def nurse_instructions(visit_id):
    """What the doctor wants nursing to do with this child.

    Written in the room and read at the station. It was being called across a
    corridor — which is how an instruction reaches the wrong child, or nobody.
    """
    visit = db.get_or_404(Visit, visit_id)
    visit.nurse_instructions = (request.form.get("nurse_instructions")
                                or "").strip() or None
    ActivityLog.record("visit.nurse_instructions", user_id=current_user.id,
                       entity="visit", entity_id=visit.id, ip_address=client_ip())
    db.session.commit()
    flash(t("visits.nurse_saved"), "success")
    return redirect(request.referrer or url_for("visits.record", visit_id=visit.id))


def _a_date(raw):
    """A ``YYYY-MM-DD`` from a form field that was present.

    **Three answers, because the form has three things to say**, and the first
    version of this had two — which quietly deleted a date every time the
    safety-net box was saved on its own:

    * a date        — the person picked one
    * ``""``        — the person **emptied the box**, which is an instruction
    * ``None``      — unreadable, so leave what is there alone

    The fourth case, *the form did not carry this field at all*, is not this
    function's to answer: the caller sees ``request.form.get`` return ``None``
    before it gets here, and that is a different fact from an empty box.
    """
    said = (raw or "").strip()
    if not said:
        return ""
    try:
        return datetime.strptime(said, "%Y-%m-%d").date()
    except ValueError:
        return None


@visits_bp.route("/<int:visit_id>/followup", methods=["POST"])
@module_required(MODULE)
def followup(visit_id):
    """What the family was told on the way out — GAHAR ICD.05 evidence 5.

    > *"The plans of care and **follow-up instructions** are recorded in the
    > patient's medical records."*

    **Its own action, like the nursing instruction beside it**, and for the
    same reason: it leaves the room with the family whether or not anybody
    remembers to press Save on the consultation. It also books nothing — the
    date is what the doctor asked for, and whether an appointment exists for
    it is reception's answer, read back from the appointment book rather than
    written here twice.
    """
    from app.utils import followup as followups

    visit = db.get_or_404(Visit, visit_id)
    # **A field the form did not carry is not a field somebody emptied.** The
    # consultation screen has several forms on it and only one of them holds
    # the date, so reading an absent field as a blank deleted the follow-up
    # date every time the safety net was saved by itself.
    raw_due = request.form.get("followup_due")
    followups.record(visit,
                     due=None if raw_due is None else _a_date(raw_due),
                     instructions=request.form.get("followup_instructions"))
    ActivityLog.record("visit.followup", user_id=current_user.id,
                       entity="visit", entity_id=visit.id,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("followup.saved"), "success")
    return redirect(request.referrer
                    or url_for("visits.record", visit_id=visit.id))


@visits_bp.route("/followups")
@module_required(MODULE)
def followups():
    """The children a doctor asked back who have not been seen.

    **The half that makes the instruction worth recording.** «اتحجزله ٣ مواعيد
    وما جاش في ولا واحد» was answerable from two tables nothing joined, so it
    was answered by nobody. Read-only and pressed by nobody: what the clinic
    *says* to those families is `utils/no_show` and `utils/recall`, both of
    which a person presses.
    """
    from app.utils import followup as followups_util

    rows = followups_util.outstanding()
    return render_template("visits/followups.html", rows=rows,
                           states=followups_util.by_visit(rows))


@visits_bp.route("/<int:visit_id>/refer", methods=["POST"])
@module_required(MODULE)
def refer(visit_id):
    """Send this child to emergency, and say so on every screen that lists them.

    Recorded rather than remembered. The child leaves mid-encounter, and a
    visit that simply stops reads as a consultation somebody abandoned — the
    one record that has to survive the panic is where they went and why.

    Reversible, because a referral written on the wrong child is a thing that
    happens in exactly the minutes this button is pressed in.
    """
    from app.models.referral import KINDS as REFERRAL_KINDS, REFERRAL
    from app.utils import referrals as refs

    from app.utils import emergency as er
    from app.utils.facility import module_enabled

    visit = db.get_or_404(Visit, visit_id)
    if request.form.get("undo"):
        # Sent to our own emergency department: undone only while nobody
        # there has touched the child.
        if module_enabled("emergency") and not er.take_back(visit):
            db.session.rollback()
            flash(t("visits.er_started"), "warning")
            return redirect(request.referrer or url_for("visits.record", visit_id=visit.id))
        # **إلغاء مش مسح** على الجدول الجديد؛ والأعمدة القديمة بتتفضّى
        # زي ما كانت، علشان إحالة قديمة اتلغت تختفي زي الأول بالظبط.
        row = refs.latest_for_visit(visit.id)
        if row is not None:
            refs.cancel(row)
        visit.referred_at = None
        visit.referred_to = None
        visit.referral_note = None
        db.session.commit()
        flash(t("visits.referral_undone"), "info")
        return redirect(request.referrer or url_for("visits.record", visit_id=visit.id))

    # **خانتين بس عند الزرار، والباقي بعدين.**
    #
    # دليل ٤ بيطلب تمن بنود على الورقة — بس مش كلهم لازم يتكتبوا في
    # اللحظة اللي بيتبعت فيها طفل لطوارئ. اللي لازم دلوقتي: راح فين
    # وليه. والباقي (النقل · المراقبة · الحالة) بيتكتب من نفس الصف بعد
    # دقيقة، واللي بيقرا بيشوف ناقص إيه بالاسم.
    kind = (request.form.get("kind") or REFERRAL).strip()
    reason = (request.form.get("referral_note") or "").strip()
    sent_to = (request.form.get("referred_to") or "").strip() or None
    if kind == ER_TREATMENT and module_enabled("emergency"):
        return _send_for_treatment(visit, reason)
    if not reason:
        flash(t("referrals.reason_required"), "error")
        return redirect(request.referrer or url_for("visits.record", visit_id=visit.id))
    if kind == "in_house" and module_enabled("emergency"):
        # Not a referral paper to another hospital (ACT.14): the child goes
        # downstairs, and the department sees them on its own list with the
        # reason. The visit is marked on every screen the same way.
        attendance = er.send_from_clinic(visit, reason, user=current_user)
        visit.referred_at = datetime.utcnow()
        visit.referred_to = None
        visit.referral_note = reason
        ActivityLog.record("visit.refer_er", user_id=current_user.id, entity="visit",
                           entity_id=visit.id, detail=str(attendance.id),
                           ip_address=client_ip())
        db.session.commit()
        flash(t("visits.er_sent_ok"), "warning")
        return redirect(request.referrer or url_for("visits.record", visit_id=visit.id))
    if kind not in REFERRAL_KINDS:
        kind = REFERRAL

    refs.refer(visit.patient, reason, kind=kind, user=current_user,
               visit=visit, sent_to=sent_to)
    ActivityLog.record("visit.refer", user_id=current_user.id, entity="visit",
                       entity_id=visit.id, detail=sent_to or "",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("visits.referred_ok"), "warning")
    return redirect(request.referrer or url_for("visits.record", visit_id=visit.id))


#: «علاج بس في الطوارئ» — a session, an injection, a dressing, and home.
ER_TREATMENT = "in_house_treatment"


def _er_services():
    """What the emergency department gives — the same list its own order
    form offers (everything but consultations, follow-ups and vaccines)."""
    from app.models import Service

    # By type *and* by category: a «كشف» whose type was left at «other» is
    # still a consultation by its category.
    rows = Service.query.filter(Service.is_active.is_(True)).order_by(Service.name).all()
    return [s for s in rows
            if s.kind not in ("consultation", "followup", "vaccination")
            and s.category not in ("consultation", "booking", "vaccination_fee")]


def _send_for_treatment(visit, reason):
    """«حوّلت طفل لجلسة نفس في الطوارئ»: the child arrives in the department
    marked «علاج بس», with the treatment already written as this doctor's
    order — so the nurse there sees what to give, not just a reason.

    The department's own rules stay: the child is triaged there like anyone
    else, and the order is given and charged there (not on this visit's
    bill, so nothing is charged twice).
    """
    from app.models import Service
    from app.utils import emergency as er
    from app.utils import emergency_orders as eo

    back = request.referrer or url_for("visits.record", visit_id=visit.id)
    service = db.session.get(Service, request.form.get("er_service_id", type=int) or 0)
    if service is None or service not in _er_services():
        flash(t("visits.er_treatment_pick"), "error")
        return redirect(back)
    detail = (request.form.get("er_detail") or "").strip()
    why = reason or service.name
    attendance = er.send_from_clinic(visit, why, user=current_user, treatment_only=True)
    try:
        eo.write(attendance, current_user, service=service, note=detail or None)
    except eo.NotADoctor:
        # Sent all the same; whoever is there writes what to give.
        flash(t("visits.er_treatment_no_order"), "warning")
    visit.referred_at = datetime.utcnow()
    visit.referred_to = None
    visit.referral_note = why
    ActivityLog.record("visit.refer_er", user_id=current_user.id, entity="visit",
                       entity_id=visit.id, detail=f"{attendance.id} {service.name}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("visits.er_treatment_ok", what=service.name), "warning")
    return redirect(back)


@visits_bp.route("/referrals/<int:referral_id>/describe", methods=["POST"])
@module_required(MODULE)
def referral_describe(referral_id):
    """البنود اللي فضلت من التمانية — بتتكتب من نفس الصف اللي بيقول ناقصة."""
    from app.models import Referral
    from app.utils import referrals as refs

    row = db.get_or_404(Referral, referral_id)
    refs.describe(row,
                  sent_to=request.form.get("sent_to"),
                  transport=request.form.get("transport"),
                  monitoring=request.form.get("monitoring"),
                  condition=request.form.get("condition"))
    ActivityLog.record("referral.describe", user_id=current_user.id,
                       entity="referral", entity_id=row.id,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("common.saved"), "success")
    return redirect(request.referrer or url_for("visits.referrals"))


@visits_bp.route("/referrals/<int:referral_id>/feedback", methods=["POST"])
@module_required(MODULE)
def referral_feedback(referral_id):
    """دليل ٥ — الرد اتسجّل. **وده لسه مش توقيع.**"""
    from app.models import Referral
    from app.utils import referrals as refs

    row = db.get_or_404(Referral, referral_id)
    try:
        refs.answer(row, request.form.get("feedback"), user=current_user)
    except ValueError:
        flash(t("referrals.feedback_required"), "error")
        return redirect(request.referrer or url_for("visits.referrals"))
    ActivityLog.record("referral.feedback", user_id=current_user.id,
                       entity="referral", entity_id=row.id,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("referrals.feedback_saved"), "success")
    return redirect(request.referrer or url_for("visits.referrals"))


@visits_bp.route("/referrals/<int:referral_id>/review", methods=["POST"])
@module_required(MODULE)
def referral_review(referral_id):
    """وده التوقيع — *reviewed, **signed***.

    زرار لوحده لأن اللي بيضغطه غير اللي سجّل الورقة: الاستقبال بيحطّها،
    والطبيب بيقراها.
    """
    from app.models import Referral
    from app.utils import referrals as refs

    row = db.get_or_404(Referral, referral_id)
    try:
        refs.review(row, user=current_user)
    except ValueError:
        flash(t("referrals.nothing_to_review"), "error")
        return redirect(request.referrer or url_for("visits.referrals"))
    ActivityLog.record("referral.review", user_id=current_user.id,
                       entity="referral", entity_id=row.id,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("referrals.signed_ok"), "success")
    return redirect(request.referrer or url_for("visits.referrals"))


# ------------------------------------------------- referral to a doctor -----
def _doctor_referral_state(visit):
    """What the «Referral to a doctor» card needs (DOCTOR_EASE_PLAN.md ب-٨)."""
    from app.utils import referrals as refs
    from app.utils.appointments import list_doctors

    try:
        rows = refs.for_visit(visit.id)
        seeing = visit.doctor_id or current_user.id
        return {
            "rows": rows,
            "booked": {r.id: refs.booking(r) for r in rows if r.to_doctor_id},
            "to_me": [r for r in refs.open_for(visit.patient_id, seeing)
                      if r.visit_id != visit.id],
            "doctors": [d for d in list_doctors() if d.id != visit.doctor_id],
            "outside": refs.external_doctors(),
        }
    except Exception:  # noqa: BLE001 — a side card never breaks the visit
        return None


@visits_bp.route("/<int:visit_id>/refer-doctor", methods=["POST"])
@module_required(MODULE)
def refer_doctor(visit_id):
    """Refer this child to one doctor — inside the clinic, picked from the
    list, or outside it, from the clinic's book (or written in once and
    kept). The reason is required: it is what the other doctor reads first.
    """
    from app.models import User
    from app.utils import referrals as refs
    from app.utils.privacy import can_see_visit

    visit = db.get_or_404(Visit, visit_id)
    if not can_see_visit(visit):
        abort(404)
    back = url_for("visits.record", visit_id=visit.id) + "#docref"
    reason = (request.form.get("reason") or "").strip()
    if not reason:
        flash(t("docref.err_reason"), "error")
        return redirect(back)
    where = request.form.get("where")
    inside = outside = None
    if where == "inside":
        inside = db.session.get(User, request.form.get("to_doctor_id", type=int) or 0)
        if inside is None or not inside.is_active or not User.sees_patients(
                inside.role, inside.is_practitioner):
            flash(t("docref.err_doctor"), "error")
            return redirect(back)
    else:
        picked = request.form.get("external_id", type=int)
        if picked:
            from app.models import ExternalDoctor

            outside = db.session.get(ExternalDoctor, picked)
        else:
            outside = refs.external_doctor(request.form.get("ext_name"),
                                           request.form.get("ext_specialty"),
                                           request.form.get("ext_place"),
                                           request.form.get("ext_phone"))
        if outside is None:
            flash(t("docref.err_doctor"), "error")
            return redirect(back)
        db.session.flush()
    row = refs.refer_to_doctor(visit, reason, user=current_user, to_doctor=inside,
                               external=outside, on_rx=bool(request.form.get("on_rx")))
    db.session.flush()
    ActivityLog.record("visit.refer_doctor", user_id=current_user.id, entity="referral",
                       entity_id=row.id, detail=row.sent_to or "", ip_address=client_ip())
    db.session.commit()
    flash(t("docref.saved"), "success")
    return redirect(back)


def _own_doctor_referral(referral_id):
    from app.models import Referral
    from app.models.referral import DOCTOR

    row = db.get_or_404(Referral, referral_id)
    if row.kind != DOCTOR:
        abort(404)
    if row.visit is not None:
        from app.utils.privacy import can_see_visit

        if not can_see_visit(row.visit):
            abort(404)
    return row


@visits_bp.route("/referrals/<int:referral_id>/doctor", methods=["POST"])
@module_required(MODULE)
def referral_doctor_edit(referral_id):
    """Put the line on the prescription or take it off; or cancel the
    referral (kept, marked cancelled — never deleted)."""
    from app.utils import referrals as refs

    row = _own_doctor_referral(referral_id)
    if not (current_user.is_admin or row.decided_by_id == current_user.id):
        abort(403)
    action = request.form.get("action")
    if action == "rx_on":
        row.on_rx = True
    elif action == "rx_off":
        row.on_rx = False
    elif action == "cancel":
        refs.cancel(row)
    else:
        abort(400)
    ActivityLog.record("referral.doctor_" + action, user_id=current_user.id,
                       entity="referral", entity_id=row.id, ip_address=client_ip())
    db.session.commit()
    flash(t("docref.cancelled" if action == "cancel" else "common.saved"),
          "info" if action == "cancel" else "success")
    target = (url_for("visits.record", visit_id=row.visit_id) + "#docref"
              if row.visit_id else url_for("visits.referrals"))
    return redirect(target)


@visits_bp.route("/referrals/<int:referral_id>/letter")
@module_required(MODULE)
def referral_letter(referral_id):
    """The referral letter on the referring doctor's prescription layout —
    the same letterhead, signature and stamp — in Arabic or English."""
    from app.blueprints.prescriptions.routes import resolve_template
    from app.i18n import get_direction
    from app.utils import referrals as refs

    row = _own_doctor_referral(referral_id)
    lang = request.args.get("lang")
    if lang in ("ar", "en"):
        g.lang, g.direction = lang, get_direction(lang)
    lang = getattr(g, "lang", "ar")
    doctor = row.decided_by or (row.visit.doctor if row.visit else None) or current_user
    visit = row.visit
    diagnoses = []
    if visit is not None:
        finals = visit.final_diagnoses()
        diagnoses = [d.display_title(lang) for d in (finals or visit.diagnoses or [])]
    from app.utils import certificates, rx_repeat

    return render_template("visits/referral_letter.html", row=row, visit=visit,
                           sheet=refs.sheet(row), diagnoses=diagnoses, doc=doctor,
                           age=certificates.age_text(row.patient, lang),
                           weight=rx_repeat.weight_info(row.patient),
                           to_line=refs.doctor_line(row, lang),
                           tpl=resolve_template(doctor), lang=lang)


@visits_bp.route("/referrals")
@module_required(MODULE)
def referrals():
    """`ACT.14` — الورق اللي راح، واللي رجع ومحدّش وقّع عليه.

    **والتنين على شاشة واحدة عن قصد.** «راحت ومحدّش رد» بيبان ناقص من
    بعيد؛ **«رجع رد ومحدّش راجعه» بيبان مكتمل** — وده اللي محتاج حد
    يحطّه قدام عينه.
    """
    from app.utils import referrals as refs

    rows = refs.waiting()
    return render_template("visits/referrals.html", rows=rows,
                           to_me=refs.to_me(current_user.id),
                           unsigned=refs.unsigned(),
                           incomplete=refs.incomplete(),
                           missing=refs.missing)


# ------------------------------------------------------------ complete -----
@visits_bp.route("/<int:visit_id>/complete", methods=["POST"])
@module_required(MODULE)
def complete(visit_id):
    visit = db.get_or_404(Visit, visit_id)
    visit.status = "completed"
    visit.completed_at = datetime.utcnow()

    # Close a linked, still-active appointment.
    if visit.appointment and visit.appointment.status in ("waiting", "in_progress", "scheduled"):
        visit.appointment.apply_status("completed")

    ActivityLog.record(
        "visit.complete", user_id=current_user.id, entity="visit",
        entity_id=visit.id, ip_address=client_ip(),
    )
    log = _send_feedback_survey(visit)  # post-visit survey (if enabled)
    db.session.commit()
    flash(t("visits.completed"), "success")
    # Said here, once, rather than left for somebody to notice a month later
    # that no family has been asked how the visit went.
    if log is not None and log.status == "skipped":
        flash(t("crm.not_sent", why=t("crm.reason_" + (log.error or "type_off"))),
              "warning")
    return redirect(url_for("visits.view", visit_id=visit.id))


# ---------------------------------------------------------------- view -----
@visits_bp.route("/<int:visit_id>")
@module_required(MODULE)
def view(visit_id):
    visit = db.get_or_404(Visit, visit_id)
    return render_template("visits/view.html", visit=visit)


def _rx_repeat_offers(visit):
    """``{problem_id: offer}`` — the last prescription for each long-term
    problem, to repeat from the problem list (DOCTOR_EASE_PLAN.md ب-٢)."""
    from app.utils import rx_repeat

    try:
        return {o["problem"]: o for o in rx_repeat.offers(visit.patient, getattr(g, "lang", "ar"))}
    except Exception:  # noqa: BLE001 — a side offer never breaks the visit
        return {}


def _aftercare_state(visit):
    """What the follow-up card shows about messages to the family (ب-٦)."""
    from app.utils import aftercare as ac
    from app.utils import whatsapp as wa

    try:
        return {"due": ac.pending(visit, ac.DUE), "checkin": ac.pending(visit, ac.CHECKIN),
                "sent": ac.sent(visit)[:6], "checkin_days": ac.checkin_days(),
                "lead_days": ac.due_lead_days(),
                "auto": {k: wa.sends_itself(k) and not wa.type_is_off(k)
                         for k in (ac.DUE, ac.CHECKIN)}}
    except Exception:  # noqa: BLE001 — a side card never breaks the visit
        return None


def _score_tools(panel_keys):
    from app.utils import visit_scores

    return visit_scores.tools_for(panel_keys)


def _score_state(visit, panel_keys):
    from app.utils import visit_scores

    try:
        return visit_scores.state(visit, visit_scores.tools_for(panel_keys),
                                  getattr(g, "lang", "ar"))
    except Exception:  # noqa: BLE001 — a side card never breaks the visit
        return {}


# --------------------------------------------------- ready visits (ب-١) -----
def _visit_tpls():
    from app.utils import visit_templates

    lang = getattr(g, "lang", "ar")
    return [visit_templates.as_dict(r, current_user, lang)
            for r in visit_templates.for_doctor(current_user)]


def _rx_presets():
    from app.blueprints.prescriptions.routes import visible_presets

    try:
        return visible_presets(current_user)
    except Exception:  # noqa: BLE001 — a screen never breaks on a side list
        return []


@visits_bp.route("/visit-templates", methods=["POST"])
@module_required(MODULE)
def visit_template_save():
    """Save the visit's complaint, examination and plan as a ready visit —
    from the visit screen, without leaving it."""
    from app.utils import visit_templates

    data = request.get_json(silent=True) or {}
    # With the rest of the visit when asked: its catalogue tests, what the
    # family was told and the follow-up in days, read from the saved visit.
    rest = {}
    if data.get("with_rest") and data.get("visit_id"):
        visit = db.session.get(Visit, int(data.get("visit_id") or 0))
        if visit is not None:
            rest = visit_templates.rest_of_visit(visit)
    rest["panel"] = data.get("panel_tpl") or None
    try:
        row = visit_templates.save(current_user, data.get("name"), data.get("cc"),
                                   data.get("exam"), data.get("plan"),
                                   preset_id=data.get("preset") or None,
                                   shared=bool(data.get("shared")), rest=rest)
    except visit_templates.TemplateError as err:
        db.session.rollback()
        return jsonify(ok=False, message=t(f"visit_tpl.err_{err}")), 400
    db.session.commit()
    return jsonify(ok=True, template=visit_templates.as_dict(row, current_user,
                                                             getattr(g, "lang", "ar")),
                   message=t("visit_tpl.saved", name=row.name))


@visits_bp.route("/visit-templates/mine", methods=["GET", "POST"])
@module_required(MODULE)
def visit_templates_screen():
    """«الكشوف الجاهزة» — the doctor's own: edit, link a prescription, share,
    delete."""
    from app.models import VisitTemplate
    from app.utils import visit_templates

    if request.method == "POST":
        row = db.session.get(VisitTemplate, request.form.get("id", type=int) or 0)
        if row is None or row.doctor_id != current_user.id:
            abort(404)
        if request.form.get("action") == "delete":
            db.session.delete(row)
            db.session.commit()
            flash(t("visit_tpl.deleted"), "success")
            return redirect(url_for("visits.visit_templates_screen"))
        try:
            visit_templates.update(row, current_user, request.form.get("name"),
                                   request.form.get("cc"), request.form.get("exam"),
                                   request.form.get("plan"),
                                   preset_id=request.form.get("preset", type=int),
                                   shared=request.form.get("shared") == "1",
                                   rest={"tests": request.form.getlist("tests"),
                                         "family": request.form.get("family"),
                                         "days": request.form.get("days"),
                                         "panel": request.form.get("panel_tpl", type=int)})
            db.session.commit()
            flash(t("common.saved"), "success")
        except visit_templates.TemplateError as err:
            db.session.rollback()
            flash(t(f"visit_tpl.err_{err}"), "danger")
        return redirect(url_for("visits.visit_templates_screen"))
    from app.models import Investigation, PanelTemplate
    from app.utils import panels

    lang = getattr(g, "lang", "ar")
    return render_template("visits/visit_templates.html",
                           panel_name=lambda k: (panels.panel(k) or {}).get(
                               "name_en" if lang == "en" else "name_ar") or k,
                           rows=visit_templates.mine(current_user),
                           presets=_rx_presets(),
                           tests=Investigation.query.filter_by(is_active=True)
                           .order_by(Investigation.kind, Investigation.name_ar).all(),
                           panel_tpls=PanelTemplate.query.filter(db.or_(
                               PanelTemplate.doctor_id == current_user.id,
                               PanelTemplate.is_shared.is_(True)))
                           .order_by(PanelTemplate.panel_key, PanelTemplate.name).all())


# --------------------------------------------------- my panel templates -----
def _panel_tpls(keys):
    """``{panel: [{id, name, values, shared, dropped}]}`` for the signed-in
    doctor — what the template buttons above each panel fill."""
    from app.utils import panel_templates

    out = {}
    for key in keys or []:
        rows = panel_templates.for_doctor(current_user, key)
        out[key] = [{"id": r.id, "name": r.name, "values": panel_templates.values(r),
                     "shared": r.doctor_id != current_user.id,
                     "by": r.doctor.display_name(getattr(g, "lang", "ar")) if r.doctor else "",
                     "dropped": panel_templates.dropped(r)} for r in rows]
    return out


@visits_bp.route("/panel-templates", methods=["POST"])
@module_required(MODULE)
def panel_template_save():
    """Save the panel as it stands as one of this doctor's templates —
    from the visit screen, without leaving it (the answers ride in JSON)."""
    from flask import jsonify

    from app.utils import panel_templates

    data = request.get_json(silent=True) or {}
    try:
        row = panel_templates.save(current_user, data.get("panel"), data.get("name"),
                                   data.get("answers") or {}, shared=bool(data.get("shared")))
    except panel_templates.TemplateError as err:
        db.session.rollback()
        return jsonify(ok=False, message=t(f"panel_tpl.err_{err}")), 400
    db.session.commit()
    return jsonify(ok=True, id=row.id, name=row.name,
                   message=t("panel_tpl.saved", name=row.name))


@visits_bp.route("/panel-templates/mine", methods=["GET", "POST"])
@module_required(MODULE)
def panel_templates_screen():
    """«قوالبي» — rename, share or delete the doctor's own panel templates."""
    from app.models import PanelTemplate
    from app.utils import panel_templates, panels

    if request.method == "POST":
        row = db.session.get(PanelTemplate, request.form.get("id", type=int) or 0)
        if row is None or row.doctor_id != current_user.id:
            abort(404)
        action = request.form.get("action")
        if action == "delete":
            db.session.delete(row)
            flash(t("panel_tpl.deleted"), "success")
        else:
            name = (request.form.get("name") or "").strip()[:80]
            if name:
                row.name = name
            row.is_shared = request.form.get("shared") == "1"
            flash(t("common.saved"), "success")
        db.session.commit()
        return redirect(url_for("visits.panel_templates_screen"))
    lang = getattr(g, "lang", "ar")
    rows = panel_templates.mine(current_user)
    return render_template(
        "visits/panel_templates.html", rows=rows,
        panel_name=lambda k: (panels.panel(k) or {}).get("name_en" if lang == "en" else "name_ar") or k,
        values=panel_templates.values, dropped=panel_templates.dropped,
        field_label=lambda k, c: ((panels.field_labels().get(c) or {}).get("label_" + lang)
                                  or (panels.field_labels().get(c) or {}).get("label_ar") or c))


# ----------------------------------------------------- my quick phrases -----
@visits_bp.route("/phrases", methods=["GET", "POST"])
@module_required(MODULE)
def phrases_screen():
    """Each doctor's own shorthand — the phrases and the codes that write them.

    *"طبيب السكر غير طبيب حديثي الولادة، دكتور القلب غير حد تاني، والغدد"*.
    One clinic-wide list is the wrong shape: it grows until finding a sentence
    costs more than typing it, and most of it belongs to somebody else's
    specialty. This screen is the signed-in user's own list; leaving a field
    empty means "use the clinic's", so clearing it is how a doctor goes back
    to the defaults rather than ending up with nothing.

    The clinic's list is edited in settings, by whoever can reach settings.
    This is deliberately not that screen: a doctor should not need the
    settings module to write down the sentence they say forty times a day.
    """
    if request.method == "POST":
        for field in phrases.FIELDS:
            key = phrases.key_for(field)
            setattr(current_user, key,
                    (request.form.get(key) or "").strip() or None)
        db.session.commit()
        flash(t("phrases.saved"), "success")
        return redirect(url_for("visits.phrases_screen"))

    return render_template(
        "visits/phrases.html",
        fields=[{"key": phrases.key_for(f), "name": f,
                 "rows": phrases.for_user(current_user, f),
                 "mine": bool(getattr(current_user, phrases.key_for(f), None))}
                for f in phrases.FIELDS],
    )


@visits_bp.route("/<int:visit_id>/consent", methods=["POST"])
@module_required(MODULE)
def add_visit_consent(visit_id):
    """Record a consent from inside the visit — the room is where the guardian
    is standing when the procedure is about to happen."""
    from app.utils.consent import record

    visit = db.get_or_404(Visit, visit_id)
    guardian = (request.form.get("guardian_name") or "").strip()
    if not guardian:
        flash(t("common.required") + ": " + t("consent.guardian_name"), "danger")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#consent")
    row = record(
        visit.patient, (request.form.get("consent_type") or "general").strip(),
        guardian_name=guardian,
        relation=(request.form.get("guardian_relation") or "").strip() or None,
        id_no=(request.form.get("guardian_id_no") or "").strip() or None,
        notes=(request.form.get("notes") or "").strip() or None,
        user_id=current_user.id, on_date=visit.visit_date)
    ActivityLog.record("consent.add", user_id=current_user.id, entity="patient",
                       entity_id=visit.patient_id, detail=row.consent_type,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("consent.added"), "success")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#consent")


def _charge_study(device, visit):
    """Put the device's service on the visit so the study gets billed.

    Returns the added ``VisitService`` (or None when there's nothing to charge
    or it is already there — a study must never bill the family twice)."""
    if visit is None or device is None:
        return None
    service = next((s for s in device.services if s.is_active), None)
    if service is None:
        return None
    if any(vs.service_id == service.id for vs in visit.services):
        return None
    row = VisitService(
        visit_id=visit.id, service_id=service.id,
        name=service.display_name(getattr(g, "lang", "ar")), quantity=1)
    db.session.add(row)
    return row


# ================================================= device studies (C.2) =====
@visits_bp.route("/studies/new/<int:patient_id>", methods=["GET", "POST"])
@module_required(MODULE)
def study_new(patient_id):
    """Record a manually-entered device study (spirometry/ECG/…) for a patient:
    pick a device and enter its measurement-template values, flagged in/out of
    the normal range."""
    from datetime import datetime as _dt

    from app.models import DeviceStudy, DeviceStudyValue, MedicalDevice

    from app.models import VisitInvestigation
    from app.utils import device_board

    patient = db.get_or_404(Patient, patient_id)
    # A quick registration that already had its one service: the missing
    # details first, where the clinic switched that on
    # (`utils/patient_basics.needs_completion`).
    from app.utils import patient_basics as _basics

    if _basics.needs_completion(patient):
        return redirect(url_for("basics.window_page", patient_id=patient.id,
                                next=request.full_path.rstrip("?")))
    devices = (MedicalDevice.query.filter_by(is_active=True)
               .order_by(MedicalDevice.name).all())
    # **The order this study answers**, when it came from the device board —
    # a study ordered in a visit, the emergency or on a ward round. Its device
    # is the one the clinic set on the test, unless somebody picks another.
    order_id = request.values.get("order_id", type=int)
    order = db.session.get(VisitInvestigation, order_id) if order_id else None
    if order is not None and (order.patient_id != patient.id
                              or order.kind != "diagnostic"):
        order = None
    device_id = request.values.get("device_id", type=int)
    device = db.session.get(MedicalDevice, device_id) if device_id else None
    if device is None and order is not None:
        device = device_board.device_for(order)

    if request.method == "POST" and device is not None:
        try:
            sdate = _dt.strptime((request.form.get("study_date") or "").strip(),
                                 "%Y-%m-%d").date()
        except ValueError:
            sdate = local_today()
        # Attach to the visit it was opened from, else the order's own visit,
        # else the patient's open one.
        visit_id = request.values.get("visit_id", type=int)
        if not visit_id and order is not None:
            visit_id = order.visit_id
        open_visit = db.session.get(Visit, visit_id) if visit_id else None
        if open_visit is None or open_visit.patient_id != patient.id:
            open_visit = (Visit.query.filter_by(patient_id=patient.id, status="open")
                          .order_by(Visit.created_at.desc()).first())
        study = DeviceStudy(
            patient_id=patient.id, device_id=device.id,
            visit_id=open_visit.id if open_visit else None, study_date=sdate,
            # «دول بيتموا بطبيب» — the doctor who did the study, chosen on
            # the form; whoever typed it in when no doctor was chosen.
            performed_by=_study_doctor(),
            conclusion=(request.form.get("conclusion") or "").strip() or None,
            notes=(request.form.get("notes") or "").strip() or None)
        for m in device.measurements:
            raw = (request.form.get(f"value_{m.id}") or "").strip()
            if raw == "":
                continue
            # Kept twice: the sentence as typed, and the number when it is
            # one. `_number` returns None for prose rather than zero — the same
            # rule as a lab result, so "لا يوجد ارتشاح" never becomes a point.
            study.values.append(DeviceStudyValue(
                measurement_id=m.id, name=m.name, unit=m.unit,
                value=raw, value_num=_number(raw),
                normal_low=m.normal_low, normal_high=m.normal_high,
                flag=m.flag(raw)))
        db.session.add(study)
        db.session.flush()
        if order is not None:
            device_board.answer(order, study, user=current_user)
        # Running a device costs money: the study charges its device's service
        # on the visit (once), and the cashier collects it like any other
        # procedure. Nothing is charged twice if the doctor already added it.
        charged = _charge_study(device, open_visit)
        ActivityLog.record("study.create", user_id=current_user.id,
                           entity="device_study", detail=device.name,
                           ip_address=client_ip())
        db.session.commit()
        flash(t("study.saved"), "success")
        if charged is not None:
            flash(t("study.charged").replace("{name}", charged.name), "info")
        return redirect(url_for("visits.study_view", study_id=study.id))

    return render_template("visits/study_new.html", patient=patient,
                           devices=devices, device=device, order=order,
                           visit_id=request.values.get("visit_id", type=int),
                           today=local_today().isoformat(),
                           study_doctors=_study_doctors())


def _study_doctors():
    """Who may be named as having done a device study: the doctors."""
    return (User.query.filter(User.is_active.is_(True),
                              db.or_(User.role == "doctor", User.is_practitioner.is_(True)))
            .order_by(User.full_name).all())


def _study_doctor():
    """The doctor chosen on the form, if they are one; else whoever saved it."""
    chosen = request.form.get("performed_by", type=int)
    if chosen and any(u.id == chosen for u in _study_doctors()):
        return chosen
    return current_user.id


# ======================================== the device studies board =========
@visits_bp.route("/studies/board")
@module_required(MODULE)
def device_board():
    """Every device study ordered and not yet answered — a visit's, the
    emergency's, a ward's — with today's bookings first. See
    `app/utils/device_board.py`."""
    from app.utils import device_board as board
    from app.utils import labs as bench

    rows = board.rows()
    # The search that found several children, or none — listed here with the
    # quick registration beside it.
    from app.models import Patient
    from app.utils.patients import apply_patient_search

    q = (request.args.get("q") or "").strip()[:80]
    found = (apply_patient_search(Patient.query.filter(Patient.is_active.is_(True)), q)
             .order_by(Patient.full_name).limit(20).all() if q else [])
    return render_template("visits/device_board.html", rows=rows, q=q, found=found,
                           beds=bench.beds_of(rows), bench=bench,
                           board=board, now=datetime.utcnow(),
                           # Never a blank page: what was done lately, and —
                           # when nothing waits — why, in the clinic's terms.
                           **board.context())


# The device studies' own list — names, prices, the device each is done on,
# whether it is booked — beside their board, not on the lab's page
# (`labs/catalogue.py`).
@visits_bp.route("/studies/catalogue")
@module_required(MODULE)
def study_catalogue():
    from app.blueprints.labs import catalogue

    return catalogue.page("diagnostic")


@visits_bp.route("/studies/catalogue/add", methods=["POST"])
@module_required(MODULE)
def study_catalogue_add():
    from app.blueprints.labs import catalogue

    return catalogue.add("diagnostic")


@visits_bp.route("/studies/catalogue/<int:test_id>", methods=["POST"])
@module_required(MODULE)
def study_catalogue_edit(test_id):
    from app.blueprints.labs import catalogue

    return catalogue.edit(test_id, kind="diagnostic")


@visits_bp.route("/studies/start")
@module_required(MODULE)
def device_start():
    """A study with no order — the child in front of the echo now: found by
    file number, name or phone, the same search every other desk uses
    («نوحد طريقة البحث»). One child found opens the study's form; several
    are listed to choose from; none offers the quick registration."""
    from app.models import Patient
    from app.utils.patients import apply_patient_search

    q = (request.args.get("q") or request.args.get("number") or "").strip()[:80]
    if not q:
        return redirect(url_for("visits.device_board"))
    exact = (Patient.query.filter(db.or_(Patient.patient_number == q,
                                         Patient.reference_number == q))
             .first())
    if exact is not None:
        return redirect(url_for("visits.study_new", patient_id=exact.id))
    found = (apply_patient_search(Patient.query.filter(Patient.is_active.is_(True)), q)
             .order_by(Patient.full_name).limit(20).all())
    if len(found) == 1:
        return redirect(url_for("visits.study_new", patient_id=found[0].id))
    if not found:
        flash(t("device_board.no_match", q=q), "warning")
    return redirect(url_for("visits.device_board", q=q))


@visits_bp.route("/studies/quick", methods=["POST"])
@module_required(MODULE)
def device_quick():
    """The child is not on file: the same three fields the booking desk and
    the bed map ask, and the study's form opens for them. Their first
    service needs nothing more (`utils/patient_basics`)."""
    from app.models import ActivityLog
    from app.utils.patients import QUICK_REASONS, quick_create

    patient, why = quick_create(request.form.get("full_name"),
                                request.form.get("gender"),
                                request.form.get("date_of_birth"))
    if patient is None:
        db.session.rollback()
        flash(t(QUICK_REASONS[why]), "error")
        return redirect(url_for("visits.device_board",
                                q=request.form.get("full_name") or None))
    ActivityLog.record("patient.create", user_id=current_user.id, entity="patient",
                       entity_id=patient.id, detail=patient.patient_number,
                       ip_address=client_ip())
    db.session.commit()
    return redirect(url_for("visits.study_new", patient_id=patient.id))


@visits_bp.route("/studies/order/<int:order_id>/book", methods=["POST"])
@module_required(MODULE)
def device_book(order_id):
    """Book a study for a day and an hour, with what to do before it — or
    clear the booking."""
    from app.models import VisitInvestigation
    from app.utils import device_board as board
    from app.utils.clock import to_utc

    order = db.get_or_404(VisitInvestigation, order_id)
    when = None
    if request.form.get("clear") != "1":
        try:
            local = datetime.strptime(
                f"{request.form.get('date', '').strip()} "
                f"{request.form.get('time', '').strip()}", "%Y-%m-%d %H:%M")
        except ValueError:
            flash(t("device_board.need_when"), "error")
            return redirect(url_for("visits.device_board"))
        when = to_utc(local)
    try:
        board.book(order, when, request.form.get("note"), user=current_user)
    except ValueError:
        db.session.rollback()
        abort(404)
    db.session.commit()
    flash(t("device_board.booked" if when else "device_board.unbooked"), "success")
    return redirect(url_for("visits.device_board"))


@visits_bp.route("/studies/order/<int:order_id>/done", methods=["POST"])
@module_required(MODULE)
def device_done(order_id):
    """The study was done; its report is written next. Same event as the
    emergency's «اتعمل دلوقتي» — `performed_at`, never a sample time."""
    from app.models import VisitInvestigation
    from app.utils import labs as bench

    order = db.get_or_404(VisitInvestigation, order_id)
    if order.kind != "diagnostic":
        abort(404)
    try:
        bench.perform(order, user=current_user)
    except ValueError:
        db.session.rollback()
        flash(t("imaging.already_reported"), "warning")
        return redirect(url_for("visits.device_board"))
    db.session.commit()
    flash(t("imaging.marked_done"), "success")
    return redirect(url_for("visits.device_board"))


@visits_bp.route("/studies/<int:study_id>")
@module_required(MODULE)
def study_view(study_id):
    from app.models import DeviceStudy
    from app.utils.spirometry import analyse

    from app.models import VisitInvestigation
    from app.utils import lab_critical, lab_results

    study = db.get_or_404(DeviceStudy, study_id)
    # The critical box only where the critical screens exist — a clinic
    # with neither a lab nor a radiology module sees the study as before.
    order = (db.session.get(VisitInvestigation, study.order_id)
             if study.order_id and lab_critical.rooms_on() else None)
    return render_template("visits/study_view.html", study=study,
                           spiro=analyse(study), order=order,
                           may_read=lab_results.reads_results(current_user),
                           doctors=lab_critical.doctor_names() if order else [],
                           critical_late=lab_critical.late_call(order) if order else None)


@visits_bp.route("/studies/<int:study_id>/print")
@module_required(MODULE)
def study_print(study_id):
    """Printable device-study report with a per-print language choice (?lang=)."""
    from app.models import DeviceStudy
    from app.utils.spirometry import analyse

    lang = request.args.get("lang")
    if lang in ("ar", "en"):
        from app.i18n import get_direction
        g.lang = lang
        g.direction = get_direction(lang)
    study = db.get_or_404(DeviceStudy, study_id)
    return render_template("visits/study_print.html", study=study,
                           spiro=analyse(study), today=local_today())


# ============================================================ «مرضايا» =====
def _whose():
    """The doctor this list is for: yourself, or — for an admin — whoever
    they pick. ``(doctor, doctors_to_pick_from)``."""
    from app.utils.appointments import list_doctors

    # The same set the shared picker searches (`main.doctor_search`), so a
    # name it offers is one this list can open.
    doctors = list_doctors()
    if current_user.is_admin:
        chosen = request.args.get("doctor", type=int)
        pick = next((d for d in doctors if d.id == chosen), None)
        return pick or (doctors[0] if doctors else current_user), doctors
    return current_user, []


@visits_bp.route("/mine")
@module_required(MODULE)
@capability_required("patient_medical")
def mine():
    """«مرضايا» — ``utils/my_patients``. A doctor opens on themselves; an
    admin may look at any doctor's list."""
    from app.utils import med_board, my_patients

    doctor, doctors = _whose()
    w = med_board.window(request.args.get("from"), request.args.get("to"),
                         request.args.get("preset"))
    seen = my_patients.last_seen()
    months = request.args.get("months", my_patients.DEFAULT_CHRONIC_MONTHS, type=int)
    search = (request.args.get("q") or "").strip()
    rows = my_patients.followups(doctor.id, search)
    elsewhere = my_patients.found_elsewhere(search) if search and not rows else []
    page = max(1, request.args.get("page", 1, type=int))
    pages = max(1, (len(rows) + my_patients.PER_PAGE - 1) // my_patients.PER_PAGE)
    page = min(page, pages)
    return render_template(
        "visits/mine.html", doctor=doctor, doctors=doctors, w=w,
        presets=med_board.PRESETS, change=med_board.change,
        now=my_patients.figures(doctor.id, w["from"], w["to"]),
        before=my_patients.figures(doctor.id, w["prev_from"], w["prev_to"]),
        children=len(my_patients.mine(doctor.id, seen)),
        followups=rows[(page - 1) * my_patients.PER_PAGE:page * my_patients.PER_PAGE],
        followups_total=len(rows), page=page, pages=pages, search=search,
        elsewhere=elsewhere,
        months=months if months in my_patients.CHRONIC_MONTHS
        else my_patients.DEFAULT_CHRONIC_MONTHS,
        month_choices=my_patients.CHRONIC_MONTHS,
        chronic=my_patients.chronic_unseen(doctor.id, months, seen=seen),
        late=my_patients.late_vaccines(doctor.id, seen=seen),
        top_dx=my_patients.top_diagnoses(doctor.id, w["from"], w["to"]),
        top_rx=my_patients.top_drugs(doctor.id, w["from"], w["to"]))


@visits_bp.route("/mine/called/<int:visit_id>", methods=["POST"])
@module_required(MODULE)
@capability_required("patient_medical")
def mine_called(visit_id):
    """"We rang them" on a follow-up — written down with the name, and it
    shows for the rest of the day so the family is not rung twice."""
    visit = db.get_or_404(Visit, visit_id)
    ActivityLog.record("followup.called", user_id=current_user.id, entity="visit",
                       entity_id=visit.id,
                       detail=(request.form.get("note") or "").strip()[:200] or None,
                       ip_address=client_ip())
    db.session.commit()
    back = {k: v for k, v in request.form.items() if k in ("doctor", "q", "page", "months",
                                                           "preset", "from", "to") and v}
    return redirect(url_for("visits.mine", **back) + "#followups")


@visits_bp.route("/mine/followups.csv")
@module_required(MODULE)
@capability_required("patient_medical")
def mine_followups_csv():
    """The whole missed-follow-up list, for a phone round off-screen."""
    import csv
    import io

    from flask import Response

    from app.utils import my_patients

    doctor, _ = _whose()
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["file", "patient", "phone", "last_visit", "due", "days_late", "state",
                  "instructions"])
    for r in my_patients.followups(doctor.id, request.args.get("q")):
        v = r["visit"]
        p = v.patient
        out.writerow([p.patient_number, p.display_name(getattr(g, "lang", "ar")),
                      p.contact_phone or "", v.visit_date.isoformat(),
                      v.followup_due.isoformat() if v.followup_due else "", r["late"],
                      r["state"], (v.followup_instructions or "").replace("\n", " ")])
    ActivityLog.record("followup.export", user_id=current_user.id, entity="user",
                       entity_id=doctor.id, ip_address=client_ip())
    db.session.commit()
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=followups.csv"})


# ----------------------------------------------- certificates (ب-٣) -------
def _cert_lang():
    lang = request.values.get("lang")
    return lang if lang in ("ar", "en") else getattr(g, "lang", "ar")


@visits_bp.route("/<int:visit_id>/certificate", methods=["GET", "POST"])
@module_required(MODULE)
def cert_new(visit_id):
    """A sick leave, a fitness certificate or a short visit report, written
    from the visit — numbered, kept in the file, printed with the stamp."""
    from app.models import CERT_KINDS
    from app.utils import certificates
    from app.utils.privacy import can_see_visit

    visit = db.get_or_404(Visit, visit_id)
    if not can_see_visit(visit):
        abort(404)
    if not (current_user.sees_patients(current_user.role, current_user.is_practitioner)
            or current_user.is_admin):
        flash(t("cert.doctors_only"), "warning")
        return redirect(url_for("visits.record", visit_id=visit.id))
    kind = request.values.get("kind")
    kind = kind if kind in CERT_KINDS else "sick_leave"
    if request.method == "POST":
        try:
            row = certificates.issue(
                visit, current_user, kind, lang=_cert_lang(),
                addressed_to=request.form.get("addressed_to"),
                purpose=request.form.get("purpose"),
                date_from=request.form.get("date_from"),
                days=request.form.get("days"),
                show_diagnosis=request.form.get("show_diagnosis") == "1",
                note=request.form.get("note"))
        except certificates.CertError as err:
            db.session.rollback()
            flash(t(f"cert.err_{err}"), "danger")
            return redirect(url_for("visits.cert_new", visit_id=visit.id, kind=kind))
        ActivityLog.record("certificate.issue", user_id=current_user.id,
                           entity="medical_certificate", entity_id=row.id,
                           ip_address=client_ip())
        db.session.commit()
        # A family that asked for a medical report from its page (أ-٥) is
        # answered by the one the doctor just issued.
        from app.utils import parents_requests
        parents_requests.closed_by_certificate(row, current_user)
        return redirect(url_for("visits.cert_print", cert_id=row.id))
    return render_template("visits/cert_new.html", visit=visit, kind=kind,
                           kinds=CERT_KINDS, lang=_cert_lang(),
                           dx=certificates.diagnosis_of(visit, _cert_lang()),
                           issued=certificates.for_patient(visit.patient_id)[:10])


@visits_bp.route("/<int:visit_id>/glasses")
@module_required(MODULE)
def glasses_print(visit_id):
    """The glasses prescription on its own sheet (9 Dec 2026), on the
    doctor's prescription layout, from this visit's eye panel."""
    from app.blueprints.prescriptions.routes import resolve_template
    from app.utils import glasses
    from app.utils.privacy import can_see_visit

    visit = db.get_or_404(Visit, visit_id)
    if not can_see_visit(visit):
        abort(404)
    return render_template("visits/glasses_print.html", visit=visit, gl=glasses.read(visit),
                           tpl=resolve_template(visit.doctor))


@visits_bp.route("/certificates/<int:cert_id>")
@module_required(MODULE)
def cert_print(cert_id):
    """The certificate as it was issued, in its own language."""
    from app.i18n import get_direction
    from app.models import MedicalCertificate
    from app.utils.privacy import can_see_visit

    cert = db.get_or_404(MedicalCertificate, cert_id)
    if cert.visit is not None and not can_see_visit(cert.visit):
        abort(404)
    from app.blueprints.prescriptions.routes import resolve_template
    from app.utils import certificates

    g.lang, g.direction = cert.lang, get_direction(cert.lang)
    # The doctor's prescription layout: the same paper, letterhead, margins,
    # signature and stamp — set once on «Prescription layouts».
    return render_template("visits/cert_print.html", cert=cert,
                           tpl=resolve_template(cert.doctor),
                           body=certificates.render(cert))


@visits_bp.route("/certificates/<int:cert_id>/void", methods=["POST"])
@module_required(MODULE)
def cert_void(cert_id):
    """Cancelled, never deleted — with the reason."""
    from app.models import MedicalCertificate
    from app.utils import certificates

    cert = db.get_or_404(MedicalCertificate, cert_id)
    if not (current_user.is_admin or cert.issued_by == current_user.id):
        abort(403)
    try:
        certificates.void(cert, current_user, request.form.get("reason"))
    except certificates.CertError as err:
        flash(t(f"cert.err_{err}"), "danger")
        return redirect(url_for("visits.cert_print", cert_id=cert.id))
    ActivityLog.record("certificate.void", user_id=current_user.id,
                       entity="medical_certificate", entity_id=cert.id, ip_address=client_ip())
    db.session.commit()
    flash(t("cert.voided"), "success")
    return redirect(url_for("visits.cert_print", cert_id=cert.id))


@visits_bp.route("/certificates/texts", methods=["GET", "POST"])
@module_required(MODULE)
def cert_texts():
    """The clinic's wording for each kind of certificate, in both languages."""
    from app.models import CERT_KINDS
    from app.utils import certificates

    if not current_user.is_admin:
        abort(403)
    if request.method == "POST":
        for kind in CERT_KINDS:
            for lang in ("ar", "en"):
                key = f"text_{kind}_{lang}"
                if key in request.form:
                    certificates.save_text(kind, lang, request.form.get(key))
        db.session.commit()
        flash(t("common.saved"), "success")
        return redirect(url_for("visits.cert_texts"))
    texts = {(k, lang): certificates.text_for(k, lang) for k in CERT_KINDS for lang in ("ar", "en")}
    return render_template("visits/cert_texts.html", kinds=CERT_KINDS, texts=texts,
                           placeholders=certificates.PLACEHOLDERS,
                           # Each box names its blocks in its own language.
                           labels={lang: {p: certificates._say(f"cert.ph_{p}", lang)
                                          for p in certificates.PLACEHOLDERS}
                                   for lang in ("ar", "en")})


# ------------------------------------------ licensed assessment tools -----
@visits_bp.route("/scores/licensed", methods=["GET", "POST"])
@module_required(MODULE)
def licensed_tools():
    """c-ACT and ACT: the program carries their shape only. A clinic holding
    a licence enters the official wording here — and whose licence it is —
    and only then does the tool appear among the assessment tools."""
    from app.utils import visit_scores

    if not current_user.is_admin:
        abort(403)
    tools = [t for t in visit_scores.catalogue_tools() if t.get("licensed")]
    if request.method == "POST":
        key = request.form.get("tool")
        tool = next((t for t in tools if t["key"] == key), None)
        if tool is None:
            abort(404)
        items = []
        for i, shape in enumerate(tool["items"]):
            items.append({
                "ar": (request.form.get(f"q_{i}_ar") or "").strip()[:400],
                "en": (request.form.get(f"q_{i}_en") or "").strip()[:400],
                "options_ar": [(request.form.get(f"o_{i}_{k}_ar") or "").strip()[:200]
                               for k in range(len(shape["options"]))],
                "options_en": [(request.form.get(f"o_{i}_{k}_en") or "").strip()[:200]
                               for k in range(len(shape["options"]))],
            })
        visit_scores.save_licence(key, request.form.get("holder"), request.form.get("ref"), items)
        db.session.commit()
        ready = visit_scores.licence_ready(tool)
        flash(t("vs.lic_saved_on") if ready else t("vs.lic_saved_off"),
              "success" if ready else "warning")
        return redirect(url_for("visits.licensed_tools") + f"#tool-{key}")
    rows = [{"tool": tl, "text": visit_scores.licence_text(tl["key"]),
             "ready": visit_scores.licence_ready(tl)} for tl in tools]
    return render_template("visits/licensed_tools.html", rows=rows)


# ------------------------------------- the clinic's band limits (10 Dec) ---
@visits_bp.route("/scores/bands", methods=["GET", "POST"])
@module_required(MODULE)
def score_bands():
    """«ويقدر يعدله» (the owner, 10 Dec 2026): the upper limit of each band
    of an assessment tool, as the clinic wants it. The published limit stays
    beside it and is one press away; each change is in the activity log with
    the old and the new numbers. A medical setting — the clinic's managers."""
    import json

    from app.models import ActivityLog
    from app.utils import visit_scores

    if not current_user.is_admin:
        abort(403)
    tools = visit_scores.editable_tools()
    if request.method == "POST":
        key = request.form.get("tool")
        tool = next((tl for tl in tools if tl["key"] == key), None)
        if tool is None:
            abort(404)
        before = visit_scores.clinic_bands(key)
        if request.form.get("reset"):
            limits = None
        else:
            limits = []
            for i in range(len(tool["bands"]) - 1):
                raw = (request.form.get(f"b_{i}") or "").strip().replace(",", ".")
                try:
                    limits.append(visit_scores._as_written(float(raw)))
                except ValueError:
                    flash(t("vs.bands_number"), "danger")
                    return redirect(url_for("visits.score_bands") + f"#bands-{key}")
            published = [visit_scores._limit(b) for b in tool["bands"][:-1]]
            if limits == published:
                limits = None
            else:
                problem = visit_scores.check_bands(tool, limits)
                if problem:
                    flash(t(problem), "danger")
                    return redirect(url_for("visits.score_bands") + f"#bands-{key}")
        if limits != before:
            visit_scores.save_bands(key, limits)
            ActivityLog.record("score_bands", user_id=current_user.id, entity="score_tool",
                               detail=json.dumps({"tool": key, "from": before, "to": limits}))
            db.session.commit()
        flash(t("common.saved"), "success")
        return redirect(url_for("visits.score_bands") + f"#bands-{key}")
    rows = []
    for tl in tools:
        mine = visit_scores.clinic_bands(tl["key"])
        if mine and visit_scores.check_bands(tl, mine):
            mine = None
        published = [visit_scores._as_written(visit_scores._limit(b)) for b in tl["bands"]]
        rows.append({"tool": tl, "mine": mine, "published": published,
                     "shown": [visit_scores._as_written(x) for x in (mine or published[:-1])]})
    return render_template("visits/score_bands.html", rows=rows)


# ------------------------------------------------ after the visit (ب-٦) ----
@visits_bp.route("/<int:visit_id>/aftercare", methods=["POST"])
@module_required(MODULE)
def aftercare(visit_id):
    """Send the doctor's instructions now, or queue the follow-up reminder or
    the «how is he doing?» message — each one a person's press."""
    from app.utils import aftercare as ac
    from app.utils.privacy import can_see_visit

    visit = db.get_or_404(Visit, visit_id)
    if not can_see_visit(visit):
        abort(404)
    action = request.form.get("action")
    lang = getattr(g, "lang", "ar")
    try:
        if action == "instructions":
            log = ac.send_instructions(visit, current_user, lang)
            flash(t("aftercare.sent_link") if log.status == "link" else t("aftercare.sent"),
                  "success")
        elif action == "due":
            ac.schedule_due_reminder(visit, current_user, lang)
            flash(t("aftercare.queued_due"), "success")
        elif action == "checkin":
            ac.schedule_checkin(visit, current_user, request.form.get("days", type=int), lang)
            flash(t("aftercare.queued_checkin"), "success")
        elif action in ("cancel_due", "cancel_checkin"):
            ac.cancel(visit, ac.DUE if action == "cancel_due" else ac.CHECKIN)
            flash(t("aftercare.cancelled"), "info")
        else:
            abort(400)
    except ac.AftercareError as err:
        db.session.rollback()
        flash(t(f"aftercare.err_{err}"), "warning")
        return redirect(url_for("visits.record", visit_id=visit.id) + "#aftercare")
    ActivityLog.record(f"visit.aftercare.{action}", user_id=current_user.id, entity="visit",
                       entity_id=visit.id, ip_address=client_ip())
    db.session.commit()
    return redirect(url_for("visits.record", visit_id=visit.id) + "#aftercare")


# ------------------------------------------ «عادتك» — SMART_PATTERNS ج-٣ ----
@visits_bp.route("/<int:visit_id>/habits/never", methods=["POST"])
@module_required(MODULE)
def habit_never(visit_id):
    """«مش عايز ده»: this item stops being shown to this doctor with this
    diagnosis."""
    from app.utils import doctor_patterns

    from app.utils import emergency_orders as eo

    visit = db.get_or_404(Visit, visit_id)
    # In emergency (ج-٤) the strip is drawn for any of our doctors on the
    # shift, each with his own habits; in the clinic, for the visit's doctor.
    er = visit.channel == eo.EMERGENCY
    # And on a ward stay, for any of our doctors looking at it.
    from app.models import Admission

    stay_id = request.form.get("admission_id", type=int)
    stay = db.session.get(Admission, stay_id) if stay_id else None
    on_stay = stay is not None and stay.visit_id == visit.id
    if not (visit.doctor_id == current_user.id
            or ((er or on_stay) and eo.is_doctor(current_user))):
        abort(403)
    if doctor_patterns.refuse(visit, current_user, (request.form.get("habit_dx") or "").strip(),
                              request.form.get("kind"), request.form.get("item_id", type=int)):
        db.session.commit()
        flash(t("habits.hidden"), "info")
    if on_stay:
        return redirect(url_for("beds.admission", admission_id=stay.id))
    attendance = request.form.get("attendance_id", type=int)
    if er and attendance:
        return redirect(url_for("emergency.attendance", attendance_id=attendance))
    return redirect(url_for("visits.record", visit_id=visit.id) + "#dx")


@visits_bp.route("/<int:visit_id>/habits/preset", methods=["POST"])
@module_required(MODULE)
def habit_preset(visit_id):
    """«تحب تحفظها روشتة جاهزة؟» — saved on the doctor's press."""
    from app.utils import doctor_patterns

    visit = db.get_or_404(Visit, visit_id)
    if visit.doctor_id != current_user.id:
        abort(403)
    preset = doctor_patterns.save_preset(visit, current_user,
                                         (request.form.get("habit_dx") or "").strip(),
                                         getattr(g, "lang", "ar"))
    if preset is None:
        flash(t("habits.preset_not"), "warning")
    else:
        db.session.commit()
        flash(t("presets.saved", name=preset.name), "success")
    return redirect(url_for("visits.record", visit_id=visit.id) + "#dx")


@visits_bp.route("/my-habits", methods=["GET", "POST"])
@module_required(MODULE)
def my_habits():
    """A doctor's own habits by diagnosis and how much the strip is used —
    his and no one else's. The administrator sets the thresholds here and
    sees the clinic's use together, never doctor by doctor."""
    from app.utils import doctor_patterns

    is_admin = current_user.is_admin
    if request.method == "POST":
        if not is_admin:
            abort(403)
        if doctor_patterns.set_thresholds(request.form.get("min_visits"),
                                          request.form.get("share")):
            db.session.commit()
            flash(t("common.saved"), "success")
        return redirect(url_for("visits.my_habits"))
    min_visits, share = doctor_patterns.thresholds()
    return render_template("visits/my_habits.html",
                           groups=doctor_patterns.mine(current_user.id),
                           use=doctor_patterns.usage(current_user.id),
                           clinic_use=doctor_patterns.usage() if is_admin else None,
                           is_admin=is_admin, min_visits=min_visits, share=share,
                           sometimes=doctor_patterns.SOMETIMES_SHARE)


def _cardio_next(patient_id):
    """The next heart review for the card under the panel — by the clinic's
    table or the doctor's own date (utils/cardio_followup, 10 Dec 2026)."""
    from app.utils import cardio_followup
    from app.utils.clock import local_today

    got = cardio_followup.next_for(patient_id)
    if got is None:
        facts = cardio_followup.facts(patient_id)
        if not facts["kind"]:
            # No septal defect on file (Kawasaki, an arrhythmia …): the card
            # is not about this child — saying «no row matches» would tell the
            # doctor something is missing when nothing is.
            return None
        return {"due": None, "has_table": bool(cardio_followup.active_rows()),
                "facts": facts, "history": cardio_followup.history(patient_id),
                "each": cardio_followup._each(patient_id),
                "cond_labels": _cardio_cond_labels()}
    from flask_login import current_user

    today = local_today()
    due, due_to = got.get("due"), got.get("due_to")
    # ق-٤ب: inside a range the visit is not late yet; it is late once the
    # range ends, and counted from its end.
    in_window = bool(due and due_to and due <= today <= due_to)
    end = due_to if (due and due_to and today > due) else due
    return dict(got, has_table=bool(cardio_followup.active_rows()) or got["by"] != "doctor",
                can_rules=cardio_followup.can_approve(current_user),
                history=cardio_followup.history(patient_id), in_window=in_window,
                # The range's two days kept left-to-right inside Arabic text
                # (the way certificates isolate them), so they read as the
                # date at the top of the card does.
                range_ltr=((f"\u2066{due.isoformat()}\u2069", f"\u2066{due_to.isoformat()}\u2069")
                           if due and due_to else None),
                due_ltr=f"\u2066{due.isoformat()}\u2069" if due else None,
                days_left=(end - today).days if end else None,
                # What the card can ask right here (22 Dec 2026): each finding
                # the rule is missing, with the panel's own answers.
                ask=[(m[5:], cardio_followup.cond_label(m[5:], getattr(g, "lang", "ar")),
                      cardio_followup.cond_options().get(m[5:], []))
                     for m in (got.get("missing") or []) if m.startswith("cond_")],
                unasked=[m for m in (got.get("missing") or []) if not m.startswith("cond_")],
                cond_labels=_cardio_cond_labels())


def _cardio_cond_labels():
    """The findings' names as the panel writes them, for each defect's line."""
    from app.utils import cardio_followup

    lang = getattr(g, "lang", "ar")
    return {c: cardio_followup.cond_label(c, lang) for c in cardio_followup.COND_FIELDS}


@visits_bp.route("/<int:visit_id>/cardio-followup", methods=["POST"])
@module_required(MODULE)
def cardio_decide(visit_id):
    """ق-٥ — the doctor answers the program's suggestion for the next heart
    review: «موافق», or another date with a reason that cannot be empty.
    The suggestion is worked out again here, never read from the form."""
    from app.models import ActivityLog
    from app.utils import cardio_followup

    visit = db.get_or_404(Visit, visit_id)
    back = redirect(url_for("visits.record", visit_id=visit.id) + "#panel")
    try:
        row = cardio_followup.decide(visit.patient_id, current_user,
                                     request.form.get("action"),
                                     request.form.get("due"), request.form.get("reason"),
                                     visit_id=visit.id)
    except cardio_followup.NotDecided as exc:
        flash(t(f"cardio_dec.err_{exc.why}"), "danger")
        return back
    ActivityLog.record("cardio_followup_decided", user_id=current_user.id,
                       entity="patient", entity_id=visit.patient_id,
                       detail=(f"{row.status}: {row.final_due.isoformat()}"
                               + (f" (suggested {row.suggested_due.isoformat()})" if row.suggested_due else "")
                               + (f" v{row.rule_version}" if row.rule_version else "")
                               + (f" — {row.reason}" if row.reason else ""))[:500])
    db.session.commit()
    flash(t("cardio_dec.saved_" + row.status, due=row.final_due.isoformat()), "success")
    return back


def _surgeries_for_visit(visit, keys):
    from app.utils import surgeries

    return surgeries.for_visit(visit.patient_id, keys, visit.visit_date)
