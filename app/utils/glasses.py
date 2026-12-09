"""The glasses prescription — the owner, 8–9 Dec 2026: «ورقة لوحدها، وزوّد PD
وADD ونوع العدسة … وممكن تضاف فى الروشته».

What the eye panel wrote on this visit, laid out the way an optician reads
it: for each eye Sph, Cyl and Axis (astigmatism is the Cyl with its Axis),
the reading addition (ADD), the pupillary distance and the lens type, with
the doctor's notes as written. Printed on a sheet of its own; and on the
medicines prescription as well when the doctor said so on the panel
(«اطبع المقاس في الروشتة كمان»).

Nothing is worked out here: the numbers are the doctor's, as typed. A side
with no Sph is not printed — an empty row would be a prescription nobody
wrote.
"""
SIDES = ("r", "l")
ON_RX = "نعم"


def _num(rows, code):
    row = rows.get(code)
    return getattr(row, "value_num", None) if row is not None else None


def _text(rows, code):
    row = rows.get(code)
    return (getattr(row, "value_text", None) or "").strip() if row is not None else ""


def signed(value, places=2):
    """``+1.25`` / ``-0.50`` / ``0.00`` — the way a lens power is written."""
    if value is None:
        return ""
    return f"{value:+.{places}f}" if value else f"{0:.{places}f}"


def read(visit):
    """``{"r": {sph, cyl, axis, add}, "l": …, "pd", "lens", "notes"}`` from
    this visit's eye panel, or ``None`` when neither eye has a Sph."""
    from app.utils import panels

    rows = panels.all_readings(visit)
    out = {}
    for side in SIDES:
        sph = _num(rows, f"refraction_sph_{side}")
        if sph is None:
            continue
        axis = _num(rows, f"refraction_axis_{side}")
        out[side] = {"sph": sph, "cyl": _num(rows, f"refraction_cyl_{side}"),
                     "axis": int(round(axis)) if axis is not None else None,
                     "add": _num(rows, f"add_{side}")}
    if not out:
        return None
    out["pd"] = _num(rows, "pd_mm")
    out["lens"] = _text(rows, "lens_type")
    out["notes"] = _text(rows, "lens_notes")
    return out


def on_rx(visit):
    """Whether the doctor asked for the glasses on the medicines prescription."""
    from app.utils import panels

    if visit is None:
        return False
    return _text(panels.all_readings(visit), "glasses_on_rx") == ON_RX


def for_rx(rx):
    """The glasses for a prescription's paper, or ``None``."""
    visit = getattr(rx, "visit", None)
    return read(visit) if visit is not None and on_rx(visit) else None
