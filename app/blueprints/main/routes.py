"""Main routes: landing redirect, dashboard, in-app guide and user profile."""
import os
import uuid

from flask import (
    abort, current_app, flash, g, jsonify, redirect, render_template, request,
    url_for,
)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app.data_home import upload_dir
from app.blueprints.main import main_bp
from app.extensions import db
from app.i18n import t
from app.models import ActivityLog, User
from app.models.user import clamp_print_scale
from app.utils import restart as _restart  # noqa: F401 — stamps STARTED now
from app.utils.decorators import admin_required, client_ip

ALLOWED_IMG = {"png", "jpg", "jpeg", "webp", "svg", "gif"}
PROFESSIONAL_TITLES = ["Professor", "Consultant", "Specialist", "Lecturer",
                       "Resident", "GP"]
IMAGE_FIELDS = {"photo", "signature_file", "stamp_file", "personal_logo"}


@main_bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@main_bp.route("/healthz")
def healthz():
    """Is this program actually answering? — for the watchdog on the server.

    Restarting a crashed process is the easy half. A program that is *running*
    and not answering — a locked database, a thread pool with nothing left —
    looks identical to a healthy one from outside, and it is the half a clinic
    actually meets: the server is up, the icon is there, and nobody can book a
    patient.

    So this touches the database. A route that only proves Python is alive
    would answer happily through exactly the failure it exists to catch.

    Deliberately open, and deliberately dull: a status, a version, and nothing
    that names the clinic or counts its patients. A watchdog cannot log in,
    and a health check that needs a session is one that reports "unhealthy"
    every time somebody's cookie expires.
    """
    from flask import jsonify

    from app.utils.version import APP_VERSION

    try:
        db.session.execute(db.text("SELECT 1")).scalar()
    except Exception as exc:  # noqa: BLE001 — any failure here is the answer
        current_app.logger.warning("health check failed: %s", exc)
        return jsonify({"status": "error", "database": False}), 503
    # When this process started: the page waiting on a restart or an update
    # tells the new process from the old one by it (``utils/restart``).
    return jsonify({"status": "ok", "database": True, "version": APP_VERSION,
                    "started": _restart.STARTED})


# Age groups (upper bound in days, 365-day years) — see clinical reference.
AGE_GROUPS = [
    ("newborn", 30),       # 1st month of life: 0–30 days
    ("infant", 730),       # infant: 1 month – 2 years
    ("toddler", 1825),     # toddler: 2–5 years
    ("school", 4380),      # school age: 5–12 years
    ("adolescent", 6570),  # adolescent: 12–18 years
    ("over", None),        # over age: > 18 years
]


def _age_group(days):
    if days is None:
        return "over"
    for key, upper in AGE_GROUPS:
        if upper is None or days <= upper:
            return key
    return "over"


def _greeting_key(hour):
    """Time-of-day greeting bucket (local server time)."""
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    return "evening"


def _doctor_home(user):
    """Live queue snapshot for a doctor's personalised home panel: today's
    waiting / in-progress / scheduled patients for this doctor, ordered by time,
    plus counts and the patient currently in the room. Cheap — one indexed query
    over today's appointments for this doctor."""
    from datetime import datetime as _dt

    from app.models import Appointment

    today = _dt.now().date()
    appts = (Appointment.query
             .filter(Appointment.appt_date == today,
                     Appointment.doctor_id == user.id)
             .order_by(Appointment.appt_time)
             .all())
    counts = {
        "waiting": sum(1 for a in appts if a.status == "waiting"),
        "scheduled": sum(1 for a in appts if a.status == "scheduled"),
        "in_progress": sum(1 for a in appts if a.status == "in_progress"),
        "completed": sum(1 for a in appts if a.status == "completed"),
        "total": len(appts),
    }
    current = next((a for a in appts if a.status == "in_progress"), None)
    # The live queue: who is checked in and who is still expected (not the ones
    # already seen / cancelled / no-show), most-imminent first.
    queue = [a for a in appts if a.status in ("waiting", "scheduled")]
    return {"queue": queue, "current": current, "counts": counts, "date": today}


def _clinic_now(user):
    """What the whole clinic is doing, for whoever runs it.

    **The gap this closes.** `_doctor_home` is pinned to
    ``doctor_id == user.id``, which is right for a doctor and wrong for the
    one who owns the place: a doctor holding full admin saw the same four
    numbers and the same single queue as the newest locum, and nothing on the
    dashboard said what the clinic was doing. The whole-clinic view already
    existed — it is what the board draws when no doctor is picked — so this
    reaches for that rather than growing a second version of it.

    Two audiences, and they are not the same person twice. A doctor who runs
    the clinic gets this **as well as** their own queue, because they are
    still seeing patients. An admin who is not a practitioner gets only this,
    and used to get nothing at all: the condition on the dashboard panel asked
    whether you were a doctor, so the manager of a four-doctor clinic opened
    the program to a screen that told them nothing about it.

    Returns ``None`` for anybody who is not an admin, so the caller does not
    have to know the rule twice.
    """
    from sqlalchemy.orm import selectinload

    from app.models import Appointment
    from app.utils.clinic_now import _clinics_now, _red_flags
    from app.utils.clock import local_today

    if not getattr(user, "is_admin", False):
        return None
    if not user.can_access("appointments"):
        return None

    today = local_today()
    # Both loaded up front. Each card names its doctor and the child in the
    # room, so without this it is two lazy loads per عيادة on the screen the
    # program opens to — the shape the query-ceiling test exists to catch, and
    # it caught this one.
    appts = (Appointment.query
             .options(selectinload(Appointment.doctor),
                      selectinload(Appointment.patient))
             .filter(Appointment.appt_date == today)
             .order_by(Appointment.appt_time).all())
    flags = _red_flags(appts)
    live = [a for a in appts if a.status not in ("cancelled", "no_show")]
    return {
        "clinics": _clinics_now(appts, today, flags),
        "counts": {
            "waiting": sum(1 for a in live if a.status in ("waiting", "scheduled")),
            "in_progress": sum(1 for a in live if a.status == "in_progress"),
            "completed": sum(1 for a in live if a.status == "completed"),
            "total": len(live),
            # Counted rather than inferred from the cards: a doctor with an
            # empty day has no card, and "how many doctors are in today" is
            # not the same question as "how many cards are on the screen".
            "doctors": len({a.doctor_id for a in live if a.doctor_id}),
        },
        # The children nobody should be leaving in a waiting room. Reception
        # watches this on the board; the person running the clinic has had no
        # way to see it without going and looking.
        "urgent": sum(1 for f in flags.values() if f.get("level") == "urgent"),
        "date": today,
    }


@main_bp.route("/dashboard")
@login_required
def dashboard():
    # Patient classification now lives on the dedicated analytics page
    # (patients.analytics), linked from here.
    from datetime import datetime as _dt

    from app.models import Setting

    ctx = {"greeting": _greeting_key(_dt.now().hour)}
    # A half-configured clinic should learn it here, not on the first busy
    # morning with a family at the desk. Admins only — a receptionist can do
    # nothing about a missing till, and a banner nobody can act on is noise.
    ctx["setup"] = None
    if current_user.is_admin:
        from app.utils.readiness import dismissed, summary

        state = summary()
        if not state["ready"] and not dismissed():
            ctx["setup"] = state
    # Whether bookings are paused is read for **everyone**, not only the doctor
    # who can flip it. It used to be set inside the doctor-home branch, so the
    # banner lived inside a card reception never sees: the doctor paused
    # booking, watched their own screen say so, and reception carried on with no
    # idea. The person the pause is aimed at was the one person not told.
    ctx["booking_open"] = Setting.get("clinic_booking_open", "1") != "0"
    # Doctors (and practitioners standing in as one) get a live home panel of
    # their own queue. Whoever runs the clinic also gets the clinic — the two
    # are separate questions and the same person often has both.
    if current_user.role == "doctor" or getattr(current_user, "is_practitioner", False):
        ctx["home"] = _doctor_home(current_user)
    # Not «clinic»: that name is the clinic's own identity in every template
    # (the sidebar's name and logo, ``inject_clinic_settings``), and this card
    # shadowed it — the dashboard showed the program's default name.
    ctx["clinic_today"] = _clinic_now(current_user)
    return render_template("main/dashboard.html", **ctx)


@main_bp.route("/session/token")
@login_required
def fresh_token():
    """A new form token for a page that has been open a long time.

    «لما حاولت اعمل ادمشن حصل كده» — *The CSRF token has expired.* A token
    lives an hour, and the bed map is a screen a ward leaves open all shift:
    it refreshes its own data and never the page, so the token in its admit
    form was an hour old by mid-morning and the admission was refused.

    The page asks here (``base.html``) and puts the new token wherever the
    old one was. **Nothing is loosened by it**: the answer is readable only by
    our own pages — no cross-origin page can read a same-origin JSON reply —
    and only by somebody signed in, and a POST still needs a token that
    matches this session exactly as before.
    """
    from flask import jsonify
    from flask_wtf.csrf import generate_csrf

    reply = jsonify({"token": generate_csrf()})
    reply.headers["Cache-Control"] = "no-store"
    return reply


@main_bp.route("/live/<kind>/<int:ident>")
@login_required
def live_fingerprint(kind, ident):
    """A short answer to "has this screen's data changed since I loaded it?".

    One endpoint for every screen that wants to know, because the alternative
    is a poll route per blueprint and a fingerprint that drifts out of step
    with what its screen actually shows.

    The kinds come from a fixed map, not from the URL: a name arriving here is
    looked up, never called. And it is behind the ordinary login — the answer
    is a hash, but *whether it changed* still tells you something about a
    patient, so it is not public.
    """
    from flask import abort, jsonify

    from app.utils.live import FINGERPRINTS

    build = FINGERPRINTS.get(kind)
    if build is None:
        abort(404)
    return jsonify({"fp": build(ident)})


@main_bp.route("/guide")
@login_required
def guide():
    """The user guide, cut to what the signed-in user is allowed to do.

    It used to render the same page for everyone: admin, doctor and reception
    measured 4,193 / 4,114 / 4,075 characters — the difference was the name in
    the top bar. So a receptionist was taught the doctor's statement of account
    and how to write a prescription, neither of which opens for them, while the
    parts that *are* their job sat between the two.

    ``?all=1`` puts the rest back, clearly marked as outside your permissions,
    because "what would I be able to do as a doctor" is a fair question and
    hiding the answer only sends people to ask somebody.
    """
    from app.utils.facility import module_enabled
    from app.utils.handbook import CAPABILITY_LABELS, SECTIONS, sections_for

    from flask import g

    from app.models import Role

    show_all = request.args.get("all") == "1"
    role = Role.query.filter_by(name=current_user.role).first()
    lang = getattr(g, "lang", "ar")
    role_label = (role.label(lang) if role is not None
                  else t(f"roles.{current_user.role}"))
    mine = sections_for(current_user, module_enabled)
    mine_keys = {s["key"] for s in mine}
    sections = SECTIONS if show_all else mine
    return render_template(
        "main/guide.html",
        sections=sections,
        mine_keys=mine_keys,
        role_label=role_label,
        show_all=show_all,
        hidden_count=len(SECTIONS) - len(mine),
        my_modules=[m for m in current_user.modules if module_enabled(m)],
        my_capabilities=[(c, CAPABILITY_LABELS[c]) for c in CAPABILITY_LABELS
                         if current_user.can(c)],
    )


@main_bp.route("/set-theme", methods=["POST"])
@login_required
def set_theme():
    """Persist the user's appearance preference: light / dark / system."""
    theme = (request.form.get("theme") or "").strip()
    if theme not in ("light", "dark", "system"):
        theme = "light"
    current_user.theme = theme
    db.session.commit()
    return {"theme": theme}


@main_bp.route("/icd-search")
@login_required
def icd_search():
    """JSON: the ICD classification, for every screen that records a diagnosis.

    The same question already had two answers — ``visits.icd`` and
    ``prescriptions.icd_search`` — and a comment in the first one saying so.
    A third screen needed it (the patient file's problem list, which had no
    search at all and three text boxes instead), and the honest way to give it
    one is to stop having two.

    Here rather than in ``visits`` for the reason ``doctor_search`` is here: a
    clinic can switch the prescriptions module off, and the diagnosis picker
    on the patient file must not go with it. Behind the ordinary login and no
    module gate, because a classification is not patient data — it is the same
    published list on every machine, and the query carries nothing about
    anybody.

    **Searches every version that has codes on this machine.** It never took a
    version and never should: a doctor typing "asthma" wants the code, not a
    quiz about which classification it is in.
    """
    from flask import jsonify

    from app.utils.icd import search_icd

    return jsonify(search_icd(request.args.get("q"), limit=15))


#: Who asks "which child?" on a screen of their own — the desk, the till,
#: the inbox, the clinical rooms. Anybody else has no list of children to
#: search.
_PATIENT_SEARCHERS = ("patients", "appointments", "visits", "messages",
                      "emergency", "beds", "finance")


@main_bp.route("/patient-search")
@login_required
def patient_search():
    """JSON: the children a search matches, for every screen that picks one.

    Several screens rendered the first five hundred active files into a
    ``<select>`` — or filtered them in the browser — which is a long list in a
    clinic and, past the five hundredth child, a child who cannot be found at
    all. This searches every file, the way every patient search does
    (``apply_patient_search``: name in either language, file number, guardian,
    phone, date of birth), and answers fifteen at a time.
    """
    from flask import abort, g, jsonify

    from app.models import Patient
    from app.utils.patients import apply_patient_search

    user = current_user
    if not (user.is_admin or getattr(user, "can_collect", False)
            or any(user.can_access(m) for m in _PATIENT_SEARCHERS)):
        abort(403)
    query = (request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify([])
    lang = getattr(g, "lang", "ar")
    rows = (apply_patient_search(Patient.query.filter(Patient.is_active.is_(True)), query)
            .order_by(Patient.full_name).limit(15).all())
    return jsonify([{"id": p.id, "name": p.display_name(lang),
                     "number": p.patient_number} for p in rows])


@main_bp.route("/doctor-search")
@login_required
def doctor_search():
    """JSON: the clinic's doctors, for every screen that has to pick one.

    The same list already existed behind ``prescriptions.doctor_search`` and
    exactly one screen used it — the prescription. Every other screen that
    asks "which doctor" (the schedules, the day board, the roster, the
    statements, the invoices, the discounts) still renders the whole list into
    a ``<select>``, which is fine at four doctors and is the screen at forty.

    It lives here rather than in ``prescriptions`` because reception needs it
    on the appointments board and has no prescriptions module — and a clinic
    can switch that module off entirely, which would take the doctor picker on
    unrelated screens with it.

    Nothing here is newly exposed: this is the same set of names those screens
    already render into their dropdowns for the same signed-in users. The
    screens keep their own module gates; this only answers the filter.

    An empty query returns everybody, because a clinic has a handful of
    doctors and making somebody guess the first two letters of a list that
    short is not searching, it is a hurdle.
    """
    from flask import g, jsonify

    from app.utils.appointments import list_doctors

    query = (request.args.get("q") or "").strip()
    lang = getattr(g, "lang", "ar")
    rows = list_doctors()
    if query:
        needle = query.lower()

        def matches(user):
            for field in (user.full_name, user.full_name_en,
                          user.rx_display_name, user.rx_display_name_en,
                          user.username, user.specialty):
                if field and needle in field.lower():
                    return True
            return False

        rows = [u for u in rows if matches(u)]
    return jsonify([
        {"id": u.id, "name": u.display_name(lang),
         "number": u.specialty or u.job_title or ""}
        for u in rows[:20]])


@main_bp.route("/about")
@login_required
def about():
    """What the program is, who made it, and what it does not do yet.

    It held three lines — name, version, licence. Everything else a person
    might reasonably ask lived in ``ROADMAP.md``, which nobody in a clinic is
    ever going to open.
    """
    from app.utils import project

    # Read once and handed to the template twice — the block a person copies
    # and the warning under it have to be talking about the same backup.
    support = project.support()

    from app.models.about_person import photo_path_of

    return render_template(
        "main/about.html",
        # One resolver for both shapes a stored photograph can take — an
        # upload, or a file that ships with the program. Handed to the
        # template rather than repeated in it, so the edit form's thumbnail
        # and the page's circle cannot disagree about where a picture is.
        photo_src=photo_path_of,
        summary=project.SUMMARY,
        principles=project.PRINCIPLES,
        people=project.people(),
        facts=project.facts(),
        support=support,
        staff=project.creditable_staff(),
        support_lines=project.support_lines(support),
        plan=[("done", "منجز وشغّال", "Done and running", project.DONE),
              ("building", "شغّال دلوقتي", "In progress", project.BUILDING),
              ("next", "الجاي", "Next", project.NEXT),
              ("deferred", "مؤجّل عن قصد", "Deliberately deferred",
               project.DEFERRED)],
    )


@main_bp.route("/about/people", methods=["POST"])
@login_required
def about_people():
    """Edit the credits from the page they appear on (admins only).

    The doctors a clinic credits are different in every installation, so the
    names are the clinic's to write — a real person's details do not belong
    compiled into the program. Four actions on one endpoint, the same shape
    the device-measurements screen uses: the developer block, and add / edit /
    delete for each credited person.
    """
    from app.utils import project

    if not current_user.is_admin:
        flash(t("auth.no_permission"), "danger")
        return redirect(url_for("main.about"))

    action = (request.form.get("action") or "developer").strip()
    if action == "add":
        if project.add_person(request.form, request.files) is None:
            flash(t("about.person_needs_name"), "warning")
            return redirect(url_for("main.about"))
    elif action == "edit":
        project.edit_person(request.form.get("id"), request.form, request.files)
    elif action == "delete":
        project.delete_person(request.form.get("id"))
    else:
        project.save_people(request.form, request.files)

    db.session.commit()
    flash(t("common.saved"), "success")
    return redirect(url_for("main.about"))


@main_bp.route("/set-sidebar", methods=["POST"])
@login_required
def set_sidebar():
    """Persist whether the sidebar is full-width or an icon rail."""
    mode = (request.form.get("sidebar") or "").strip()
    current_user.sidebar = "rail" if mode == "rail" else "full"
    db.session.commit()
    return {"sidebar": current_user.sidebar}


@main_bp.route("/my-clinic")
@login_required
def my_clinic():
    """A doctor's own screen: what they saw, and what it earned.

    Asked for by name — *"عايز أعمل شاشة الطبيب يشوف فيها حالاته… نصيبه قد إيه
    النهارده، على مدار الشهر… شاف كام حالة جديدة، شاف كام حالة بأنواعها"* — and
    then asked again why it was a card on the dashboard instead of a screen.
    Fairly: the dashboard answers *right now*, at a glance, and this answers
    *how am I doing*, which needs a window of time and room to read.

    **Two audiences, one screen.** A doctor sees their own work and cannot ask
    about anybody else's. Whoever runs the clinic can ask about any of them,
    from the same screen — because the alternative is the difference between
    the two living in three places that have to agree.

    The window is any two dates, defaulting to this month so the commonest
    question — "what have I done this month" — costs no clicks.
    """
    from datetime import datetime

    from app.utils import doctor_work
    from app.utils.appointments import list_doctors
    from app.utils.clock import local_today

    today = local_today()

    def _date(name, fallback):
        raw = (request.args.get(name) or "").strip()
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            return fallback

    date_from = _date("date_from", today.replace(day=1))
    date_to = _date("date_to", today)
    # A range typed backwards is a mistake, not a request for nothing: the
    # screen would answer with zeros and look like a clinic that did nothing.
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    doctors = list_doctors() if current_user.is_admin else []
    # The scope rule, in one place. A doctor is their own subject and cannot
    # ask about another's earnings by editing the address; whoever runs the
    # clinic may pick anybody. Checked against the list rather than trusted,
    # so an id that is not a practitioner cannot be asked about either.
    asked = request.args.get("doctor_id", type=int)
    if current_user.is_admin and asked in {d.id for d in doctors}:
        subject_id = asked
    elif current_user.is_admin and doctors:
        subject_id = current_user.id if any(
            d.id == current_user.id for d in doctors) else doctors[0].id
    else:
        subject_id = current_user.id

    subject = db.session.get(User, subject_id)
    if subject is None:
        abort(404)
    # Somebody who is neither a practitioner nor an admin has no work of this
    # kind to show, and an empty screen would read as a broken one.
    if not (current_user.is_admin
            or current_user.role == "doctor"
            or getattr(current_user, "is_practitioner", False)):
        abort(403)

    work = doctor_work.summary(subject_id, date_from, date_to,
                               getattr(g, "lang", "ar"))
    from app.models import RefundNotice

    return render_template(
        "main/my_clinic.html", work=work, subject=subject,
        doctors=doctors, date_from=date_from, date_to=date_to,
        today=today,
        # Money that went back out of this doctor's work, and the place they
        # answer it. Here rather than in a feed of its own because it is a
        # number off the account this screen exists to show — see
        # app/models/refund_notice.py.
        refund_notices=RefundNotice.for_doctor(subject_id, limit=20),
        # A doctor answers their own notices; an owner reading somebody
        # else's screen is looking, not objecting on their behalf.
        may_object=(subject_id == current_user.id),
        # The shortcuts a person actually asks for, so the commonest windows
        # are not a date-picker exercise.
        month_start=today.replace(day=1),
    )



@main_bp.route("/popup/seen", methods=["POST"])
@login_required
def popup_seen():
    """This pop-up has been shown; do not show it again.

    Stamps the notice's own ``seen_at``, so the thing that stops it appearing
    is the same fact the record already carries rather than a second one kept
    beside it.
    """
    from app.utils import popups

    ok = popups.mark_seen(current_user, request.form.get("notice_id", type=int))
    if ok:
        db.session.commit()
    return jsonify({"ok": bool(ok)})


@main_bp.route("/popup/mute", methods=["POST"])
@login_required
def popup_mute():
    """Stop this kind of pop-up for this person.

    **The bell is not touched.** What is being switched off is an
    interruption, not the information: the count keeps counting and «عيادتي»
    keeps the list, which is what makes it safe to respect the request at all.
    """
    from app.utils import popups

    kind = (request.form.get("kind") or "").strip()
    if kind not in popups.KINDS:
        return jsonify({"ok": False}), 400
    current_user.mute_popup(kind)
    db.session.commit()
    return jsonify({"ok": True, "where": t("popup.moved_to_bell")})


@main_bp.route("/my-clinic/refund/<int:notice_id>/object", methods=["POST"])
@login_required
def refund_object(notice_id):
    """The doctor's answer to a refund on their work.

    **It stops nothing, and that is deliberate.** The money went back over the
    counter before this row existed; a disagreement cannot un-hand it, and a
    program that pretended otherwise would hold a family at the desk waiting
    for somebody who is with a patient. What it does is put the disagreement
    on the record, in front of the desk that made it and the manager who reads
    the day.
    """
    from datetime import datetime

    from app.models import RefundNotice
    from app.utils.decorators import client_ip

    notice = db.get_or_404(RefundNotice, notice_id)
    # Their own notice, not somebody else's. Checked rather than trusted to
    # the absence of a button.
    if notice.doctor_id != current_user.id:
        abort(403)
    notice.objected_at = datetime.utcnow()
    notice.objection_note = (request.form.get("note") or "").strip()[:300] or None
    ActivityLog.record("refund.object", user_id=current_user.id,
                       entity="invoice", entity_id=notice.invoice_id,
                       detail=f"{notice.amount}", ip_address=client_ip())
    db.session.commit()
    flash(t("refunds.objection_sent"), "info")
    return redirect(url_for("main.my_clinic"))


@main_bp.route("/update")
@main_bp.route("/update/install")
@admin_required
def update_available():
    """The old addresses, both pointing at the one screen.

    There used to be a second screen here. The version, the check button and
    the release notes were in settings; the steps and the install button were
    on this page; and for a while both were called "update" in the address
    bar, so history and bookmarks could not tell them apart. Asked for after
    living with it: *"خليها كلها من مكان واحد وخلاص علشان ما نتهش"*.

    Kept as redirects rather than removed: a clinic that bookmarked either
    name should land on the screen, not on a 404.
    """
    return redirect(url_for("settings.index", _anchor="update"))


@main_bp.route("/update/start", methods=["POST"])
@admin_required
def update_start():
    """Close the clinic and let a separate program do the update.

    The distinction this route exists to keep: **the update does not happen
    here.** It starts an external script, hands it this process's id, and that
    script sits watching until this process is gone before it writes anything.
    Then the program closes itself.

    Replacing the files a running Python process is executing is not a
    theoretical problem — half the modules on disk are the new version while
    half of what is in memory is the old one, and nobody finds out until a
    request lands on the seam. So nothing is replaced while anybody could be
    served.

    The exit is deferred by a couple of seconds so this page can actually be
    delivered; a request that dies mid-response leaves the admin looking at a
    browser error and no idea whether anything started. The updater takes a
    full backup before it touches a file, which is the safety net under all
    of this.
    """
    from app.utils import updates
    from app.utils.updates import remembered

    if not remembered():
        flash(t("update.none"), "info")
        return redirect(url_for("settings.index", _anchor="update"))
    if not updates.can_hand_off() or not updates.hand_off():
        # Nothing was started, so nothing is closing. The clinic carries on
        # and the admin is told to do it the way that always works.
        flash(t("update.handoff_failed"), "danger")
        return redirect(url_for("settings.index", _anchor="update"))

    ActivityLog.record("app.update_started", user_id=current_user.id,
                       entity="app", entity_id=None)
    db.session.commit()

    updates.close_after()
    from app.utils.version import APP_VERSION
    return render_template("main/update_started.html", before=_restart.STARTED,
                           old_version=APP_VERSION)


@main_bp.route("/server/restart", methods=["POST"])
@admin_required
def server_restart():
    """«أعد تشغيل السيرفر»: close, and ``serve.bat`` starts it again at once
    (``utils/restart``). The page that answers counts until the new process
    answers and then takes the admin back."""
    from app.utils.version import APP_VERSION

    if not _restart.supported():
        flash(t("restart.not_here"), "danger")
        return redirect(url_for("settings.index", tab="update", _anchor="update"))
    ActivityLog.record("app.server_restart", user_id=current_user.id,
                       entity="app", entity_id=None)
    db.session.commit()
    before = _restart.STARTED
    _restart.request()
    return render_template("main/restart_started.html", before=before,
                           old_version=APP_VERSION)


@main_bp.route("/beat")
@login_required
def beat():
    """Once a minute from any open page, while it is on screen: the bell's
    count now, and the messages nobody opened — so the bell moves and «a new
    message arrived» shows without a reload. After answering, the same work
    the day board's refresh does (``utils/heartbeat``): the relay's messages
    are collected wherever the program is open, not only on two screens."""
    from app.utils import heartbeat, notifications

    try:
        items = notifications.get_notifications(current_user)
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        items = []
    unread, last = 0, None
    if current_user.can_access("messages"):
        try:
            from app.utils.inbox import unread_count

            unread = unread_count()
            if unread:
                # «واتساب — الأم · سارة»: which channel, and who.
                from app.utils.who_wrote import latest_unread

                last = latest_unread(getattr(g, "lang", "ar"))
        except Exception:  # noqa: BLE001
            unread = 0
    ratings = next((i["count"] for i in items
                    if i.get("key") in ("new_ratings", "new_ratings_low")), 0)
    # «طلب خصم» for a manager, with «موافق / لا» on the pop-up itself; and
    # the answer for whoever asked (``utils/discount_approval``).
    discounts = next((i["count"] for i in items if i.get("key") == "discount_requests"), 0)
    answers = next((i["count"] for i in items if i.get("key") == "discount_answered"), 0)
    dlast = alast = None
    try:
        from app.utils import discount_approval

        if discounts:
            dlast = discount_approval.latest_pending()
        if answers:
            alast = discount_approval.latest_answer(current_user)
    except Exception:  # noqa: BLE001
        pass
    resp = jsonify({"bell": sum(i.get("count", 0) for i in items), "unread": unread,
                    "ratings": ratings, "last": last, "discounts": discounts,
                    "dlast": dlast, "answers": answers, "alast": alast})
    resp.headers["Cache-Control"] = "no-store"
    return heartbeat.after_response(resp)


@main_bp.route("/notifications/dismiss", methods=["POST"])
@login_required
def notif_dismiss():
    """Mark a bell alert as seen so it drops from the count (click-to-dismiss)."""
    from app.utils import notifications

    key = (request.form.get("key") or "").strip()
    if key:
        notifications.dismiss(current_user, key)
    return {"ok": True, "key": key}


@main_bp.route("/notifications/dismiss-all", methods=["POST"])
@login_required
def notif_dismiss_all():
    """Mark every current bell alert as seen so the bell clears."""
    from app.utils import notifications

    notifications.dismiss_all(current_user)
    return {"ok": True}


def _users_dir():
    path = upload_dir("users")
    os.makedirs(path, exist_ok=True)
    return path


def _save_image(field):
    file = request.files.get(field)
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_IMG:
        return None
    name = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(_users_dir(), secure_filename(name)))
    return name


def _remove_image(name):
    if not name:
        return
    path = os.path.join(_users_dir(), name)
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


@main_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    u = current_user
    if request.method == "POST":
        # A new password too short is refused before anything is saved, so
        # the person is not left wondering which half of the form went in.
        new_pw = request.form.get("password") or ""
        if new_pw:
            from app.utils.passwords import problem

            short = problem(new_pw)
            if short:
                flash(short, "danger")
                return redirect(url_for("main.profile"))
        u.full_name = (request.form.get("full_name") or u.full_name).strip()
        u.full_name_en = (request.form.get("full_name_en") or "").strip() or None
        u.phone = (request.form.get("phone") or "").strip() or None
        u.email = (request.form.get("email") or "").strip() or None
        u.job_title = (request.form.get("job_title") or "").strip() or None
        u.branch = (request.form.get("branch") or "").strip() or None
        u.accent_color = (request.form.get("accent_color") or "").strip() or None

        # UI personalization.
        # The same three as the top bar. This field knew two, so saving the
        # page quietly turned «زي الجهاز» chosen up there back into light.
        # A form that does not post the field leaves the choice alone.
        theme = request.form.get("theme")
        if theme is not None:
            u.theme = theme if theme in ("light", "dark", "system") else "light"
        u.sidebar_look = "glass" if request.form.get("sidebar_look") == "glass" else None
        scale = (request.form.get("font_scale") or "md").strip()
        u.font_scale = scale if scale in ("sm", "md", "lg") else "md"
        landing = (request.form.get("default_landing") or "").strip()
        u.default_landing = landing if landing and u.can_open(landing) else None

        if u.role == "doctor":
            u.rx_display_name = (request.form.get("rx_display_name") or "").strip() or None
            u.rx_display_name_en = (
                request.form.get("rx_display_name_en") or "").strip() or None
            title = (request.form.get("professional_title") or "").strip()
            u.professional_title = title if title in PROFESSIONAL_TITLES else None
            u.specialty = (request.form.get("specialty") or "").strip() or None
            u.sub_specialties = (request.form.get("sub_specialties") or "").strip() or None
            u.print_title_ar = (request.form.get("print_title_ar") or "").strip() or None
            u.print_title_en = (request.form.get("print_title_en") or "").strip() or None
            u.license_no = (request.form.get("license_no") or "").strip() or None
            u.rx_template_id = request.form.get("rx_template_id", type=int) or None
            # Their own quick phrases are edited on their own screen
            # (``visits.phrases_screen``) and deliberately not written here:
            # this form does not post them, and a blank read as "clear it"
            # would wipe a doctor's list every time they changed their photo.

        for field in IMAGE_FIELDS:
            saved = _save_image(field)
            if saved:
                _remove_image(getattr(u, field))
                setattr(u, field, saved)

        # How big the two that print come out on paper. What is already
        # stored is the fallback, so a form that does not carry the slider —
        # and there are several that post to this route — cannot return a
        # doctor's stamp to the default by staying silent.
        for key in ("signature_scale", "stamp_scale"):
            if key in request.form:
                setattr(u, key, clamp_print_scale(request.form.get(key),
                                                  getattr(u, key) or 100))

        if new_pw:
            u.set_password(new_pw)
            # One's own password is never a temporary one (أ-٤).
            from app.utils import two_factor
            two_factor.mark_temporary(u, False)
            # …and the person's other devices are signed out; this one stays (أ-٥).
            from app.utils import user_sessions
            user_sessions.end_all(u, "password", by=u.id, keep_current=True)
            ActivityLog.record("profile.password", user_id=u.id, entity="user",
                               entity_id=u.id,
                               detail=f"{u.username} — password: changed",
                               ip_address=client_ip())

        ActivityLog.record("profile.update", user_id=u.id, entity="user",
                           entity_id=u.id, detail=u.username)
        db.session.commit()
        flash(t("profile.saved"), "success")
        return redirect(url_for("main.profile"))

    from app.models import RxPrintTemplate
    templates = (RxPrintTemplate.query.order_by(RxPrintTemplate.name).all()
                 if u.role == "doctor" else [])
    return render_template("main/profile.html", titles=PROFESSIONAL_TITLES,
                           rx_templates=templates)


@main_bp.route("/profile/image/<field>/delete", methods=["POST"])
@login_required
def profile_image_delete(field):
    if field in IMAGE_FIELDS:
        _remove_image(getattr(current_user, field))
        setattr(current_user, field, None)
        db.session.commit()
        flash(t("profile.image_removed"), "info")
    return redirect(url_for("main.profile"))


# Enough to pick from while typing; more than this and the next letter is the
# better answer.
NAV_FIND_LIMIT = 8


@main_bp.route("/nav/find")
@login_required
def nav_find():
    """The search at the top of the side menu: the children it finds.

    The pages are found in the browser, among the doors this person's menu
    already has, so a page they may not open is never offered. The children
    come from here, and only to whoever can open the patients' files — the
    same search every patient list uses (`utils/patients.apply_patient_search`),
    so a child found on the list is found here.
    """
    from app.models import Patient
    from app.utils.nav_menu import find_on
    from app.utils.patients import apply_patient_search

    q = (request.args.get("q") or "").strip()
    if len(q) < 2 or not find_on() or not current_user.can_open("patients"):
        return jsonify([])
    lang = getattr(g, "lang", "ar")
    rows = (apply_patient_search(
        Patient.query.filter(Patient.is_active.is_(True)), q)
        .order_by(Patient.full_name).limit(NAV_FIND_LIMIT).all())
    return jsonify([
        {"name": p.display_name(lang), "number": p.patient_number or "",
         "url": url_for("patients.view", patient_id=p.id)}
        for p in rows])
