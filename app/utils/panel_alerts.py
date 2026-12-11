"""What each specialty asked the program to watch for, and what it can answer.

The survey's fourth question per specialty is *"متى ينبّهك البرنامج من نفسه؟"*,
and between them the answers name sixty alerts. They are not one kind of thing,
and treating them as one kind is how a screen ends up either silent or lying.

Sorted by what each actually needs — the classification lives in the catalogue
beside every alert, so a panel can say what it watches for even where nothing
watches yet:

``overdue``
    A date the program already holds. "The follow-up was booked and the child
    did not come." Nothing has to be invented; the appointment is in the file.

``trend``
    A comparison between two visits — EF lower than last time, seizures more
    than last month. No absolute number is needed, but two readings are, and
    which difference *matters* is often a number after all.

``number``
    A threshold the **clinic** sets. HbA1c above the figure you wrote,
    saturation below yours, ferritin over your limit. The survey refuses to
    supply one — its own answer for cardiology is *"لا يوجد رقم موحّد"* — and
    this program does not invent clinical numbers. So these are declared and do
    not fire until a clinic writes its figure down.

``cross_check``
    A drug, allergy or vaccine knowledge base the program does not have: "a
    medicine contraindicated in asthma was prescribed", "penicillin allergy
    before the antibiotic". Real, valuable, and not buildable by guessing.

``doctor``
    Something only a person can notice — a skill lost, a relapse. The program
    cannot deduce it and should not pretend to.

**The honesty is in saying which ran.** A panel that displayed six alert
headings and evaluated none of them would be worse than a panel with no alerts
at all: it would look like a safety net. What the screen shows is what actually
ran, and — to somebody who can act on it — what the rest are waiting for.

**And the waiting was the point that had been missed.** Twenty-two alerts were
declared as *"a threshold the clinic sets"* and there was **nowhere for a
clinic to set one**: the feature was built and no door led to it. Now each
answerable alert says in the catalogue what it *watches* — a lab result by its
code, a vital sign, a reading the panel itself takes, the child's age, or an
order that never came back — and a clinic writes the figure on a screen of
their own. Until they do, nothing fires, which is exactly where this started.

Nothing here invents a number. The catalogue says *what* to look at and the
clinic says *when to worry*, and neither half is any use without the other.
"""
from app.extensions import db
from app.utils import panels


def declared(key):
    """Every alert this specialty asked for, live or not."""
    return list((panels.panel(key) or {}).get("alerts") or [])


def _overdue_followup(patient_id):
    """A follow-up that was booked and did not happen.

    The one alert in the whole survey that needs no number and no new data: an
    appointment exists, its date has passed, and its status never became
    something that means the child arrived. Read against the clinic's own
    today, not the server's — the mistake that put three hours of every night's
    shifts on the wrong day was exactly this comparison done carelessly.
    """
    from app.models import Appointment
    from app.utils.clock import local_today

    # `no_show` and `scheduled` both mean the child did not come: one was
    # marked, the other was left as it was booked and the day went past. Read
    # from the status list rather than typed here, so a new status has to be
    # placed deliberately on one side or the other instead of quietly counting
    # as "attended".
    from app.models.appointment import APPOINTMENT_STATUSES

    CAME = {"in_progress", "completed"}
    CALLED_OFF = {"cancelled"}
    missed = [s for s in APPOINTMENT_STATUSES
              if s not in CAME and s not in CALLED_OFF]

    row = (Appointment.query
           .filter(Appointment.patient_id == patient_id,
                   Appointment.appt_date < local_today(),
                   Appointment.status.in_(missed))
           .order_by(Appointment.appt_date.desc())
           .first())
    if row is None:
        return None
    return {"date": row.appt_date, "days": (local_today() - row.appt_date).days}


#: The alerts that are actually evaluated, and the function that answers each.
#: Keyed by the code the catalogue uses, so a `live` flag in the data with no
#: entry here would be caught by a test rather than silently doing nothing.
def _transfusion_late(patient_id):
    from app.utils import blood_care

    return blood_care.transfusion_due(patient_id)


def _g6pd_prescribed(patient_id):
    from app.utils import blood_care

    return blood_care.g6pd_lines(patient_id)


def _excipient_prescribed(patient_id):
    from app.utils import excipients

    return excipients.lines(patient_id)


def _dev_no_improvement(patient_id):
    # The owner, 10 Dec 2026: kept, but silent until the clinic names the
    # scale, which way is better and the smallest change that means
    # something — per programme (utils/dev_progress).
    from app.utils import dev_progress

    return dev_progress.check(patient_id)


def _live_vaccine_immune(patient_id):
    # The immunology review (9 Dec 2026): a live vaccine the CDC/ACIP table
    # 8-1 row of this child names — given since the row was written, or due
    # now on the schedule (utils/immune_vaccines).
    from app.utils import immune_vaccines

    return immune_vaccines.alert(patient_id)


def _cardio_followup_late(patient_id):
    # The owner, 10 Dec 2026: the clinic sets the intervals for ASD / VSD /
    # PDA / AVSD, the doctor may move the date, the program reminds
    # (utils/cardio_followup). No table and no doctor's date: silent.
    from app.utils import cardio_followup

    return cardio_followup.late(patient_id)


def _own_interval(patient_id, watches, every_days):
    """«كل كام يوم» for this child: the last date plus the doctor's interval,
    gone by. The immunology review (9 Dec 2026) — the child's number wins over
    the clinic's months, and it is in days because that is how a dose is
    ordered."""
    from datetime import timedelta

    from app.utils.clock import local_today

    last = _panel_date(patient_id, watches.get("of") or "")
    if last is None or not every_days or every_days <= 0:
        return None
    due = last + timedelta(days=int(every_days))
    today = local_today()
    if due >= today:
        return None
    return {"date": due, "days": (today - due).days, "last": last,
            "every_days": int(every_days)}


LIVE = {
    "no_improvement": _dev_no_improvement,
    "late": _overdue_followup,
    "lost_followup": _overdue_followup,
    # The blood review (1 Dec 2026): the transfusion's day gone by, from the
    # last transfusion on file and the interval the doctor wrote; and a
    # medicine on the clinic's own G6PD list (utils/blood_care).
    "tx_late": _transfusion_late,
    "g6pd_rx": _g6pd_prescribed,
    # The digestive review (2 Dec 2026): a product the drug guide marks as
    # containing gluten or lactose, for a child with that on file.
    "gluten_rx": _excipient_prescribed,
    "live_vaccine_risk": _live_vaccine_immune,
    "cardio_fu_late": _cardio_followup_late,
}


def _metabolic_live():
    # The genetics and metabolic review (10 Dec 2026): the newborn screen's
    # state, each with its own alert, and a metabolic child with no
    # emergency plan (utils/metabolic).
    from app.utils import metabolic

    return metabolic.LIVE


LIVE.update(_metabolic_live())


# --------------------------------------------------- the clinic's numbers ---
def rules():
    """``{(panel, code): rule}`` — every threshold this clinic has written.

    One query for the whole screen. The visit screen asks about several panels
    at once and there are never many rows: a clinic that has set thirty is a
    clinic that has thought hard about thirty alerts.
    """
    from app.models import PanelAlertRule

    return {(row.panel_key, row.alert_code): row
            for row in PanelAlertRule.query.all()}


def _with_line(alert, key, known):
    """The alert, with the line of a test the clinic chose for it — «liver
    enzymes rising» watching ALT, say. Unchanged when none was chosen."""
    rule = (known or {}).get((key, alert.get("code")))
    line = getattr(rule, "analyte_id", None)
    if not line:
        return alert
    return {**alert, "watches": {**(alert.get("watches") or {}),
                                 "analyte": line}}


def lines_to_choose(alert):
    """The lines a clinic may point a lab alert at: the watched test's own
    analytes, when it is answered line by line. ``[]`` otherwise — a test of
    one number has nothing to choose."""
    from app.models import Investigation

    watches = alert.get("watches") or {}
    if watches.get("source") != "lab":
        return []
    test = Investigation.query.filter_by(code=watches.get("of")).first()
    if test is None or len(test.analyte_links or []) < 2:
        return []
    return [link.analyte for link in test.analyte_links]


def armed(key, code, known=None):
    """The clinic's number for this alert, or ``None`` when it has none.

    ``None`` is the common answer and the safe one — an alert with no number
    behind it does not fire, and never did.
    """
    rule = (known or rules()).get((key, code))
    return rule.threshold if rule is not None and rule.is_armed else None


def window_for(key, code, known=None):
    """How long the move may have taken, for the shapes that ask.

    Its own reader rather than a second return value from :func:`armed`,
    because every caller of that one wants the number and only one wants
    this — and a tuple would have made the common call read worse to serve
    the rare one.
    """
    rule = (known or rules()).get((key, code))
    return rule.within_days if rule is not None and rule.is_armed else None


#: The comparisons that answer without anybody writing a number. Only one so
#: far, and it is the shape the catalogue calls `overdue` in its own words.
NEEDS_NO_NUMBER = ("past", "answer", "stage")

#: The comparisons that read the **value** of a date field rather than when
#: somebody typed it. Named once and used by the reader, so a new date shape
#: cannot be added to `_fires` and quietly left reading the wrong column —
#: which is exactly what happened to `within` the first time it was written.
DATE_SHAPES = ("past", "within", "since_date")

#: The comparisons that need **two** readings rather than the latest one.
TREND_SHAPES = ("rise", "drop", "rise_within", "not_drop")

#: The shapes that take a **second** number: how long the move may have taken,
#: or — for ``count_over`` — over how many months to count.
WINDOWED_SHAPES = ("rise_within", "count_over", "fever_low")

#: What the second box is called on the settings screen, by shape. The column
#: is ``within_days`` for both; for a count it holds months, because «في
#: السنة» is how the chest specialty asked for it (30 Nov 2026).
WINDOW_WORD = {"rise_within": "within_days", "count_over": "within_months",
               "fever_low": "both_within_days"}

#: The sources counted from the record rather than read off one reading, and
#: the function in ``utils/record_counts`` that counts each.
COUNTED = {"oral_steroid_courses": "oral_steroid_courses",
           "er_respiratory": "chest_emergencies"}

#: The shapes that take a band — a low and a high, both the clinic's: «INR
#: خارج المدى» (the cardiology review, 28 Nov 2026).
RANGE_SHAPES = ("outside", "fever_low")

#: The ranged shapes whose two numbers are not a low and a high of one band
#: but two different readings — «حمى مع نقص العدلات» (the oncology review,
#: 9 Dec 2026): a temperature from and a neutrophil count below.
PAIRED_SHAPES = ("fever_low",)


def high_for(key, code, known=None):
    """The top of the band, for the range shapes."""
    rule = (known or rules()).get((key, code))
    return rule.threshold_high if rule is not None and rule.is_armed else None


def _child_target(patient_id, watches):
    """The doctor's own figure for this child, where the alert names one
    (``target``): the saturation a cyanotic child is aimed at is not the
    clinic's single number. The newest one written, from any visit."""
    field = (watches or {}).get("target")
    if not field:
        return None
    return _latest_panel(patient_id, field)[0]


def needs_a_number(alert):
    """Whether this alert waits on a figure the clinic has to write.

    **A box for an alert that needs no number is the old bug wearing the other
    face.** The screen exists because twenty-two alerts waited on a figure
    with nowhere to write it; offering a figure to an alert that ignores it
    would collect a number that changes nothing, which is the same broken
    promise from the opposite side.
    """
    watches = (alert or {}).get("watches") or {}
    return bool(watches) and watches.get("when") not in NEEDS_NO_NUMBER


def watchable(key):
    """This specialty's alerts the program could answer if a number existed.

    What the settings screen offers a box for. An alert with no ``watches`` in
    the catalogue is one the program cannot answer from what it holds, and
    offering a box for it would collect a number that changes nothing.
    """
    return [a for a in declared(key) if needs_a_number(a)]


# ------------------------------------------------------- reading a value ----
def _lab_readings(patient_id, code, analyte_id=None, limit=1):
    """``[(value, when)]``, newest first, for what a lab alert watches.

    Three places a number can be, tried in order:

    1. **the line the clinic chose** (``analyte_id``) — for a test answered
       line by line, «liver enzymes rising» names a panel, not a number, and
       which enzyme is a clinical choice the program does not make;
    2. **the test's own number**, by its code — a test of one value, or a
       test of one analyte whose number is mirrored onto the order;
    3. **a line of a bigger test that *is* the watched reading** — ANC is a
       line of the CBC. Matched by name only where a name, alias or the code
       itself is exactly the analyte's name or alias; nothing is guessed.
    """
    from app.models import (Investigation, LabAnalyte, LabResultValue,
                            VisitInvestigation)

    def lines(ids):
        rows = (LabResultValue.query
                .join(VisitInvestigation,
                      LabResultValue.order_id == VisitInvestigation.id)
                .filter(VisitInvestigation.patient_id == patient_id,
                        LabResultValue.analyte_id.in_(ids),
                        LabResultValue.value.isnot(None))
                .order_by(VisitInvestigation.resulted_at.desc(),
                          LabResultValue.id.desc())
                .limit(limit).all())
        return [(v.value, v.order.resulted_at or v.order.created_at)
                for v in rows]

    if analyte_id:
        return lines([analyte_id])
    rows = (VisitInvestigation.query
            .join(Investigation,
                  VisitInvestigation.investigation_id == Investigation.id)
            .filter(VisitInvestigation.patient_id == patient_id,
                    Investigation.code == code,
                    VisitInvestigation.result_value.isnot(None))
            .order_by(VisitInvestigation.resulted_at.desc(),
                      VisitInvestigation.id.desc())
            .limit(limit).all())
    if rows:
        return [(r.result_value, r.resulted_at or r.created_at) for r in rows]
    names = {(code or "").strip().casefold()}
    test = Investigation.query.filter_by(code=code).first() if code else None
    if test is not None:
        names |= {(n or "").strip().casefold() for n in
                  [test.name_ar, test.name_en] + (test.aliases or "").split(";")}
    names.discard("")
    ids = [a.id for a in LabAnalyte.query.all()
           if names & {n.strip().casefold() for n in a.names() if n}]
    return lines(ids) if ids else []


def _latest_lab(patient_id, code, analyte_id=None):
    """``(value, when)`` of the newest numeric result for a test code."""
    found = _lab_readings(patient_id, code, analyte_id)
    return found[0] if found else (None, None)


def _latest_vital(patient_id, field):
    """``(value, when)`` of the newest recorded vital sign.

    Joined through the visit: a set of vitals belongs to a visit and carries
    neither the child nor a clock of its own, so the visit's date is the
    moment — which is the right one anyway, being the day it was measured.
    """
    from app.models import Visit, VitalSigns

    column = getattr(VitalSigns, field, None)
    if column is None:
        return None, None
    row = (db.session.query(VitalSigns, Visit.visit_date)
           .join(Visit, VitalSigns.visit_id == Visit.id)
           .filter(Visit.patient_id == patient_id, column.isnot(None))
           .order_by(Visit.visit_date.desc(), VitalSigns.id.desc())
           .first())
    if row is None:
        return None, None
    vitals, on_date = row
    from datetime import datetime

    from app.utils.clock import to_utc

    # ``visit_date`` is the clinic's own date; ``_months_since`` compares
    # against ``utcnow()``. Combining the two without converting is how a
    # visit recorded in the small hours lands a day out.
    return getattr(vitals, field), to_utc(datetime.combine(on_date, datetime.min.time()))


def _latest_panel(patient_id, code):
    """``(value, when)`` of the newest **numeric** reading the panel took.

    Numbers only, because this feeds ``above`` and ``below`` and comparing a
    threshold with the word «طبيعي» is not a comparison. The other question —
    *was this done at all* — is answered by :func:`_latest_panel_reading`.
    """
    from app.models import Measurement

    row = (Measurement.query
           .filter(Measurement.patient_id == patient_id,
                   Measurement.code == code,
                   Measurement.value_num.isnot(None))
           .order_by(Measurement.recorded_at.desc(), Measurement.id.desc())
           .first())
    if row is None:
        return None, None
    return row.value_num, row.recorded_at


def _latest_panel_reading(patient_id, code):
    """``(value, when)`` of the newest reading of **any** kind.

    **The panels answer "was it done?" with a word, never a number.** Every
    screening question in the catalogue — `rop_screen`, `hearing_screen`,
    `hip_exam`, `uveitis_screen` — is a choice whose options start with «لم
    يُعمل», so its answer lands in ``value_text`` and the numeric reader above
    cannot see it at all. An alert that asked "has this been done" through
    that reader got ``None`` for a child screened this morning, which reads as
    *never*.
    """
    from app.models import Measurement

    row = (Measurement.query
           .filter(Measurement.patient_id == patient_id,
                   Measurement.code == code)
           .order_by(Measurement.recorded_at.desc(), Measurement.id.desc())
           .first())
    if row is None:
        return None, None
    value = row.value_num if row.value_num is not None else row.value_text
    return value, row.recorded_at


def _already_on_record(patient_id, unless, detail=None):
    """Whether the thing this alert is about has already happened.

    **An age is not an event.** ``age_months`` can say the child is older than
    the figure a clinic wrote; it cannot say the screening never happened, and
    three alerts whose own label says «لم يُفحص» were wired to it alone — so
    they fired for a child examined that same morning, and went on firing for
    every child in the clinic over that age. An alert that cries wolf on
    everybody is worse than no alert: the one that matters arrives in the same
    grey row as the ninety that did not.

    So an alert may name what would clear it. ``means_no`` lists the recorded
    answers that mean *still not done* — every one of these fields offers «لم
    يُعمل» as an option, and a record saying so is not the screening.
    """
    source = (unless or {}).get("source")
    if source == "order":
        # A test of these codes asked for — «مخالطة درن ومفيش فحص» (the
        # infection review, 9 Dec 2026): the alert is about no request at
        # all, so any request counts, answered or not. ``after``: one asked
        # for on or after the day the contact was written down.
        from app.models import Investigation, VisitInvestigation
        from app.utils.clock import local_date

        codes = [c.strip() for c in ((unless or {}).get("of") or "").split(",") if c.strip()]
        rows = (VisitInvestigation.query
                .join(Investigation, VisitInvestigation.investigation_id == Investigation.id)
                .filter(VisitInvestigation.patient_id == patient_id, Investigation.code.in_(codes))
                .all())
        if not rows:
            return False
        if (unless or {}).get("after") and detail and detail.get("at") is not None:
            since = _when_date(detail["at"])
            return any(local_date(r.created_at) >= since for r in rows if r.created_at)
        return True
    if source == "rx":
        # A prescription of this family on record — «الوزن هبط بعد بدء
        # المنشّط» only for a child actually given a stimulant (ATC N06BA;
        # the development review of 30 Nov 2026).
        # ``after``: and the change the alert saw came after the first one —
        # a weight that fell before the stimulant was started is not its doing.
        first = _first_prescribed(patient_id, (unless or {}).get("of") or "")
        if first is None:
            return False
        if (unless or {}).get("after") and detail and detail.get("at") is not None:
            return _when_date(detail["at"]) >= first
        return True
    means_no = {str(v).strip() for v in (unless or {}).get("means_no") or ()}
    codes = [c.strip() for c in ((unless or {}).get("of") or "").split(",")
             if c.strip()]
    for code in codes:
        if source == "panel":
            value, _when = _latest_panel_reading(patient_id, code)
        elif source == "lab":
            value, _when = _latest_lab(patient_id, code)
        else:
            continue
        if value is None:
            continue
        if str(value).strip() in means_no:
            continue        # written down, and what it says is "not yet"
        return True
    return False


def _first_prescribed(patient_id, prefix):
    """The day this child was first prescribed a drug of this ATC family,
    or ``None``."""
    from app.models import Visit, VisitMedication
    from app.utils.dose_per_kg import _family

    if not prefix:
        return None
    rows = (VisitMedication.query.join(Visit, VisitMedication.visit_id == Visit.id)
            .filter(VisitMedication.patient_id == patient_id)
            .order_by(Visit.visit_date).all())
    return next((med.visit.visit_date for med in rows if _family(med, prefix)), None)


def _date_in(value):
    """The date a panel field holds, or ``None`` when it holds no date.

    A ``date`` field is drawn as ``<input type="date">`` and saved as the raw
    form value, so it reaches the table as ISO text. Anything else — a browser
    without a date picker, an old row, a typo — is not a date, and a reader
    that guessed at it would put a clinic's alerts on a made-up day.
    """
    from datetime import date

    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):
        return None


def _panel_date(patient_id, code):
    """The date this panel field records — the **value**, not when it was
    typed.

    The distinction is the whole point. ``since`` measures from
    ``recorded_at``, which answers *"how long since somebody wrote something
    here"*; a field called «تاريخ آخر حقنة بنسلين» answers *"when was the
    injection"*, and a nurse entering last month's date today would look, to
    the first reader, like an injection given this morning.
    """
    value, _when = _latest_panel_reading(patient_id, code)
    return _date_in(value)


def _growth_z(patient_id, indicator, limit=2):
    """The newest ``limit`` growth Z-scores for one indicator, newest first.

    **A weight is not a growth curve.** «عبر منحنى النمو لأسفل» is not the
    kilogram going down — a child can gain a kilo and still cross a line, and
    hold a steady weight while tracking perfectly. The thing that moved is the
    **Z-score**, which is the whole reason the LMS engine exists, and until
    now nothing outside the chart screen and the printed prescription ever
    read it.

    Nothing new is computed here: `growth.summarise` already turns one record
    into a percentile per indicator, and this asks it for the last few
    records instead of the newest one.
    """
    from app.models import GrowthRecord, Patient
    from app.utils import growth

    child = db.session.get(Patient, patient_id)
    if child is None:
        return []
    records = (GrowthRecord.query
               .filter(GrowthRecord.patient_id == patient_id)
               .order_by(GrowthRecord.record_date.desc(),
                         GrowthRecord.id.desc())
               .limit(limit + 3).all())
    out = []
    for record in records:
        for row in growth.summarise(child, record):
            if row["indicator"] == indicator and row["z"] is not None:
                out.append((row["z"], record.record_date))
                break
        if len(out) >= limit:
            # Stops reading, nothing more. Removing it is an **equivalent
            # mutation** and is meant to be: the rows come back newest-first
            # and the comparison takes the first two by index, so a longer
            # list gives the same answer for more work. That was not true an
            # hour ago — the comparison unpacked the list and a third reading
            # raised — and the fix is what made this line merely a saving.
            break
    return out


def _last_two(patient_id, source, code, analyte_id=None):
    """The two newest readings of one thing, newest first.

    **A trend is the one question that needs more than the latest value**, and
    the whole `trend` class — twenty-nine alerts, the biggest block in the
    survey — was dormant for want of a reader that looks back one step. There
    is no new data here: every reading it compares was already in the table.
    """
    from app.models import Measurement, Visit, VitalSigns

    if source == "panel":
        rows = (Measurement.query
                .filter(Measurement.patient_id == patient_id,
                        Measurement.code == code,
                        Measurement.value_num.isnot(None))
                .order_by(Measurement.recorded_at.desc(),
                          Measurement.id.desc())
                .limit(2).all())
        return [(r.value_num, r.recorded_at) for r in rows]
    if source == "lab":
        return _lab_readings(patient_id, code, analyte_id, limit=2)
    if source == "growth":
        return _growth_z(patient_id, code)
    if source == "vital":
        # **Kilograms, not centiles.** A sudden gain over days is fluid, and
        # fluid is measured on the scale — the Z-score barely moves in three
        # days and would say nothing at all about the thing this watches.
        column = getattr(VitalSigns, code, None)
        if column is None:
            return []
        rows = (db.session.query(column, Visit.visit_date)
                .join(Visit, VitalSigns.visit_id == Visit.id)
                .filter(Visit.patient_id == patient_id, column.isnot(None))
                .order_by(Visit.visit_date.desc(), VitalSigns.id.desc())
                .limit(2).all())
        return [(value, on_date) for value, on_date in rows]
    return []


def _moved(patient_id, watches, threshold, within_days=None):
    """How far the newest reading moved from the one before it, if far enough.

    **One reading is not a trend, and neither is a reading and a silence.** A
    child seen once has no direction, and reporting one would invent the
    comparison the alert is named after — so this answers nothing until there
    are two.

    The number is an **absolute difference in the reading's own unit** — five
    degrees of Cobb angle, ten points of EF. Not a percentage: a percentage of
    a small reading is a different alert from a percentage of a large one, and
    the clinic writing «٥» beside «زاوية الجنف» means five degrees.
    """
    rule = (watches or {}).get("when")
    for code in [c.strip() for c in ((watches or {}).get("of") or "").split(",")
                 if c.strip()]:
        pair = _last_two(patient_id, (watches or {}).get("source"), code,
                         (watches or {}).get("analyte"))
        if len(pair) < 2:
            continue
        # Sliced, not unpacked. A reader that returned three readings — a
        # child with three measurements is the ordinary case, not the odd
        # one — turned "compare the last two" into a ValueError on the
        # patient's own file. A mutation found it; nothing else could,
        # because no test had a third reading.
        (new, when), (old, _before) = pair[0], pair[1]
        if new is None or old is None:
            continue
        moved = (old - new) if rule in ("drop", "not_drop") else (new - old)
        if rule == "not_drop":
            # «ما نزلش رغم الحمية» (1 Dec 2026): it fell by no more than the
            # clinic's number — or rose, or stayed.
            if moved > threshold:
                continue
        elif moved <= threshold:
            continue
        days = None
        if rule in WINDOWED_SHAPES:
            # **Half a kilo is nothing over a year and is fluid over three
            # days.** The gap is not a detail of this alert, it is half of
            # what the alert means, so a reading pair that moved far enough
            # over too long a stretch is a child growing, not a child
            # retaining — and saying "sudden" about it would send somebody
            # looking for heart failure in a healthy toddler.
            if when is None or _before is None or within_days is None:
                continue
            days = abs((_when_date(when) - _when_date(_before)).days)
            if days > within_days:
                continue
        found = {"from": old, "to": new, "moved": round(moved, 2),
                 "limit": threshold, "at": when, "of": code}
        if days is not None:
            found["days"] = days
            found["window"] = within_days
        return found
    return None


def _persists(patient_id, watches, months):
    """«الرسم الطبلي B مستمر عبر الزيارات» (8 Dec 2026): for each box named,
    the newest readings whose answer is one of ``is``, unbroken — a different
    answer ends the run, one in ``skip`` («لم يُعمل») is not a reading — and
    the time from the first of them to the newest at least the clinic's
    months. One reading is not «persisting». The box is named in the detail."""
    from app.models import Measurement

    if months is None:
        return None
    want, skip = set(watches.get("is") or []), set(watches.get("skip") or [])
    for code in [c.strip() for c in (watches.get("of") or "").split(",") if c.strip()]:
        rows = (Measurement.query
                .filter(Measurement.patient_id == patient_id, Measurement.code == code,
                        Measurement.value_text.isnot(None))
                .order_by(Measurement.recorded_at.desc(), Measurement.id.desc()).all())
        run = []
        for row in rows:
            if row.value_text in skip:
                continue
            if row.value_text not in want:
                break
            run.append(row)
        if len(run) < 2:
            continue
        newest, first = _when_date(run[0].recorded_at), _when_date(run[-1].recorded_at)
        span = (newest - first).days / 30.4375
        if span >= months:
            return {"of": code, "count": len(run), "since": first, "on": newest,
                    "months": round(span, 1), "limit": months}
    return None


def _when_date(moment):
    """A date out of whatever the reader handed back — a date or a datetime."""
    return getattr(moment, "date", lambda: moment)()


def _months_since(when, now=None):
    """Whole-ish months since a moment, or ``None`` when it never happened."""
    from datetime import datetime

    if when is None:
        return None
    return ((now or datetime.utcnow()) - when).days / 30.44


def _pending_order(patient_id, codes):
    """An investigation asked for and still unanswered — ``(days, name)``."""
    from datetime import datetime

    from app.models import Investigation, VisitInvestigation
    from app.models.visit import INVESTIGATION_OPEN

    row = (VisitInvestigation.query
           .join(Investigation,
                 VisitInvestigation.investigation_id == Investigation.id)
           .filter(VisitInvestigation.patient_id == patient_id,
                   Investigation.code.in_(codes),
                   VisitInvestigation.status.in_(INVESTIGATION_OPEN))
           .order_by(VisitInvestigation.created_at)
           .first())
    if row is None:
        return None
    return {"days": (datetime.utcnow() - row.created_at).days,
            "name": row.name}


def measure(patient_id, watches):
    """``(value, when)`` for whatever this alert watches, or ``(None, None)``.

    One place that knows how to read each source, so an alert added to the
    catalogue tomorrow needs no code at all — which is the promise the whole
    panel file is built on.
    """
    source = (watches or {}).get("source")
    of = (watches or {}).get("of") or ""
    if source == "lab":
        return _latest_lab(patient_id, of, (watches or {}).get("analyte"))
    if source == "vital":
        return _latest_vital(patient_id, of)
    if source == "panel":
        # ``since`` asks *when was this last done*, and the answer to that is
        # a choice, so it reads every kind of reading. ``above``/``below``
        # stay numeric — see the two readers' docstrings.
        when = (watches or {}).get("when")
        if when in DATE_SHAPES:
            return _panel_date(patient_id, of), None
        if when in ("since", "answer"):
            return _latest_panel_reading(patient_id, of)
        return _latest_panel(patient_id, of)
    if source == "age_months":
        from app.utils.dosing import age_months_of
        from app.models import Patient

        child = Patient.query.get(patient_id)
        return (age_months_of(child) if child is not None else None), None
    return None, None


def _fires(watches, value, when, threshold):   # noqa: C901
    """Whether this alert's condition is met. Returns the detail, or ``None``.

    Four comparisons and no fifth: above, below, how long since, and an order
    that never came back. A shape the catalogue cannot express is one the
    program refuses to guess at.
    """
    from datetime import timedelta

    rule = (watches or {}).get("when")
    if rule == "answer":
        # A choice the doctor wrote, read as written — «محتاج وقاية من
        # التهاب الشغاف: نعم» on the heart panel tells the dentist before
        # an extraction. No number, and nothing guessed from a diagnosis.
        if value is not None and str(value).strip() in (watches.get("is") or []):
            return {"answer": str(value).strip(), "at": when}
        return None
    if rule == "outside":
        low, high = threshold if isinstance(threshold, tuple) else (threshold, None)
        if value is not None and low is not None and high is not None and not low <= value <= high:
            return {"value": value, "low": low, "high": high, "at": when}
        return None
    if rule == "above":
        if value is not None and value > threshold:
            return {"value": value, "limit": threshold, "at": when}
    elif rule == "below":
        if value is not None and value < threshold:
            return {"value": value, "limit": threshold, "at": when}
    elif rule == "past":
        # **The only shape that needs no number from anybody.** A date was
        # written down, it has gone by, and the thing it was the date of has
        # not been marked done — which is the catalogue's own definition of
        # `overdue`: *"a date the program already holds; nothing has to be
        # invented"*. Read against the clinic's own today, never the server's.
        from app.utils.clock import local_today

        today = local_today()
        if value is not None and value < today:
            return {"date": value, "days": (today - value).days}
    elif rule == "within":
        # A date coming up, and close enough to act on. The mirror of `past`,
        # and unlike it this one **does** need a number: «قربت» is a window,
        # and how many days count as near is a clinic's own answer.
        from app.utils.clock import local_today

        today = local_today()
        if value is not None and today <= value <= today + timedelta(
                days=threshold):
            return {"date": value, "days": (value - today).days,
                    "limit": threshold}
    elif rule == "since_date":
        from app.utils.clock import local_today

        if value is None:
            # Never recorded. Unlike `since`, this is **not** reported as the
            # strongest case: «تاريخ آخر جرعة» empty means nobody has written
            # one down, and a child who has never had the drug at all is not
            # late for their next dose. The gap is a records gap, and saying
            # "overdue" about it would send somebody to give a dose.
            return None
        months = (local_today() - value).days / 30.44
        if months > threshold:
            return {"months": round(months, 1), "limit": threshold,
                    "since": value}
    elif rule == "since":
        # Never done at all is not "overdue by nothing" — it is the strongest
        # case of the same thing, and reporting silence would hide the child
        # who has never had the test the specialty follows them by.
        months = _months_since(when)
        if months is None or months > threshold:
            return {"months": None if months is None else round(months, 1),
                    "limit": threshold, "at": when}
    return None


def _schedule_for(alert, patient_id):
    """``{"months", "row"}`` from the clinic's table this alert names, or
    ``None`` (no table, no row for this child)."""
    if alert.get("schedule") == "rheum_eye":
        from app.utils import eye_schedule

        return eye_schedule.months_for(patient_id)
    return None


def has_schedule(alert):
    """Whether the clinic has written the table this alert reads."""
    if alert.get("schedule") == "rheum_eye":
        from app.utils import eye_schedule

        return bool(eye_schedule.rows())
    if alert.get("schedule") == "dev_progress":
        # A live alert that reads the clinic's table (10 Dec 2026): until a
        # row is written it can never fire, so it stays in the waiting count.
        from app.utils import dev_progress

        return bool(dev_progress.rows())
    return False


def evaluate(patient_id, keys):
    """``[{key, code, label, detail}]`` — the alerts that actually fired.

    Only the live ones are evaluated. An alert declared and not implemented
    returns nothing at all rather than a cheerful "no problem found", because
    "we did not look" and "we looked and it is fine" are different answers and
    a screen that merged them would be the more dangerous of the two.
    """
    fired, seen, known = [], set(), rules()
    for key in keys:
        for alert in declared(key):
            code = alert.get("code")
            if code in seen:
                continue
            detail = None

            if alert.get("live"):
                check = LIVE.get(code)
                detail = check(patient_id) if check is not None else None
            elif alert.get("watches") and not needs_a_number(alert):
                # A date that has gone by. Nothing to set, so it works on the
                # day the clinic installs this.
                detail = _answer(patient_id, alert, None)
            elif alert.get("watches"):
                # **The clinic's own number, and nothing fires without one.**
                # A threshold alert with no row behind it is exactly as
                # dormant as it was before this existed, which is the state a
                # fresh install is in and stays in until somebody decides.
                limit = armed(key, code, known)
                window = window_for(key, code, known)
                # The clinic's own table for this child, where the alert
                # names one (``schedule`` — the JIA eye checks, 9 Dec): the
                # first matching row's months win over the one number.
                sched = _schedule_for(alert, patient_id)
                if sched is not None:
                    limit = sched["months"]
                # The doctor's figure for this child wins over the clinic's
                # one number where the alert reads one (``target``).
                own = _child_target(patient_id, alert["watches"])
                if own is not None and alert["watches"].get("when") == "since_date":
                    # «كل كام يوم» (the immunology review, 9 Dec 2026): a
                    # child's interval is days from the last dose, not the
                    # clinic's months — its own reader, and the clinic's
                    # number stays for the child who has none.
                    limit = None
                    detail = _own_interval(patient_id, alert["watches"], own)
                elif own is not None:
                    limit = own
                if alert["watches"].get("when") in RANGE_SHAPES:
                    high = high_for(key, code, known)
                    limit = (limit, high) if limit is not None and high is not None else None
                # **Both numbers or neither.** A windowed alert with a
                # kilogram and no window would compare against nothing and
                # quietly never fire, which is the dormant-box failure this
                # whole screen exists to end.
                needs_window = (alert["watches"].get("when")
                                in WINDOWED_SHAPES)
                if limit is not None and not (needs_window
                                              and window is None):
                    detail = _answer(patient_id, _with_line(alert, key, known),
                                     limit, window)
                    if detail and sched is not None:
                        detail = dict(detail, schedule_row=sched["row"])

            # **One gate for both kinds, and both polarities.** A live alert
            # and an armed one can each be about something the record already
            # holds, and putting the check here rather than in `_answer` means
            # a `live` alert gaining one of these tomorrow needs no second
            # implementation.
            #
            # `unless` and `given` ask the same question — *does the record
            # hold this?* — and differ only in which answer stops the alert.
            # Two names for one reader, because an alert that fires **only
            # when** something happened and an alert that stops **once**
            # something happened are the two halves of every "and then what"
            # in this catalogue.
            if detail and alert.get("unless") and _already_on_record(
                    patient_id, alert["unless"], detail):
                detail = None
            if detail and alert.get("given") and not _already_on_record(
                    patient_id, alert["given"], detail):
                detail = None

            if detail:
                seen.add(code)
                fired.append({"key": key, "code": code,
                              "label": alert.get("label_ar"),
                              "needs": alert.get("needs"), "detail": detail})
    return fired


def _fever_low(patient_id, watches, limit, within_days):
    """«حمى مع نقص العدلات» (the oncology review, 9 Dec 2026): the newest
    temperature at or above the clinic's first number **and** the newest
    neutrophil count below its second, both taken within the clinic's days
    of today. Every number is the clinic's; an old count with a new fever is
    not this alert."""
    from datetime import timedelta

    from app.utils.clock import local_date, local_today

    if not isinstance(limit, tuple) or within_days is None:
        return None
    fever_at, anc_below = limit
    if fever_at is None or anc_below is None:
        return None
    temp, t_when = _latest_vital(patient_id, watches.get("of") or "temperature_c")
    anc, a_when = _latest_lab(patient_id, watches.get("lab") or "anc", watches.get("analyte"))
    if temp is None or anc is None or t_when is None or a_when is None:
        return None
    # Both moments are UTC; the day they fell on is the clinic's own — a
    # visit's vitals are stored at the clinic's midnight, which in UTC is the
    # evening before.
    t_on, a_on = local_date(t_when), local_date(a_when)
    since = local_today() - timedelta(days=within_days)
    if t_on < since or a_on < since:
        return None
    if temp >= fever_at and anc < anc_below:
        return {"temp": temp, "anc": anc, "fever_at": fever_at, "anc_below": anc_below,
                "temp_on": t_on, "anc_on": a_on, "window": within_days}
    return None


def _answer(patient_id, alert, limit, within_days=None):
    """Whether this armed alert is firing for this child right now."""
    watches = alert.get("watches") or {}
    if watches.get("when") == "fever_low":
        return _fever_low(patient_id, watches, limit, within_days)
    if watches.get("source") == "bp_aap2017":
        # The guideline's own tables decide, not a number of ours or the
        # clinic's: stage 1 or 2 by AAP 2017 for this child's age, sex and
        # height (utils/bp_aap). One reading is not a diagnosis, and the
        # screen says so beside it.
        from app.utils import bp_aap

        got = bp_aap.latest_for(patient_id)
        if got and got.get("stage") in ("stage1", "stage2"):
            return {"stage": got["stage"], "sbp": got["sbp"], "dbp": got["dbp"],
                    "on": got["on"], "rule": got["rule"]}
        return None
    if watches.get("source") == "amblyopia":
        # «كسل العين ما اتحسنش بعد فترة الرقعة» (8 Dec 2026): the clinic's
        # number is the period in weeks from the patch start date the doctor
        # wrote; the amblyopic eye's acuity then and now (utils/eyes).
        from app.utils import eyes

        return eyes.not_better(patient_id, limit)
    if watches.get("source") == "marked_rx":
        # A product the clinic marked in the drug guide, written visit after
        # visit (utils/marked_rx; the dermatology review, 9 Dec 2026). The
        # number is the period in weeks; the run is read from the
        # prescriptions, not the free «duration» text.
        from app.utils import marked_rx

        if limit is None:
            return None
        got = marked_rx.run(patient_id, watches.get("of") or marked_rx.MARK)
        if got and got["visits"] > 1 and got["span_days"] >= limit * 7:
            return dict(got, weeks=round(got["span_days"] / 7, 1), limit=limit)
        return None
    if watches.get("source") == "dose_per_kg_fall":
        # The same milligrams over more kilograms (utils/dose_per_kg): the
        # fall in mg/kg since the regimen was written, against the clinic's
        # percentage. The number is said; no dose is suggested.
        from app.utils import dose_per_kg

        if limit is None:
            return None
        got = dose_per_kg.fall(patient_id, watches.get("of") or "")
        if got and got["pct"] > limit:
            return dict(got, limit=limit)
        return None
    if watches.get("source") in COUNTED:
        # Counted from what the record already holds — prescriptions and
        # emergency visits (utils/record_counts). The clinic's two numbers
        # say how many is too many and over how many months; with either
        # missing nothing fires (``evaluate`` already refuses half a rule).
        from app.utils import record_counts

        if limit is None or within_days is None:
            return None
        found = getattr(record_counts, COUNTED[watches["source"]])(patient_id, within_days)
        if len(found) > limit:
            return {"count": len(found), "limit": limit, "months": within_days,
                    "seen": [{"on": on, "what": what} for on, what in found]}
        return None
    if watches.get("when") in TREND_SHAPES:
        return _moved(patient_id, watches, limit, within_days)
    if watches.get("when") == "pending":
        # An order that never came back. The threshold is a number of days,
        # and the reading is the wait itself rather than any measurement.
        codes = [c.strip() for c in (watches.get("of") or "").split(",")
                 if c.strip()]
        found = _pending_order(patient_id, codes)
        if found and found["days"] > limit:
            return {"days": found["days"], "limit": limit,
                    "name": found["name"]}
        return None
    if watches.get("when") == "persists":
        return _persists(patient_id, watches, limit)
    if watches.get("when") == "answer" and "," in (watches.get("of") or ""):
        # One answer looked for in several boxes — «تراجع» in any of the four
        # milestones is a lost skill (30 Nov 2026). The box that said it is
        # named in the detail.
        for code in [c.strip() for c in watches["of"].split(",") if c.strip()]:
            detail = _fires(watches, *_latest_panel_reading(patient_id, code), limit)
            if detail:
                return dict(detail, of=code)
        return None
    if (watches.get("when") in ("above", "below") and watches.get("source") == "panel"
            and "," in (watches.get("of") or "")):
        # One limit over several boxes — the right eye's pressure and the
        # left's (8 Dec 2026). The box that crossed it is named.
        for code in [c.strip() for c in watches["of"].split(",") if c.strip()]:
            detail = _fires(watches, *_latest_panel(patient_id, code), limit)
            if detail:
                return dict(detail, of=code)
        return None
    value, when = measure(patient_id, watches)
    return _fires(watches, value, when, limit)


def waiting(keys):
    """``{need: count}`` — what the rest are waiting on, for a person who can
    act on it. A clinic that has never set its numbers is one settings screen
    away from more alerts, and nothing anywhere said so.

    An alert the clinic **has** armed is not waiting for anything and is not
    counted: the whole point of the screen is that this number goes down as
    somebody works through it, and a count that never moved would say the
    setting had not worked.
    """
    counts, known = {}, rules()
    for key in keys:
        for alert in declared(key):
            if alert.get("live") and not (alert.get("schedule") and not has_schedule(alert)):
                continue        # live, and any table it reads is written
            if alert.get("watches") and not needs_a_number(alert):
                continue        # answers itself; waiting on nobody
            if has_schedule(alert):
                continue        # the clinic wrote its table
            if alert.get("watches") and armed(key, alert["code"],
                                              known) is not None:
                if (alert["watches"].get("when") in WINDOWED_SHAPES
                        and window_for(key, alert["code"], known) is None):
                    pass        # half set is not set — still waiting
                elif (alert["watches"].get("when") in RANGE_SHAPES
                        and high_for(key, alert["code"], known) is None):
                    pass        # a low without a high is not a band
                else:
                    continue
            counts[alert["needs"]] = counts.get(alert["needs"], 0) + 1
    return counts
