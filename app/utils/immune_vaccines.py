"""«تطعيم حي مع نقص مناعة» — the immunology review, 9 Dec 2026
(SPECIALTY_REVIEW_PLAN.md, «المناعة ونقص المناعة»).

**Whose table.** The owner chose «جدول CDC المنشور»: ACIP's General Best
Practice Guidelines, Altered Immunocompetence, Table 8-1 — *Vaccination of
persons with primary and secondary immunodeficiencies*. Every row, every cell
and the footnotes the cells point at are in
``app/data/cdc_immunodeficiency_vaccines.json``, the English copied verbatim;
this module only reads that file. Not every immunodeficiency forbids every
live vaccine — selective IgA deficiency forbids OPV, BCG, dengue and yellow
fever and the table says other live vaccines appear safe; complement
deficiency forbids none — and a warning that ignored the difference would
cry wolf until people stopped reading it.

**Which row is this child.** Two ways, and neither is a guess:

* the immunology panel's own condition chips on the problem list (SCID, CVID,
  CGD, IgA deficiency, complement deficiency) — each is *named* in the
  table's own words, so the row it belongs to is the table's, not ours;
* the panel's field «نوع نقص المناعة حسب جدول CDC», where the doctor picks
  the row for anything else (HIV, partial DiGeorge, a transplant…).

Free text on the problem list is not matched against the table. A guessed
row on a child's file is a clinical claim nobody made.

**What it does with the answer.** A *warning*, never a block: before a dose
is recorded (``hold_for``), and on the panel (:func:`alert`). The doctor is the
one who knows the child's CD4 count or whether the chemotherapy finished, and
the table itself says «depending on immune status» for those rows — so those
come out as «راجع», and the firm ones as «ممنوع حسب الجدول».
"""

import json
import os
from functools import lru_cache

from app.extensions import db

FIELD = "immune_cdc_row"
DUE_NOW = ("due", "overdue", "national", "suggested")
_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data",
                     "cdc_immunodeficiency_vaccines.json")


@lru_cache(maxsize=1)
def table():
    with open(_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def row(key):
    return next((r for r in table()["rows"] if r["key"] == key), None)


def _row_by_label(label):
    return next((r for r in table()["rows"] if r["label_ar"] == label), None)


def _row_by_chip(chip):
    return next((r for r in table()["rows"] if chip in r["chips"]), None)


# ----------------------------------------------------------- the child ------
def rows_for(patient_id):
    """``[{"row", "since", "how"}]`` — the table rows this child's file puts
    them in, each with the day it was written there (the earliest, when the
    same row is reached twice)."""
    from app.models import Measurement, PatientProblem
    from app.utils import panels
    from app.utils.clock import local_date

    found = {}

    def keep(r, since, how):
        if r is None:
            return
        cur = found.get(r["key"])
        if cur is None or (since and (cur["since"] is None or since < cur["since"])):
            found[r["key"]] = {"row": r, "since": since, "how": how}

    chips = {c["label_ar"]: c["code"]
             for c in panels.conditions_for("immunology")}
    for p in PatientProblem.query.filter_by(patient_id=patient_id).all():
        if p.status == "resolved" or p.title not in chips:
            continue
        keep(_row_by_chip(chips[p.title]), p.onset_date or p.noted_date,
             "problem")

    latest = (Measurement.query
              .filter(Measurement.patient_id == patient_id,
                      Measurement.code == FIELD)
              .order_by(Measurement.recorded_at.desc(), Measurement.id.desc())
              .first())
    if latest is not None and latest.value_text:
        keep(_row_by_label(latest.value_text.strip()),
             local_date(latest.recorded_at), "panel")
    return list(found.values())


# ------------------------------------------------------------ a vaccine -----
def _names_for(vaccine):
    """The table's names this catalogue vaccine answers to."""
    code = (vaccine.code or "").upper()
    names = {name for name, codes in table()["codes"].items() if code in codes}
    if names:
        return names
    # A clinic vaccine under a code the table does not know (an MR, say) is
    # read by what is in it (``utils/vaccine_components``): a live measles,
    # mumps or rubella component is the table's MMR, varicella its VARICELLA.
    from app.utils.vaccine_components import components_of

    comps = set(components_of(vaccine))
    if comps >= {"measles", "mumps", "rubella", "varicella"}:
        return {"MMRV"}
    if comps & {"measles", "mumps", "rubella"}:
        names.add("MMR")
    if "varicella" in comps:
        names.add("VARICELLA")
    # The other live antigens a product can carry (``utils/vaccine_antigens``)
    # — all four are live whatever the brand: oral polio, BCG, yellow fever,
    # rotavirus. Influenza and typhoid are not read: their antigen alone does
    # not say live (LAIV, Ty21a) or inactivated.
    from app.utils.vaccine_antigens import antigens_of

    live = {"opv": "OPV", "bcg": "BCG", "yellow_fever": "YELLOWFEVER",
            "rotavirus": "ROTA"}
    for key in antigens_of(vaccine):
        if key in live:
            names.add(live[key])
    return names


def _is_live(vaccine):
    return (vaccine.vaccine_type or "") == "live"


def verdicts(rows, vaccine):
    """``[{"row", "level"}]`` — ``"contra"`` where the row's cell names this
    vaccine (or says all live / live bacterial and it is one), ``"review"``
    where the cell says it depends on immune status."""
    names = _names_for(vaccine)
    data = table()
    bacterial = bool(names & set(data["live_bacterial"]))
    out = []
    for got in rows:
        r = got["row"]
        level = None
        if names & set(r["contra"]):
            level = "contra"
        elif r["all_live"] and _is_live(vaccine):
            level = "contra"
        elif r["live_bacterial"] and bacterial:
            level = "contra"
        elif names & set(r["review"]):
            level = "review"
        elif r["review_all_live"] and _is_live(vaccine):
            level = "review"
        if level:
            out.append({"row": r, "level": level, "since": got["since"],
                        "how": got["how"]})
    return out


def hold_for(patient_id, vaccine):
    """What the table says about giving this vaccine to this child, or
    ``[]``. Read before a dose is recorded."""
    rows = rows_for(patient_id)
    return verdicts(rows, vaccine) if rows else []


def holds(patient_id):
    """``{vaccine_id: [verdict]}`` over the whole catalogue — what the give
    buttons on the visit and the vaccination screens ask before they post."""
    from app.models import Vaccine

    rows = rows_for(patient_id)
    if not rows:
        return {}
    out = {}
    for v in Vaccine.query.all():
        got = verdicts(rows, v)
        if got:
            out[v.id] = got
    return out


def message(vaccine, found, lang="ar"):
    """One line for a confirm box: the vaccine, each row, and its word."""
    from app.i18n import t

    parts = []
    for f in found:
        label = f["row"]["types_en"] if lang == "en" else f["row"]["label_ar"]
        parts.append(t("immune_vax.line_" + f["level"], row=label,
                       cell=f["row"]["cell_en"]))
    return t("immune_vax.confirm", vaccine=vaccine.display_name(lang),
             lines=" — ".join(parts))


def _on_or_before(due, today):
    """The plan carries its due dates as ISO text for the screens."""
    from datetime import date

    if isinstance(due, str):
        try:
            due = date.fromisoformat(due[:10])
        except ValueError:
            return False
    return due is not None and due <= today


# ------------------------------------------------------------- the alert ----
def alert(patient_id):
    """The panel's «تطعيم حي مع نقص مناعة — راجع».

    ``{"given": [...], "due": [...]}`` — a contraindicated (or «راجع») live
    vaccine **given on or after** the day the row was written, and one the
    child's schedule has **due now or overdue**. ``None`` when neither."""
    from app.models import Patient, PatientVaccine, Vaccine
    from app.utils import vaccines as vx

    rows = rows_for(patient_id)
    if not rows:
        return None
    given, due = [], []
    doses = (PatientVaccine.query
             .filter_by(patient_id=patient_id, event_type="given")
             .filter(PatientVaccine.given_date.isnot(None)).all())
    for d in doses:
        v = d.vaccine or db.session.get(Vaccine, d.vaccine_id)
        for f in verdicts(rows, v):
            if f["since"] is None or d.given_date >= f["since"]:
                given.append({"vaccine": v.display_name("ar"),
                              "date": d.given_date, "level": f["level"],
                              "row": f["row"]["label_ar"]})
    child = db.session.get(Patient, patient_id)
    try:
        plan = vx.patient_plan(child, "ar") if child is not None else []
    except Exception:  # noqa: BLE001 — a schedule that cannot be read is no reason to hide a dose already given
        plan = []
    from app.utils.clock import local_today

    today = local_today()
    for item in plan:
        v = item.get("vaccine")
        if v is None:
            continue
        # Due now: the schedule's own «due» and «overdue», and a dose whose
        # day has come that the plan files as the national schedule's (given
        # at the government unit) or as suggested for this age — still a
        # dose somebody is about to give this child.
        if not any(d.get("status") in DUE_NOW
                   and (d.get("status") in ("due", "overdue")
                        or _on_or_before(d.get("due_date"), today))
                   for d in item.get("doses") or []):
            continue
        for f in verdicts(rows, v):
            due.append({"vaccine": v.display_name("ar"), "level": f["level"],
                        "row": f["row"]["label_ar"]})
    if not given and not due:
        return None
    return {"given": given, "due": due}


# ------------------------------------------------------------ the panel -----
def for_visit(patient_id, keys):
    """What the immunology panel shows under its boxes, or ``None`` when this
    doctor does not work it: the next IVIG day from the last dose and the
    child's own interval, and the CDC row(s) with the vaccines it names."""
    if "immunology" not in (keys or ()):
        return None
    from datetime import timedelta

    from app.models import Vaccine
    from app.utils import panel_alerts

    last = panel_alerts._panel_date(patient_id, "ivig_last")
    every, _ = panel_alerts._latest_panel(patient_id, "ivig_every_days")
    nxt = None
    if last is not None and every and every > 0:
        nxt = {"date": last + timedelta(days=int(every)), "last": last,
               "every": int(every)}
    rows = rows_for(patient_id)
    named = []
    if rows:
        for v in Vaccine.query.order_by(Vaccine.sort_order, Vaccine.id).all():
            for f in verdicts(rows, v):
                named.append({"vaccine": v.display_name("ar"),
                              "level": f["level"], "row": f["row"]["key"]})
    if nxt is None and not rows:
        return None
    return {"next": nxt, "rows": rows, "named": named,
            "source": table()["source"]}


def hold_map(patient_id, lang="ar"):
    """``{vaccine_id: confirm text}`` for the give buttons."""
    from app.models import Vaccine

    out = {}
    for vid, found in holds(patient_id).items():
        v = db.session.get(Vaccine, vid)
        out[str(vid)] = message(v, found, lang)
    return out
