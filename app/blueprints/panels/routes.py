"""Which extra questions each specialty asks, and who is being asked them.

A module rather than a setting because of what "off" has to mean: a clinic
that does not work specialties should not have the section on its
consultation screen at all — not an empty picker, not a disabled control,
absent. A setting hides a control; a module removes the ground it stood on.

Admin-only, because nobody else ever opens it. A doctor meets the panels on
the visit screen, which is where the work is; this is where somebody decides
which panels exist for this clinic and who works them.

The screen is not a shell to satisfy the landing-page guard. It answers three
questions a person actually asks: what does each panel ask for, which doctors
are on it, and is anybody filling it in.
"""
import json

from flask import g, render_template
from flask_login import login_required

from app.blueprints.panels import panels_bp
from app.extensions import db
from app.utils.decorators import admin_required, module_required, medical_settings_required

MODULE = "panels"


def _panels_on(view):
    """The panels part is switched on — 404 otherwise, as ``module_required``
    answers. Who may come in is ``medical_settings_required``'s question: the
    panels module is the administrator's, and the medical director who sets
    the panels' alerts (SETTINGS_PLAN.md إ-٣) is not one."""
    from functools import wraps

    from flask import abort

    @wraps(view)
    def wrapped(*args, **kwargs):
        from app.utils.facility import module_enabled

        if not module_enabled(MODULE):
            abort(404)
        return view(*args, **kwargs)

    return wrapped


@panels_bp.route("/")
@login_required
@_panels_on
@medical_settings_required
def index():
    """The panels this clinic has, with their doctors and their use.

    Usage is counted from `Measurement.panel` rather than
    `Visit.specialty_panel`: the measurement row is stamped with the panel it
    was entered from at the moment it was saved, so it stays true for a visit
    whose doctor later changes specialty. It is also the only one that can
    count a visit that recorded under two.
    """
    from app.models import Measurement, User
    from app.utils import panels as catalogue

    counts = dict(
        db.session.query(Measurement.panel, db.func.count(
            db.func.distinct(Measurement.visit_id)))
        .filter(Measurement.panel.isnot(None))
        .group_by(Measurement.panel).all())

    doctors = [u for u in User.query.filter_by(is_active=True).all()
               if User.sees_patients(u.role, u.is_practitioner)]

    rows = []
    for key, meta in catalogue.all_panels().items():
        rows.append({
            "key": key,
            "meta": meta,
            "fields": len(meta.get("fields") or []),
            "reads": meta.get("reads") or [],
            "visits": counts.get(key, 0),
            "doctors": [d for d in doctors if key in catalogue.for_doctor(d)],
        })

    # Panels nobody is on come last: the useful half of this screen is what is
    # in use, and a clinic that has enabled the module has usually enabled it
    # for one or two.
    rows.sort(key=lambda r: (not r["doctors"], -r["visits"], r["key"]))
    return render_template("panels/index.html", rows=rows,
                           doctors=doctors, orphans=sorted(
                               set(counts) - set(catalogue.all_panels())))


@panels_bp.route("/alerts")
@login_required
@_panels_on
@medical_settings_required
def alerts():
    """The numbers this clinic wants to be warned at.

    **The door that was missing.** The survey asked every specialty *"متى
    ينبّهك البرنامج من نفسه؟"* and a hundred and three alerts came back; the
    ones that are a threshold were declared as *"a figure the clinic sets"* —
    and there was nowhere in the program to set one. A feature built with no
    way in, which is the failure this codebase keeps finding in itself.

    Only the alerts the program can actually answer get a box. An alert whose
    reading we do not hold would collect a number and change nothing, which is
    worse than saying plainly that it is waiting on something else.
    """
    from app.utils import panel_alerts, panels as catalogue

    known = panel_alerts.rules()
    rows = []
    for key, meta in catalogue.all_panels().items():
        answerable = panel_alerts.watchable(key)
        if not answerable:
            continue
        rows.append({
            "key": key, "meta": meta,
            "alerts": [{"alert": a, "rule": known.get((key, a["code"])),
                        # A test answered line by line: which line it watches.
                        "lines": panel_alerts.lines_to_choose(a)}
                       for a in answerable],
            # What this specialty asked for that nothing can answer yet. Said
            # on the same screen, because a clinic filling in four numbers
            # should be told the other nine are not a setting they are missing.
            "waiting": panel_alerts.waiting([key]),
        })
    rows.sort(key=lambda r: r["key"])
    # Which shapes draw a second box. Passed rather than hard-coded in the
    # template so the screen and the engine cannot disagree about which
    # alerts take two numbers.
    return render_template("panels/alerts.html", rows=rows,
                           windowed=panel_alerts.WINDOWED_SHAPES,
                           window_word=panel_alerts.WINDOW_WORD,
                           ranged=panel_alerts.RANGE_SHAPES,
                           paired=panel_alerts.PAIRED_SHAPES)


@panels_bp.route("/alerts/set", methods=["POST"])
@login_required
@_panels_on
@medical_settings_required
def set_alert():
    """Write one number down — or clear it, which disarms the alert."""
    from flask import flash, redirect, request, url_for
    from flask_login import current_user

    from app.i18n import t
    from app.models import PanelAlertRule
    from app.utils import panel_alerts

    key = (request.form.get("panel_key") or "").strip()[:40]
    code = (request.form.get("alert_code") or "").strip()[:40]
    # Checked against the catalogue, never trusted: a posted pair that names
    # no real alert would sit in the table for ever, arming nothing and
    # showing up on no screen.
    if not any(a["code"] == code for a in panel_alerts.watchable(key)):
        flash(t("panel_alerts.unknown"), "error")
        return redirect(url_for("panels.alerts"))

    row = PanelAlertRule.query.filter_by(panel_key=key,
                                         alert_code=code).first()
    if row is None:
        row = PanelAlertRule(panel_key=key, alert_code=code)
        db.session.add(row)
    raw = (request.form.get("threshold") or "").strip()
    try:
        row.threshold = float(raw) if raw else None
    except ValueError:
        row.threshold = None
    # The window, for the shapes that take one. Read unconditionally and
    # cleared when empty: a clinic that switches an alert to a shape without
    # a window should not leave a stale number behind it in the table.
    high = (request.form.get("threshold_high") or "").strip()
    try:
        row.threshold_high = float(high) if high else None
    except ValueError:
        row.threshold_high = None
    window = (request.form.get("within_days") or "").strip()
    try:
        row.within_days = int(float(window)) if window else None
    except ValueError:
        row.within_days = None
    # The line it watches, for a test answered line by line — only one of the
    # watched test's own lines is taken.
    alert = next(a for a in panel_alerts.watchable(key) if a["code"] == code)
    allowed = {a.id for a in panel_alerts.lines_to_choose(alert)}
    line = request.form.get("analyte_id", type=int)
    row.analyte_id = line if line in allowed else None
    row.is_active = request.form.get("is_active") == "1"
    row.note = (request.form.get("note") or "").strip()[:160] or None
    row.set_by = current_user.id
    db.session.commit()
    flash(t("panel_alerts.saved") if row.is_armed
          else t("panel_alerts.disarmed"), "success")
    return redirect(url_for("panels.alerts"))


# ------------------------------------------------ the clinic's own panel ---
@panels_bp.route("/<key>/edit", methods=["GET", "POST"])
@login_required
@_panels_on
@medical_settings_required
def edit(key):
    """«عدّل التخصص» (ASSESSMENTS_PLAN.md ق-١): add a field, hide one, rename
    it, move it, say what is measured and how — the clinic's own copy laid
    over the catalogue (see ``utils/panel_edit.py``)."""
    from flask import abort, flash, redirect, request, url_for
    from flask_login import current_user

    from app.i18n import t
    from app.utils import panel_edit, panels as catalogue

    meta = catalogue.panel(key)
    if meta is None:
        abort(404)
    if request.method == "POST":
        do = (request.form.get("do") or "").strip()
        code = (request.form.get("code") or "").strip()[:40]
        anchor = ""
        if do == "add":
            code, problem = panel_edit.add_field(key, request.form, current_user)
        elif do == "field":
            problem = panel_edit.set_field(key, code, request.form, current_user)
        elif do == "hide":
            problem = panel_edit.hide(key, code, current_user)
        elif do == "show":
            problem = panel_edit.show(key, code, current_user)
        elif do == "remove":
            problem = panel_edit.remove(key, code, current_user)
        elif do in ("up", "down"):
            problem = panel_edit.move(key, code, -1 if do == "up" else 1, current_user)
        elif do == "reset":
            problem = panel_edit.reset(key, current_user)
        else:
            problem = "unknown"
        if problem and problem != "kept_hidden":
            db.session.rollback()
            flash(t(f"panel_edit.err_{problem}"), "warning")
        else:
            db.session.commit()
            flash(t("panel_edit.kept_hidden" if problem else f"panel_edit.done_{do}"), "success")
            if code and do not in ("remove", "reset"):
                anchor = f"#f-{code}"
        return redirect(url_for("panels.edit", key=key) + anchor)

    from app.models import Measurement

    codes = [f["code"] for f in meta.get("fields", []) + meta.get("hidden_fields", [])]
    counts = dict(db.session.query(Measurement.code, db.func.count())
                  .filter(Measurement.code.in_(codes))
                  .group_by(Measurement.code).all())
    return render_template("panels/edit.html", key=key, meta=meta, counts=counts,
                           edited=panel_edit.is_edited(key), types=panel_edit.TYPES)


# ------------------------------------------ the clinic's G6PD list (1 Dec) --
@panels_bp.route("/g6pd", methods=["GET", "POST"])
@login_required
@_panels_on
@medical_settings_required
def g6pd_list():
    """«أدوية تتجنب مع نقص G6PD» — the clinic's own list, nothing shipped.
    An ingredient here raises the blood panel's alert when it is written for
    a child whose file records G6PD deficiency (utils/blood_care)."""
    from flask import redirect, request, url_for

    from app.models import GenericDrug
    from app.utils import blood_care

    ids = blood_care.avoid_ids()
    if request.method == "POST":
        gid = request.form.get("generic_id", type=int)
        if gid and db.session.get(GenericDrug, gid) is not None:
            ids = [i for i in ids if i != gid] if request.form.get("action") == "remove" else ids + [gid]
            blood_care.set_avoid_ids(ids)
            db.session.commit()
        return redirect(url_for("panels.g6pd_list", q=request.form.get("q") or None))
    q = (request.args.get("q") or "").strip()
    found = []
    if q:
        like = f"%{q}%"
        found = (GenericDrug.query.filter(GenericDrug.is_active.is_(True),
                                          db.or_(GenericDrug.name_ar.ilike(like), GenericDrug.name_en.ilike(like)))
                 .order_by(GenericDrug.name_en).limit(30).all())
    listed = (GenericDrug.query.filter(GenericDrug.id.in_(ids)).order_by(GenericDrug.name_en).all()
              if ids else [])
    return render_template("panels/g6pd.html", listed=listed, found=found, q=q, ids=set(ids))


# ------------------------ the clinic's heart follow-up table (10 Dec) --
def _heart_rules_door():
    """Who reaches the heart rules (ق-٤): the panels part switched on, and
    the administrator or a doctor who works the heart panel. Not
    ``module_required("panels")`` — that module is the administrator's, and
    the heart doctor who approves the rules is not one."""
    from flask import abort
    from flask_login import current_user

    from app.utils import cardio_followup as sched
    from app.utils.facility import module_enabled

    if not module_enabled(MODULE):
        abort(404)
    if not (current_user.is_admin or sched.can_approve(current_user)):
        abort(403)


@panels_bp.route("/cardio-followup", methods=["GET", "POST"])
@login_required
def cardio_followup():
    """«جدول متابعة القلب» — the clinic's own rows for ASD / VSD / PDA /
    AVSD; the program ships none (utils/cardio_followup). The first matching
    row sets how many months after the last heart review the child is due."""
    from flask import flash, redirect, request, url_for
    from flask_login import current_user

    from app.models.activity_log import ActivityLog
    from app.utils import cardio_followup as sched
    from app.i18n import t

    from app.models import CardioRuleSet

    # The administrator, as before, and now the heart doctor who approves
    # the rules (ق-٤) — nobody else.
    _heart_rules_door()
    if request.method == "POST":
        n = request.form.get("n", type=int) or 0
        new = []
        for i in range(min(n, sched.MAX_ROWS)):
            if request.form.get(f"drop_{i}"):
                continue
            new.append({"defects": [x for x in request.form.getlist(f"defects_{i}")
                                    if x in sched.DEFECTS],
                        "subtypes": request.form.getlist(f"subtypes_{i}"),
                        "state": request.form.get(f"state_{i}") or "any",
                        "symptoms": request.form.get(f"symptoms_{i}") or "any",
                        "size_above": request.form.get(f"size_above_{i}"),
                        "size_upto": request.form.get(f"size_upto_{i}"),
                        # ق-٦: after the repair.
                        "how": request.form.get(f"how_{i}") or "any",
                        "since_above": request.form.get(f"since_above_{i}"),
                        "since_upto": request.form.get(f"since_upto_{i}"),
                        "anchor": request.form.get(f"anchor_{i}") or "review",
                        "months": request.form.get(f"months_{i}"),
                        # ق-٤ب: the range in its unit, age, findings, tests,
                        # what the pathway does instead of a date, and where
                        # in the source the row comes from.
                        "every": request.form.get(f"every_{i}"),
                        "every_to": request.form.get(f"every_to_{i}"),
                        "unit": request.form.get(f"unit_{i}") or "month",
                        "action": request.form.get(f"action_{i}") or "follow",
                        "age_above": request.form.get(f"age_above_{i}"),
                        "age_upto": request.form.get(f"age_upto_{i}"),
                        "conds": {c: request.form.getlist(f"cond_{c}_{i}")
                                  for c in sched.COND_FIELDS},
                        "tests": {x: request.form.get(f"test_{x}_{i}")
                                  for x in sched.TESTS},
                        "note": request.form.get(f"note_{i}"),
                        "ref": request.form.get(f"ref_{i}")})
        # ق-٤ (19 Dec 2026): a save is a new draft version with its source;
        # it suggests nothing until a heart doctor approves it.
        try:
            rs = sched.save_draft(new, current_user, request.form.get("source"),
                                  request.form.get("source_ref"), request.form.get("notes"))
        except ValueError:
            flash(t("cardio_rules.need_source"), "danger")
            return redirect(url_for("panels.cardio_followup"))
        ActivityLog.record("cardio_rules_draft", user_id=current_user.id,
                           entity="cardio_rule_set", entity_id=rs.id,
                           detail=(f"v{rs.version} «{rs.source}»: "
                                   + json.dumps(rs.rows, ensure_ascii=False))[:500])
        db.session.commit()
        flash(t("cardio_rules.drafted", v=rs.version, n=len(rs.rows)), "success")
        return redirect(url_for("panels.cardio_followup"))
    sets = CardioRuleSet.query.order_by(CardioRuleSet.version.desc()).all()
    active = sched.approved_set()
    newest = sets[0] if sets else None
    # What the editor starts from: the newest version (a draft waiting is
    # the work in hand), else the old table the clinic wrote before ق-٤.
    rows = newest.rows if newest is not None else sched.rows()
    # The handler reads MAX_ROWS rows at most; no blank row past that.
    return render_template("panels/cardio_followup.html", rows=rows,
                           blank=max(0, min(3, sched.MAX_ROWS - len(rows))), defects=sched.DEFECTS,
                           subtypes=sched.subtypes(), states=sched.STATES,
                           hows=sched.HOWS, anchors=sched.ANCHORS,
                           units=tuple(sched.UNITS), actions=sched.ACTIONS,
                           tests=sched.TESTS, test_levels=sched.TEST_LEVELS,
                           conds={c: (sched.cond_label(c, getattr(g, "lang", "ar")), o)
                                  for c, o in sched.cond_options().items()},
                           symptoms=sched.SYMPTOMS, sets=sets, active=active,
                           newest=newest, rules_mode=sched.rules_mode(),
                           legacy=sched.rows(), can_approve=sched.can_approve(current_user),
                           remind=sched.reminders_state())


@panels_bp.route("/cardio-followup/reminders", methods=["POST"])
@login_required
def cardio_reminders():
    """Switch the heart follow-up reminder on or off, or change its days
    (CARDIOLOGY_FOLLOWUP_PLAN.md ق-٧). On: a doctor who works the heart
    panel, after ticking that the results were reviewed. Off: that doctor or
    the administrator."""
    from flask import abort, flash, redirect, request, url_for
    from flask_login import current_user

    from app.i18n import t
    from app.models import ActivityLog
    from app.utils import cardio_followup as sched

    _heart_rules_door()
    was = sched.reminders_on()
    if request.form.get("on"):
        if not request.form.get("checked"):
            flash(t("cardio_remind.tick_checked"), "danger")
            return redirect(url_for("panels.cardio_followup"))
        on = True
    elif request.form.get("off"):
        on = False
    else:
        on = was
    try:
        sched.set_reminders(on, current_user, request.form.get("days"))
    except PermissionError:
        abort(403)
    ActivityLog.record("cardio_reminders_" + ("on" if on else "off"),
                       user_id=current_user.id, entity="setting",
                       detail=f"days={sched.remind_days()}" + ("" if on == was else " (changed)"))
    db.session.commit()
    flash(t("cardio_remind.saved_on" if on else "cardio_remind.saved_off", n=sched.remind_days()),
          "success" if on else "warning")
    return redirect(url_for("panels.cardio_followup"))


@panels_bp.route("/cardio-followup/acc-draft", methods=["POST"])
@login_required
def cardio_acc_draft():
    """ق-٤ج: ACC 2026's figures as a new *draft* version. It suggests nothing
    until a heart doctor checks it against the figures and approves it."""
    from flask import flash, redirect, url_for
    from flask_login import current_user

    from app.i18n import t
    from app.models.activity_log import ActivityLog
    from app.utils import cardio_followup as sched

    _heart_rules_door()
    rs = sched.start_acc_draft(current_user)
    ActivityLog.record("cardio_rules_draft", user_id=current_user.id,
                       entity="cardio_rule_set", entity_id=rs.id,
                       detail=f"v{rs.version} «{rs.source}» — ACC 2026 draft, {len(rs.rows)} rows"[:500])
    db.session.commit()
    flash(t("cardio_q4c.started", v=rs.version, n=len(rs.rows)), "success")
    return redirect(url_for("panels.cardio_followup"))


@panels_bp.route("/cardio-followup/children")
@login_required
def cardio_children():
    """«قايمة أطفال الفتحات» (CARDIOLOGY_FOLLOWUP_PLAN.md ق-٨): every child
    with ASD / VSD / PDA / AVSD on the heart panel, by defect and state, the
    late ones first, with the last weight beside the one before. Read from
    the same engine as the card under the panel — nothing is worked out
    twice. The same door as the rules: the administrator, or a doctor who
    works the heart panel."""
    from flask import request

    from app.utils import cardio_followup as sched
    from app.utils.facility import module_enabled

    _heart_rules_door()
    defect = request.args.get("defect") if request.args.get("defect") in sched.DEFECTS else None
    states = ("unrepaired", "repaired", "residual", "unknown")
    state = request.args.get("state") if request.args.get("state") in states else None
    only = request.args.get("only") if request.args.get("only") in ("late", "missing") else None
    rows = sched.children(defect, state, only)
    # ق-٧: once the reminder is on, what it says about each child.
    remind_on = sched.reminders_on()
    if remind_on:
        for r in rows:
            r["remind"] = sched.remind_state(r["patient"].id, r["due"])
    return render_template("panels/cardio_children.html", rows=rows, defects=sched.DEFECTS,
                           states=states, defect=defect, state=state, only=only,
                           growth_on=module_enabled("growth"), remind_on=remind_on,
                           messages_on=module_enabled("messages"))


@panels_bp.route("/cardio-followup/<int:set_id>/<action>", methods=["POST"])
@login_required
def cardio_rules_action(set_id, action):
    """Approve a draft (a doctor who works the heart panel) or retire the
    approved set (the administrator, or that doctor). ق-٤."""
    from flask import abort, flash, redirect, request, url_for
    from flask_login import current_user

    from app.i18n import t
    from app.models import ActivityLog, CardioRuleSet
    from app.utils import cardio_followup as sched

    _heart_rules_door()
    rs = db.session.get(CardioRuleSet, set_id) or abort(404)
    if action == "approve":
        if not sched.can_approve(current_user):
            abort(403)
        if not request.form.get("checked"):
            flash(t("cardio_rules.tick_checked"), "danger")
            return redirect(url_for("panels.cardio_followup"))
        try:
            before = sched.approve(rs, current_user)
        except ValueError:
            abort(400)
        ActivityLog.record("cardio_rules_approved", user_id=current_user.id,
                           entity="cardio_rule_set", entity_id=rs.id,
                           detail=f"v{rs.version} «{rs.source}»"
                                  + (f" (v{before.version} retired)" if before else ""))
        db.session.commit()
        flash(t("cardio_rules.approved", v=rs.version), "success")
    elif action == "retire":
        if not (current_user.is_admin or sched.can_approve(current_user)):
            abort(403)
        try:
            sched.retire(rs, current_user)
        except ValueError:
            abort(400)
        ActivityLog.record("cardio_rules_retired", user_id=current_user.id,
                           entity="cardio_rule_set", entity_id=rs.id, detail=f"v{rs.version}")
        db.session.commit()
        flash(t("cardio_rules.retired", v=rs.version), "warning")
    else:
        abort(404)
    return redirect(url_for("panels.cardio_followup"))


# --------------------- the clinic's sessions-progress table (10 Dec) --
@panels_bp.route("/dev-progress", methods=["GET", "POST"])
@login_required
@_panels_on
@medical_settings_required
def dev_progress():
    """«جدول متابعة الجلسات» — the scale, which way is better, the smallest
    change that means something, after how many sessions, and for which
    programme. The program ships no row (utils/dev_progress); without one
    «الدرجة ما اتحسنتش بعد جلستين» stays silent."""
    from flask import flash, redirect, request, url_for
    from flask_login import current_user

    from app.i18n import t
    from app.models.activity_log import ActivityLog
    from app.utils import dev_progress as table

    if request.method == "POST":
        n = request.form.get("n", type=int) or 0
        new = []
        for i in range(min(n, 40)):
            if request.form.get(f"drop_{i}"):
                continue
            new.append({k: request.form.get(f"{k}_{i}")
                        for k in ("scale", "better", "min_change", "sessions", "programme")})
        kept = table.set_rows(new)
        ActivityLog.record("dev_progress_saved", user_id=current_user.id,
                           entity="setting", detail=f"{len(kept)} rows")
        db.session.commit()
        flash(t("dev_progress.saved", n=len(kept)), "success")
        return redirect(url_for("panels.dev_progress"))
    rows = table.rows()
    # The handler reads MAX_ROWS rows at most; no blank row past that.
    return render_template("panels/dev_progress.html", rows=rows,
                           blank=max(0, min(3, 40 - len(rows))), scales=table.scales())


# --------------------------- the clinic's JIA eye-check table (9 Dec) --
@panels_bp.route("/eye-schedule", methods=["GET", "POST"])
@login_required
@_panels_on
@medical_settings_required
def eye_schedule():
    """«جدول فحص العين» — the clinic's own rows; the program ships none
    (utils/eye_schedule). The first matching row sets how many months the
    rheumatology panel's «فحص العين فات ميعاده» waits for this child."""
    from flask import flash, redirect, request, url_for
    from flask_login import current_user

    from app.models.activity_log import ActivityLog
    from app.utils import eye_schedule as sched
    from app.utils import panels
    from app.i18n import t

    types = next((f.get("options") or [] for f in panels.panel("rheumatology")["fields"]
                  if f["code"] == sched.TYPE_FIELD), [])
    if request.method == "POST":
        n = request.form.get("n", type=int) or 0
        new = []
        for i in range(min(n, 40)):
            if request.form.get(f"drop_{i}"):
                continue
            new.append({"types": [x for x in request.form.getlist(f"types_{i}") if x in types],
                        "ana": request.form.get(f"ana_{i}") or "any",
                        "onset_above": request.form.get(f"onset_above_{i}"),
                        "onset_upto": request.form.get(f"onset_upto_{i}"),
                        "years_above": request.form.get(f"years_above_{i}"),
                        "years_upto": request.form.get(f"years_upto_{i}"),
                        "months": request.form.get(f"months_{i}")})
        kept = sched.set_rows(new)
        ActivityLog.record("rheum_eye_schedule_saved", user_id=current_user.id,
                           entity="setting", detail=f"{len(kept)} rows")
        db.session.commit()
        flash(t("eye_schedule.saved", n=len(kept)), "success")
        return redirect(url_for("panels.eye_schedule"))
    rows = sched.rows()
    return render_template("panels/eye_schedule.html", rows=rows, blank=3, types=types)


def _uploads_on():
    from app.utils import parents_uploads
    return parents_uploads.on()


@panels_bp.route("/parents-card/<key>", methods=["GET", "POST"])
@login_required
def parents_card(key):
    """«اللي الأهل بيشوفوه» for one specialty card (PARENTS_ONLINE_PLAN.md
    أ-١٢): the switch that shows the card on the family's page, and the
    warning signs as versions — the program's draft with its sources, edited
    and saved as a draft, approved by a doctor who works the panel. The heart
    card's door is the heart rules' door; the diabetes card's is the same for
    a doctor of the endocrinology panel."""
    from flask import abort, flash, redirect, request, url_for
    from flask_login import current_user

    from app.i18n import t
    from app.models import ActivityLog, ParentCardText
    from app.utils import parents_cards as pc
    from app.utils.facility import module_enabled

    # The door first, whatever the key: the panels part on, and the
    # administrator or a doctor who works the card's panel.
    if not module_enabled(MODULE):
        abort(404)
    if not (current_user.is_admin or pc.can_approve(current_user, key)
            or (pc.card(key) is None and pc.doors_for(current_user))):
        abort(403)
    c = pc.card(key) or abort(404)
    may_approve = pc.can_approve(current_user, key)
    heart = c.get("panel") == "cardiology"
    if request.method == "POST":
        action = request.form.get("action", "")
        here = url_for("panels.parents_card", key=key)
        if action in ("on", "off"):
            try:
                pc.set_on(key, action == "on", current_user)
            except PermissionError:
                abort(403)
            ActivityLog.record(f"parents_card_{action}", user_id=current_user.id,
                               entity="setting", detail=key)
            db.session.commit()
            flash(t("parents_card.saved_" + action), "success" if action == "on" else "warning")
            return redirect(here)
        if action == "reads" and pc.reads_allowed(key):
            before = pc.reads_config(key)
            try:
                after = pc.set_reads(key, request.form.getlist("reads"), current_user)
            except PermissionError:
                abort(403)
            if after != before:
                ActivityLog.record("parents_card_reads", user_id=current_user.id, entity="setting",
                                   detail=f"{key}: {','.join(before) or '-'} -> {','.join(after) or '-'}")
            db.session.commit()
            flash(t("parents_card.reads_saved"), "success")
            return redirect(here + "#reads")
        if action == "draft":
            n = min(request.form.get("n", type=int) or 0, pc.MAX_LINES + 5)
            lines = [{"ar": request.form.get(f"ar_{i}"), "en": request.form.get(f"en_{i}"),
                      "source": request.form.get(f"source_{i}"), "url": request.form.get(f"url_{i}")}
                     for i in range(n) if not request.form.get(f"drop_{i}")]
            try:
                row = pc.save_draft(key, lines, current_user)
            except ValueError:
                flash(t("parents_card.empty"), "danger")
                return redirect(here)
            ActivityLog.record("parents_card_draft", user_id=current_user.id,
                               entity="parent_card_text", entity_id=row.id,
                               detail=f"{key} v{row.version} ({len(row.lines)})")
            db.session.commit()
            flash(t("parents_card.drafted", v=row.version), "success")
            return redirect(here)
        if action in ("approve", "retire"):
            row = db.session.get(ParentCardText, request.form.get("id", type=int) or 0)
            if row is None or row.card != key:
                abort(404)
            if action == "approve" and not request.form.get("checked"):
                flash(t("parents_card.tick_checked"), "danger")
                return redirect(here)
            try:
                before = pc.approve(row, current_user) if action == "approve" else pc.retire(row, current_user)
            except PermissionError:
                abort(403)
            except ValueError:
                abort(400)
            ActivityLog.record(f"parents_card_{action}d", user_id=current_user.id,
                               entity="parent_card_text", entity_id=row.id,
                               detail=f"{key} v{row.version}"
                                      + (f" (v{before.version} retired)" if action == "approve" and before else ""))
            db.session.commit()
            flash(t(f"parents_card.{action}d", v=row.version), "success")
            return redirect(here)
        abort(400)
    return render_template("panels/parents_card.html", key=key, card=c, on=pc.on(key),
                           may_approve=may_approve, lines=pc.working_lines(key),
                           approved=pc.approved(key), draft=pc.draft(key),
                           versions=pc.versions(key)[:10], max_lines=pc.MAX_LINES,
                           reads=pc.reads_config(key), symptoms=pc.symptoms(key),
                           shipped=not pc.versions(key), heart=heart,
                           conditions=pc.conditions_of(key), reads_allowed=pc.reads_allowed(key),
                           uploads_on=_uploads_on())
