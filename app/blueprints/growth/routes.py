"""Growth charts module (Phase 5).

Interactive WHO/CDC percentile charts with LMS-based percentile/Z-score for
weight, height, head circumference and BMI — plotting the patient's growth
records (auto-captured from visits, or added manually here).
"""
from datetime import datetime

from flask import (
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user

from app.blueprints.growth import growth_bp
from app.extensions import db
from app.i18n import t
from app.models import ActivityLog, GrowthRecord, Patient
from app.utils.decorators import admin_required, client_ip, module_required, medical_settings_required
from app.utils.paging import paginate
from app.utils.patients import apply_patient_search
from app.utils import fenton, growth_series, rcpch
from app.utils.clock import local_today
from app.utils.growth import (
    INDICATORS,
    compute_at_age,
    reference_for,
    references,
    status_for_z,
)

MODULE = "growth"

# Accept both our chart indicator keys and plain measurement names at the API.
_MEASUREMENT_ALIASES = {
    "weight": "wfa", "wfa": "wfa",
    "height": "hfa", "length": "hfa", "hfa": "hfa",
    "head": "hcfa", "ofc": "hcfa", "hc": "hcfa", "hcfa": "hcfa",
    "bmi": "bmifa", "bmifa": "bmifa",
}


def _all_references():
    """Reference list for the chart dropdown.

    When the offline ``rcpchgrowth`` package is installed it serves WHO (0–19),
    CDC (2–20) and RCPCH — fuller ranges than the bundled LMS — so we use those.
    Otherwise we fall back to the bundled WHO (0–5) / CDC LMS tables."""
    pkg = rcpch.sources()
    # Fenton for the preterm, once the clinic has loaded its official file
    # (utils/fenton): one entry per chart, never mixed with WHO.
    return (pkg if pkg else references()) + fenton.references()


def _records(patient):
    return growth_series.records(patient)


@growth_bp.route("/")
@module_required(MODULE)
def index():
    # Patients that have at least one growth record.
    q = (request.args.get("q") or "").strip()
    sub = db.session.query(GrowthRecord.patient_id).distinct().subquery()
    query = apply_patient_search(
        Patient.query.filter(Patient.id.in_(db.session.query(sub.c.patient_id))), q
    ).order_by(Patient.full_name)
    pagination = paginate(query)
    return render_template(
        "growth/index.html", patients=pagination.items, pagination=pagination, q=q
    )


@growth_bp.route("/<int:patient_id>")
@module_required(MODULE)
def view(patient_id):
    patient = db.get_or_404(Patient, patient_id)
    records = _records(patient)
    return render_template(
        "growth/chart.html",
        patient=patient,
        references=_all_references(),
        indicators=list(INDICATORS.keys()),
        # `growth.reference_for`, not a second copy of the rule. This screen
        # carried its own `"WHO" if age < 5 else "CDC"` — the same sentence,
        # minus the fallback the shared one has — so a change to the boundary
        # would have moved the file and the prescription and left the chart
        # measuring against the other standard, with nothing on either page
        # saying why they disagreed.
        default_ref=reference_for(patient),
        has_records=bool(records),
        records=records,
        # Fenton (9 Dec 2026): the child's postmenstrual age today, and
        # whether this clinic has loaded a chart — said on the screen rather
        # than left as a missing entry in the list.
        pma_today=fenton.pma_weeks(patient, local_today()),
        fenton_loaded=bool(fenton.loaded()),
        today=local_today().isoformat(),
        # أ-١١ — the family's readings still waiting for someone to confirm.
        home_waiting=_home_waiting(patient.id),
    )


def _spo2_target(patient_id):
    from app.utils import parents_cards

    return parents_cards.spo2_target(patient_id)


def _home_waiting(patient_id):
    from app.utils import parents_readings as prd

    try:
        return prd.waiting_for(patient_id)
    except Exception:  # noqa: BLE001 — a door never breaks the chart
        return 0


# ------------------------------------------- قراءات من الأهل — أ-١١ ----
@growth_bp.route("/parents-readings", methods=["GET", "POST"])
@module_required(MODULE)
def parents_readings():
    """What families measured at home and sent from their page outside
    (PARENTS_ONLINE_PLAN أ-١١). Nothing here is the child's file until a
    nurse or a doctor presses «اعتمد»; then it is a growth record marked
    «قياس في البيت». WHO's implausible-value limits flag a number to look at
    again, and the last clinic measurement sits beside it."""
    from flask import abort, current_app

    from app.models import ParentReading
    from app.utils import parents_outside as po
    from app.utils import parents_readings as prd

    may_decide = current_user.can("patient_medical")
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "pull":
            if not po.configured():
                flash(t("parents_online.not_configured"), "warning")
            else:
                try:
                    res = prd.pull()
                    flash(t("parents_read.pulled", n=res["new"]), "success")
                except po.OutsideError as exc:
                    current_app.logger.info("parents readings: %s", exc)
                    flash(t("parents_read.pull_failed"), "danger")
            return redirect(url_for("growth.parents_readings"))
        if not may_decide:
            abort(403)
        row = db.get_or_404(ParentReading, request.form.get("reading_id", type=int))
        # Back to the same list: its forms post to its own address, so the
        # filter is in the query string. Built here, never taken from the
        # form, so no address from outside can be redirected to.
        back = url_for("growth.parents_readings",
                       show="all" if request.args.get("show") == "all" else None,
                       patient_id=request.args.get("patient_id", type=int))
        try:
            if action == "accept":
                prd.accept(row, current_user)
                flash(t("parents_read.accepted"), "success")
            elif action == "reject":
                prd.reject(row, current_user, request.form.get("reason", ""))
                flash(t("parents_read.rejected"), "success")
        except prd.ReadingError as err:
            flash(t(f"parents_read.err_{err}"), "warning")
        return redirect(back)
    show = request.args.get("show", "new")
    q = ParentReading.query
    if show != "all":
        q = q.filter(ParentReading.status == "new")
    patient_id = request.args.get("patient_id", type=int)
    if patient_id:
        q = q.filter(ParentReading.patient_id == patient_id)
    rows = q.order_by(ParentReading.sent_at.desc()).limit(300).all()
    return render_template(
        "growth/parents_readings.html", rows=rows, show=show, prd=prd,
        flags={r.id: prd.flags(r) for r in rows if r.status == "new"},
        last={r.id: prd.last_clinic(r) for r in rows if r.status == "new"},
        targets={r.patient_id: _spo2_target(r.patient_id) for r in rows if r.spo2 is not None},
        configured=po.configured(), offered=prd.offered(), may_decide=may_decide,
        heart_on=prd.any_on(),
        patient_id=patient_id)


@growth_bp.route("/<int:patient_id>/data")
@module_required(MODULE)
def data(patient_id):
    patient = db.get_or_404(Patient, patient_id)
    ref = request.args.get("ref", "WHO")
    indicator = request.args.get("indicator", "wfa")
    if indicator not in INDICATORS:
        indicator = "wfa"

    field = INDICATORS[indicator]["field"]
    if fenton.chart_of(ref):
        return jsonify(_fenton_data(patient, fenton.chart_of(ref), indicator, field))
    # utils/growth_series: the same numbers the parents' page draws.
    return jsonify(growth_series.series(patient, ref, indicator))


def _fenton_data(patient, chart, indicator, field):
    """The same answer as :func:`data`, on Fenton: x is postmenstrual age in
    weeks (``"x": "weeks"``), and each weight-to-weight gain is given in
    g/kg/day. A measurement outside the file's weeks is not drawn — the
    screen says the child has moved on to WHO at corrected age."""
    curves = fenton.curves(chart, indicator, patient.gender)
    points, later = [], 0
    if patient.birth_weight_kg and indicator == "wfa":
        pt = fenton.point(chart, indicator, patient.gender,
                          fenton.pma_weeks(patient, patient.date_of_birth), patient.birth_weight_kg)
        if pt:
            pt.update(date=patient.date_of_birth.isoformat(), status=status_for_z(pt["z"]),
                      source="birth", age_months=pt["weeks"])
            points.append(pt)
    weights = []
    for rec in _records(patient):
        weeks = fenton.pma_weeks(patient, rec.record_date)
        value = getattr(rec, field, None)
        if rec.weight_kg:
            weights.append((rec.record_date, rec.weight_kg))
        if weeks is None or not value:
            continue
        pt = fenton.point(chart, indicator, patient.gender, weeks, value)
        if pt is None:
            later += 1
            continue
        pt.update(date=rec.record_date.isoformat(), status=status_for_z(pt["z"]), age_months=pt["weeks"])
        points.append(pt)
    if patient.birth_weight_kg and patient.date_of_birth:
        weights.append((patient.date_of_birth, patient.birth_weight_kg))
    gv = fenton.velocities(weights) if indicator == "wfa" else []
    return {
        "curves": ({"months": curves.pop("weeks"), **curves} if curves else None),
        "points": points, "corrected": False, "x": "weeks",
        "unit": INDICATORS[indicator]["unit"], "gender": patient.gender,
        "no_ga": patient.gestation_total_days is None,
        "past_fenton": later,
        "velocity": [dict(v, **{"from": v["from"].isoformat(), "to": v["to"].isoformat()}) for v in gv],
    }


@growth_bp.route("/fenton", methods=["GET", "POST"])
@module_required(MODULE)
@medical_settings_required
def fenton_file():
    """«جداول Fenton» — the clinic's own copy of the official LMS file.

    Nothing ships: the Fenton data is free to individual hospitals and
    licensed for commercial use (utils/fenton), so the clinic downloads it
    from www.ucalgary.ca/fenton and loads it here."""
    if request.method == "POST":
        if request.form.get("action") == "remove":
            chart = fenton.chart_of(request.form.get("chart"))
            if chart:
                fenton.remove(chart)
                ActivityLog.record("growth.fenton_remove", user_id=current_user.id,
                                   detail=chart, ip_address=client_ip())
                db.session.commit()
                flash(t("fenton.removed"), "success")
            return redirect(url_for("growth.fenton_file"))
        upload = request.files.get("file")
        raw = upload.read(5_000_000) if upload else b""
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = ""
        chart, tables, why = fenton.parse(text)
        if why:
            flash(t(why), "danger")
            return redirect(url_for("growth.fenton_file"))
        meta = fenton.save(chart, tables, getattr(upload, "filename", "") or "",
                           current_user.full_name or current_user.username)
        ActivityLog.record("growth.fenton_load", user_id=current_user.id,
                           detail=f"{chart} {meta['file']}", ip_address=client_ip())
        db.session.commit()
        flash(t("fenton.loaded", chart=fenton.CHARTS[chart]["en"]), "success")
        return redirect(url_for("growth.fenton_file"))
    return render_template("growth/fenton.html", loaded=fenton.loaded(), charts=fenton.CHARTS)


@growth_bp.route("/api/calculate", methods=["POST"])
@module_required(MODULE)
def api_calculate():
    """Stateless Z-score / percentile calculator (all offline).

    POST JSON: ``{gender, age_months, measurement_type, value, source}``
    where ``source`` is ``WHO`` / ``CDC`` / ``RCPCH``. Routes WHO & CDC to the
    bundled LMS engine and RCPCH to the ``rcpchgrowth`` package — no data leaves
    the server. Returns ``{ok, z, percentile, status, source}``.
    """
    data = request.get_json(silent=True) or {}
    gender = "female" if data.get("gender") == "female" else "male"
    source = (data.get("source") or "WHO").strip()
    indicator = _MEASUREMENT_ALIASES.get(
        (data.get("measurement_type") or "weight").strip().lower()
    )
    if not indicator:
        return jsonify({"ok": False, "error": "bad_measurement_type"}), 400
    try:
        age_months = float(data.get("age_months"))
        value = float(data.get("value"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "bad_numeric_input"}), 400

    if rcpch.is_rcpch(source):
        pt = rcpch.compute_point(source, indicator, gender, age_months, value)
    else:
        pt = compute_at_age(source, indicator, gender, age_months, value)

    if not pt or pt.get("z") is None:
        return jsonify({"ok": False, "error": "out_of_range", "source": source}), 200
    return jsonify({
        "ok": True, "source": source, "measurement_type": indicator,
        "z": pt["z"], "percentile": pt["percentile"],
        "status": status_for_z(pt["z"]),
    })


@growth_bp.route("/<int:patient_id>/add", methods=["POST"])
@module_required(MODULE)
def add(patient_id):
    patient = db.get_or_404(Patient, patient_id)
    raw_date = (request.form.get("record_date") or "").strip()
    try:
        record_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
    except ValueError:
        flash(t("growth.invalid_date"), "danger")
        return redirect(url_for("growth.view", patient_id=patient.id))

    def fnum(name):
        raw = (request.form.get(name) or "").strip()
        try:
            return float(raw) if raw else None
        except ValueError:
            return None

    weight = fnum("weight_kg")
    height = fnum("height_cm")
    head = fnum("head_circ_cm")
    if not any([weight, height, head]):
        flash(t("growth.need_value"), "warning")
        return redirect(url_for("growth.view", patient_id=patient.id))

    bmi = None
    if weight and height:
        m = height / 100.0
        bmi = round(weight / (m * m), 1) if m > 0 else None

    db.session.add(GrowthRecord(
        patient_id=patient.id, record_date=record_date, source="manual",
        weight_kg=weight, height_cm=height, head_circ_cm=head, bmi=bmi,
    ))
    ActivityLog.record(
        "growth.add", user_id=current_user.id, entity="patient",
        entity_id=patient.id, ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("growth.added"), "success")
    return redirect(url_for("growth.view", patient_id=patient.id))
