"""Today's peak flow as a share of the child's own best — the chest and
allergy review of 30 Nov 2026 (SPECIALTY_REVIEW_PLAN).

Arithmetic only: today's PEF over the personal best the doctor wrote, as a
percentage. The best is the doctor's figure («أحسن PEF شخصي», written once
and changed when the child does better), never the highest number the program
happens to find — a reading taken on a bad day is not a best. No zone is
coloured here: where a percentage turns from green to yellow is an action
plan's line, and an action plan is the doctor's.
"""
from app.utils.endo import latest_panel_number, latest_panel_number_on_visit

#: What a panel may ask for under it, by name, in the catalogue's ``calcs``.
CALCS = {"pef_percent_best"}


def panel_asking(keys):
    from app.utils import panels

    for key in keys or ():
        if CALCS & set((panels.panel(key) or {}).get("calcs") or []):
            return key
    return None


def percent_of_best(pef, best):
    try:
        pef, best = float(pef), float(best)
    except (TypeError, ValueError):
        return None
    if pef <= 0 or best <= 0:
        return None
    return round(pef / best * 100)


def read(visit):
    """``{"pef", "best", "pct"}`` for this visit, or ``None``: today's PEF
    only — last month's reading over today's best is a number nobody took."""
    pef = latest_panel_number_on_visit(visit, "pef")
    best = latest_panel_number(visit.patient_id, "pef_best")
    pct = percent_of_best(pef, best)
    return {"pef": pef, "best": best, "pct": pct} if pct is not None else None
