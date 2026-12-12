"""The Apgar score — the NICU review (12 Dec 2026), done by GAHAR's rule of
keeping what is done in the medical record.

What the code follows:

* **The 1953 table, as printed.** Five signs — heart rate, breathing, muscle
  tone, reflex irritability, colour — each 0, 1 or 2; the total is their sum.
  Source: Apgar V. 1953, Table 1 as reprinted (CC BY) in Dalili H. et al.,
  PLoS One 2016;11(2):e0149464.
* **All five signs or the total alone.** The doctor ticks each sign and the
  program adds them up; when the paper only says «Apgar 8», the total is
  typed as it says. Four signs out of five is refused: that is not a score.
* **No verdict.** AAP/ACOG (Pediatrics 2015;136:819): the score «does not
  predict individual neonatal mortality or neurologic outcome; and should not
  be used for that purpose», and a score given during resuscitation is not
  equivalent to one given to a baby breathing on its own. So the program
  shows the numbers and the resuscitation mark beside them — never a band,
  a colour for «low», or an alert.
* **One record per child.** A fact about the birth, edited on one page and
  read by the newborn panel and the incubators' board.
"""
from app.extensions import db
from app.models.apgar import APGAR_MINUTES, APGAR_SIGNS, ApgarScore

SOURCE_TABLE = ("Apgar V. Curr Res Anesth Analg 1953;32:260–7 — Table 1 as "
                "printed in Dalili H. et al., PLoS One 2016;11(2):e0149464 (CC BY)")
SOURCE_USE = ("AAP Committee on Fetus and Newborn / ACOG. The Apgar Score. "
              "Pediatrics 2015;136(4):819–22")

#: What each sign scores, 0 / 1 / 2, in the table's own words.
SIGN_LEVELS = {
    "heart_rate": ("Absent", "Less than 100", "More than 100"),
    "respiration": ("Absent", "Slow, irregular", "Good, crying"),
    "tone": ("Limp", "Some flexion", "Active motion"),
    "reflex": ("No response", "Grimace", "Cough, sneeze, cry"),
    "color": ("Blue or pale", "Pink body, blue extremities", "Completely pink"),
}


class ApgarError(ValueError):
    """``(key, minute)`` — an i18n key under ``apgar.`` and the minute."""


def rows(patient_id):
    """``{minute: ApgarScore}`` for this child, minutes in order."""
    found = (ApgarScore.query.filter_by(patient_id=patient_id)
             .order_by(ApgarScore.minute).all())
    return {r.minute: r for r in found}


def _score(raw, top, minute, what):
    raw = (raw or "").strip()
    if raw == "":
        return None
    try:
        value = int(raw)
    except ValueError:
        raise ApgarError(("err_number", minute)) from None
    if not 0 <= value <= top:
        raise ApgarError(("err_" + what, minute))
    return value


def _read_minute(form, minute):
    """What the form says for one minute: ``None`` for an empty minute, else
    a dict ready to store. Raises ``ApgarError`` on a score that is not one."""
    p = f"m{minute}_"
    signs = {s: _score(form.get(p + s), 2, minute, "sign") for s in APGAR_SIGNS}
    typed = _score(form.get(p + "total"), 10, minute, "total")
    resus = form.get(p + "resus") in ("1", "on", "yes", "true")
    notes = (form.get(p + "notes") or "").strip()[:300] or None
    given = [v for v in signs.values() if v is not None]
    if given and len(given) != len(APGAR_SIGNS):
        raise ApgarError(("err_partial", minute))
    if given:
        total = sum(given)
        if typed is not None and typed != total:
            raise ApgarError(("err_mismatch", minute))
    else:
        total = typed
    if total is None:
        if resus or notes:
            raise ApgarError(("err_no_score", minute))
        return None
    return {**signs, "total": total, "resuscitation": resus, "notes": notes}


def save(patient_id, form, user_id=None):
    """Write every minute on the form at once. Nothing is written unless all
    of it reads; an emptied minute removes that minute's row."""
    wanted = {m: _read_minute(form, m) for m in APGAR_MINUTES}
    have = rows(patient_id)
    for minute, values in wanted.items():
        row = have.get(minute)
        if values is None:
            if row is not None:
                db.session.delete(row)
            continue
        if row is None:
            row = ApgarScore(patient_id=patient_id, minute=minute)
            db.session.add(row)
        for key, value in values.items():
            setattr(row, key, value)
        row.updated_by = user_id


def line(patient_id=None, found=None):
    """``[(minute, total, resuscitation), …]`` — the short form the panel and
    the board show: «1′ 6 · 5′ 8»."""
    found = rows(patient_id) if found is None else found
    return [(m, r.total, bool(r.resuscitation)) for m, r in found.items()]


def lines_for(patient_ids):
    """``{patient_id: line}`` for many children in one query (the board)."""
    ids = [i for i in patient_ids if i]
    if not ids:
        return {}
    out = {}
    for r in (ApgarScore.query.filter(ApgarScore.patient_id.in_(ids))
              .order_by(ApgarScore.patient_id, ApgarScore.minute)):
        out.setdefault(r.patient_id, []).append((r.minute, r.total,
                                                 bool(r.resuscitation)))
    return out


#: The calculation a panel's catalogue entry names to show the card.
CALC = "apgar"


def for_visit(patient_id, keys):
    """``{"key": panel, "line": [...]}`` when an open panel shows the card."""
    from app.utils import panels

    for key in keys or ():
        if CALC in ((panels.panel(key) or {}).get("calcs") or []):
            return {"key": key, "line": line(patient_id)}
    return None
