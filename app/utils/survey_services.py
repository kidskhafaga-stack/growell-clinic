"""The survey by service: a question asked only after the kinds of service a
visit had (WEBSITE_PLAN م-٢٢).

Asked as: *«اعمل استبيان حسب الخدمة يعنى لو واخد تطعيم لو كشف المتابعة
سهولة الوصول نظافة العيادة الطبيب … ويسمع فى العيادة فى شاشة تحليل او خدمة
العملاء»* (the clinic's owner, 27 Dec 2026).

**What a visit had** is read from what was billed for it — the lines of its
invoices (by the visit, or by the booking it came from) and the type of each
service on them — and from a dose recorded in the clinic that day. Nothing is
asked of the doctor or the reception: the bill already says it. A visit with
nothing billed yet is a check-up (``consultation``), or a follow-up when it
was booked as one (``based_on``), so a question for check-ups is not lost on
the visit the reception has not billed yet.

**A question with no services is asked after every visit**, exactly as
before; one with services is asked when the visit had at least one of them.
A stay or an emergency attendance has no services in this sense, so a
question tied to services is not asked after one — the unit filter
(``centre_keys``) is the one that speaks for stays.

**Ready-made questions** (:data:`PRESETS`) are a start the clinic adds with
one press and then edits like any of its own — the owner's list: getting
here, cleanliness, the vaccine, the check-up, the follow-up. The doctor
himself is already the first built-in question.
"""
from app.extensions import db

#: The ready-made questions: (id, kind, Arabic, English, service keys).
PRESETS = (
    ("reach", "stars", "الوصول للعيادة والحجز كانوا سهلين؟",
     "How easy was it to reach us and book?", ""),
    ("clean", "stars", "نضافة العيادة وصالة الانتظار؟",
     "How clean were the clinic and the waiting area?", ""),
    ("wait", "yesno", "دخلت في ميعادك من غير انتظار طويل؟",
     "Were you seen on time, without a long wait?", ""),
    ("vax_told", "yesno", "اتشرح لك اللي ممكن يحصل بعد التطعيم وتعمل إيه؟",
     "Were you told what may happen after the vaccine and what to do?",
     "vaccination"),
    ("vax_gentle", "stars", "الممرضة كانت هادية ولطيفة مع الطفل وقت التطعيم؟",
     "How gentle was the nurse with your child during the vaccine?",
     "vaccination"),
    ("visit_clear", "yesno", "الدكتور شرح لك التشخيص والعلاج بوضوح؟",
     "Did the doctor explain the diagnosis and treatment clearly?",
     "consultation,followup"),
    ("followup_book", "yesno", "ميعاد المتابعة اتحدد معاك وعارف هترجع إمتى؟",
     "Was your follow-up set, and do you know when to come back?",
     "followup"),
)
_BY_ID = {p[0]: p for p in PRESETS}


def _invoices_of(visit):
    from app.models import Invoice

    q = Invoice.query.filter(Invoice.status != "refunded")
    if visit.appointment_id:
        q = q.filter(db.or_(Invoice.visit_id == visit.id,
                            Invoice.appointment_id == visit.appointment_id))
    else:
        q = q.filter(Invoice.visit_id == visit.id)
    return q.all()


def of_visit(visit):
    """The service-type keys a visit had, as a set (never empty)."""
    from app.models import PatientVaccine

    had = set()
    for inv in _invoices_of(visit):
        for item in inv.items:
            if item.vaccine_brand_id:
                had.add("vaccination")
            service = getattr(item, "service", None)
            if service is not None and service.service_type:
                had.add(service.service_type)
    given = (PatientVaccine.query
             .filter(PatientVaccine.patient_id == visit.patient_id,
                     PatientVaccine.given_date == visit.visit_date,
                     PatientVaccine.given_outside.is_(False),
                     PatientVaccine.event_type == "given")
             .first())
    if given is not None:
        had.add("vaccination")
    if not had:
        had.add("followup" if getattr(visit, "based_on_id", None) else "consultation")
    return had


def of(fb):
    """What the survey ``fb`` is about, as a set of service-type keys; an
    empty set for a stay; ``None`` when there is no survey yet (the builder's
    preview), which asks every question."""
    if fb is None or getattr(fb, "token", None) == "preview":
        return None
    visit = getattr(fb, "visit", None)
    if visit is None:
        return set()
    return of_visit(visit)


def asked(row, had):
    """Is question ``row`` on a survey whose visit had ``had``?"""
    wanted = row.services() if not row.builtin else []
    if not wanted or had is None:
        return True
    return bool(set(wanted) & had)


def of_many(feedback_ids):
    """``{feedback id: set of service keys}`` for the board, in a few
    queries. A survey after a stay maps to an empty set."""
    from app.models import Feedback, Visit

    ids = list(feedback_ids)
    if not ids:
        return {}
    pairs = (db.session.query(Feedback.id, Feedback.visit_id)
             .filter(Feedback.id.in_(ids)).all())
    visit_ids = {v for _f, v in pairs if v}
    visits = ({v.id: v for v in Visit.query.filter(Visit.id.in_(visit_ids)).all()}
              if visit_ids else {})
    cache = {}
    out = {}
    for fid, vid in pairs:
        if vid is None or vid not in visits:
            out[fid] = set()
            continue
        if vid not in cache:
            cache[vid] = of_visit(visits[vid])
        out[fid] = cache[vid]
    return out


# ---------------------------------------------------------- ready-made ---
def presets_left(lang="ar"):
    """The ready-made questions the clinic has not added yet, for the
    questions screen: dicts with ``id``, ``kind``, ``text`` and
    ``services``."""
    from app.models.survey_question import SurveyQuestion

    taken = {(t or "").strip() for (t,) in
             db.session.query(SurveyQuestion.text_ar)
             .filter(SurveyQuestion.builtin.is_(False)).all()}
    out = []
    for pid, kind, ar, en, services in PRESETS:
        if ar in taken:
            continue
        out.append({"id": pid, "kind": kind, "text": en if lang == "en" else ar,
                    "services": [k for k in services.split(",") if k]})
    return out


def add_preset(pid):
    """Add ready-made question ``pid`` just before the last question (the
    free-text "anything else?" stays last). Returns the new row, or None
    for an unknown id or one already there."""
    from app.models.survey_question import SurveyQuestion
    from app.utils import survey_flow

    preset = _BY_ID.get(pid)
    if preset is None:
        return None
    _pid, kind, ar, en, services = preset
    if SurveyQuestion.query.filter(SurveyQuestion.builtin.is_(False),
                                   SurveyQuestion.text_ar == ar).first():
        return None
    rows = survey_flow.rows(active_only=False)
    row = SurveyQuestion(key=survey_flow.next_key(), builtin=False, kind=kind,
                         text_ar=ar, text_en=en, service_keys=services or None,
                         sort_order=(max((r.sort_order for r in rows), default=0) + 10))
    last = rows[-1] if rows else None
    if last is not None:
        row.sort_order = last.sort_order
        last.sort_order += 10
    db.session.add(row)
    db.session.flush()
    return row
