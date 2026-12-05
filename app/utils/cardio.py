"""Two paediatric cardiology numbers the program can work out, and will not
pretend to interpret beyond what the published rule says.

Asked for after checking the specialty was covered: *"الضغط في الأربع أطراف
والتشبّع قبل/بعد القناة، والبرنامج يحسب الفرق"*.

Both are subtractions. Neither is worth a module for the arithmetic — they are
here because **the subtraction is the easy half and the threshold is the half
that has to be right**, and because a number a doctor is shown next to the word
"coarctation" has to be traceable to a published rule rather than to whatever
seemed sensible on the afternoon it was written.

**The arm–leg gradient.** In a healthy child the legs read the same as the arms
or a little higher. In coarctation of the aorta the legs read *lower*, and an
upper-limb systolic exceeding the lower limb by more than 20 mmHg is the
commonly used threshold for "this needs looking at". The right arm is the
reference because the right subclavian artery leaves the aorta proximal to
where most coarctations sit; a coarctation beyond the left subclavian shows as
right arm higher than left, so that difference is reported too rather than
averaged away.

**Pre- and post-ductal saturation.** This one is not a rule of thumb: it is the
newborn CCHD screening algorithm (AAP/AHA 2011, and the protocol every unit
that screens uses), and it has three outcomes rather than two —

* **pass** — ≥95% in either limb *and* the difference ≤3%
* **fail** — anything under 90% in either limb
* **repeat** — 90–94% in both, or a difference over 3%; measured again an hour
  later, and three of these is a fail

**And it is a newborn screen.** Running the algorithm on a five-year-old and
printing "fail" would be putting a word on a number that the word does not
belong to. Past the newborn window the difference is still computed and still
shown — a post-ductal saturation well below the pre-ductal means something at
any age — but it is reported as a difference, not as a screening result.

Nothing here decides anything. It subtracts, it says which published threshold
the answer falls on, and it names the threshold so a doctor can disagree with
it. The decision, and the echo, are theirs.
"""

# The upper-to-lower limb systolic difference above which coarctation is
# usually looked for. Named rather than inlined so the number is arguable.
COARCTATION_MMHG = 20

# A difference between the arms large enough to be worth saying out loud on its
# own: a coarctation distal to the left subclavian presents this way.
ARM_DIFFERENCE_MMHG = 20

# The newborn screen's three numbers.
CCHD_FAIL_BELOW = 90
CCHD_PASS_AT_OR_ABOVE = 95
CCHD_SPREAD = 3

# How long "newborn" lasts for the purpose of the screen. The protocol is run
# at 24–48 hours before discharge; a fortnight is generous and deliberately so,
# because a baby seen at ten days for the first time is still the baby the
# screen was written for.
NEWBORN_DAYS = 14


def _number(value):
    """A reading as a float, or None. Anything unparseable is a blank, not a
    zero: a zero would be a real measurement and a very alarming one."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def four_limb(right_arm=None, left_arm=None, right_leg=None, left_leg=None):
    """The arm–leg gradient, from whichever limbs were actually measured.

    Returns ``None`` when there is nothing to compare — one arm and no leg is
    a blood pressure, not a gradient, and inventing one from a single reading
    is how a screen ends up making a claim nobody measured.

    ``{gradient, arm, leg, arm_side, leg_side, arm_difference, flags}`` — where
    ``gradient`` is *arm minus leg*, so a positive number is the direction that
    matters. The right arm is preferred as the reference and the *higher* leg
    is used, both of which make the gradient the smaller, more conservative
    number: a screen that reports the largest difference it can find out of
    four readings is a screen that cries wolf.
    """
    arms = {"right": _number(right_arm), "left": _number(left_arm)}
    legs = {"right": _number(right_leg), "left": _number(left_leg)}

    # The right arm is the reference when it is there; otherwise whatever arm
    # was measured, and the screen says which.
    arm_side = "right" if arms["right"] is not None else (
        "left" if arms["left"] is not None else None)
    have_legs = {k: v for k, v in legs.items() if v is not None}
    if arm_side is None or not have_legs:
        return None

    leg_side = max(have_legs, key=lambda side: have_legs[side])
    arm, leg = arms[arm_side], have_legs[leg_side]
    gradient = round(arm - leg, 1)

    arm_difference = None
    if arms["right"] is not None and arms["left"] is not None:
        arm_difference = round(arms["right"] - arms["left"], 1)

    flags = []
    if gradient > COARCTATION_MMHG:
        flags.append("gradient")
    if arm_difference is not None and abs(arm_difference) >= ARM_DIFFERENCE_MMHG:
        flags.append("arms")

    return {
        "gradient": gradient,
        "arm": arm, "leg": leg,
        "arm_side": arm_side, "leg_side": leg_side,
        "arm_difference": arm_difference,
        "flags": flags,
        "threshold": COARCTATION_MMHG,
    }


def ductal(pre=None, post=None, age_days=None):
    """Pre- and post-ductal saturation: the difference, and — for a newborn —
    what the screening algorithm makes of it.

    ``{pre, post, difference, result, reason, newborn, thresholds}``.

    ``result`` is ``pass`` / ``repeat`` / ``fail`` **only when this is a
    newborn**, because that is the population the algorithm was written and
    validated for. Older than that and ``result`` is ``None``: the difference
    is still computed and still worth a doctor's eye, but calling it a failed
    screen would be attaching a word to a number the word does not fit.

    One reading gives a difference of ``None`` and no result. Half of a paired
    measurement is not a paired measurement.
    """
    pre_v, post_v = _number(pre), _number(post)
    newborn = age_days is not None and age_days <= NEWBORN_DAYS

    out = {
        "pre": pre_v, "post": post_v,
        "difference": None, "result": None, "reason": None,
        "newborn": newborn,
        "thresholds": {"fail_below": CCHD_FAIL_BELOW,
                       "pass_at": CCHD_PASS_AT_OR_ABOVE,
                       "spread": CCHD_SPREAD},
    }
    if pre_v is None or post_v is None:
        # A single limb can still fail the screen outright — under 90% is a
        # fail wherever it was measured, and waiting for the other limb before
        # saying so would be the screen holding its tongue at the worst moment.
        lone = pre_v if pre_v is not None else post_v
        if newborn and lone is not None and lone < CCHD_FAIL_BELOW:
            out["result"], out["reason"] = "fail", "below_90"
        return out

    # Signed, and the sign is kept: post-ductal *above* pre-ductal is reversed
    # differential cyanosis, which is rare and is not the same finding as the
    # ordinary way round. Averaging them into an absolute value would hide it.
    out["difference"] = round(pre_v - post_v, 1)

    if not newborn:
        return out

    if pre_v < CCHD_FAIL_BELOW or post_v < CCHD_FAIL_BELOW:
        out["result"], out["reason"] = "fail", "below_90"
    elif (max(pre_v, post_v) >= CCHD_PASS_AT_OR_ABOVE
            and abs(out["difference"]) <= CCHD_SPREAD):
        out["result"], out["reason"] = "pass", "clear"
    else:
        out["result"] = "repeat"
        out["reason"] = ("spread" if abs(out["difference"]) > CCHD_SPREAD
                         else "borderline")
    return out


# ---------------------------------------------------- body surface area --
#: The two published formulas a doctor may choose between (the owner, 28 Nov
#: 2026: «خلى الطريقتين المتاحين والطبيب يختار»), each with its source shown
#: beside the answer. Weight in kg, height in cm, the answer in m².
BSA_FORMULAS = {
    # Mosteller RD. Simplified calculation of body-surface area.
    # N Engl J Med 1987;317:1098.
    "Mosteller": ("Mosteller, N Engl J Med 1987",
                  lambda w, h: (h * w / 3600.0) ** 0.5),
    # Haycock GB, Schwartz GJ, Wisotsky DH. Geometric method for measuring
    # body surface area. J Pediatr 1978;93:62-6.
    "Haycock": ("Haycock, J Pediatr 1978",
                lambda w, h: 0.024265 * (w ** 0.5378) * (h ** 0.3964)),
}


#: DuBois D, DuBois EF. A formula to estimate the approximate surface area if
#: height and weight be known. Arch Intern Med 1916;17:863-71 — the BSA the
#: Korean coronary model was fitted on (JKMS 2024), so it is used with that
#: model only, not offered in the BSA choice above.
DUBOIS = ("DuBois, Arch Intern Med 1916",
          lambda w, h: 0.007184 * (w ** 0.425) * (h ** 0.725))

#: The four arteries, in the order the papers print them.
CORONARIES = ("lmca", "lad", "lcx", "rca")


def _coronary_file():
    import json
    import os

    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "coronary_z.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _coronary_models():
    return _coronary_file()["models"]


#: The BSA each model was fitted on — a model's Z is only its Z with its own
#: BSA formula, so the doctor's BSA choice above does not reach it.
_MODEL_BSA = {"DuBois": DUBOIS, "Haycock": ("Haycock, J Pediatr 1978", BSA_FORMULAS["Haycock"][1])}


def coronary_z(diameter_mm, bsa_m2, sex, artery, model="korean_2024"):
    """The Z score of one coronary diameter by one published model, or
    ``None``. Unrounded: the screen rounds, the class is read from the real
    number. No model is ever averaged with another.

    * ``korean_2024`` — Jin et al., J Korean Med Sci 2024;39:e144, Table 4:
      ``Z = (ln(M) − a − β1·ln(BSA)) / √MSE``, sex-specific, BSA by DuBois.
    * ``boston_2007`` — McCrindle et al., Circulation 2007;116:174:
      ``mean = c·BSA^e − o`` and ``SD = s0 + s1·BSA`` in cm, BSA by Haycock;
      no LCx.
    * ``dallaire_2011`` — Dallaire & Dahdah, J Am Soc Echocardiogr 2011;24:60:
      ``mean = k1·√BSA − k0`` and ``SD = s0 + s1·√BSA`` in mm, BSA by Haycock.
    """
    import math

    m = _coronary_models().get(model)
    d, s = _number(diameter_mm), _number(bsa_m2)
    if not m or not d or not s or d <= 0 or s <= 0:
        return None
    form = m.get("form", "log_sex")
    if form == "log_sex":
        if sex not in ("male", "female"):
            return None
        c = m["coefficients"][sex].get(artery)
        if not c:
            return None
        return (math.log(d) - c["a"] - c["b1"] * math.log(s)) / math.sqrt(c["mse"])
    c = m["coefficients"].get(artery)
    if not c:
        return None
    if form == "power_cm":
        mean = c["c"] * s ** c["e"] - c["o"]
        return (d / 10.0 - mean) / (c["s0"] + c["s1"] * s)
    if form == "sqrt_mm":
        r = math.sqrt(s)
        return (d - (c["k1"] * r - c["k0"])) / (c["s0"] + c["s1"] * r)
    return None


def model_by_option(text):
    """The model key for the word the doctor chose on the panel, or ``None``."""
    for key, m in _coronary_models().items():
        if text and m.get("option") == text.strip():
            return key
    return None


def chosen_model(patient_id, today_text=None):
    """``(key, carried)`` — the model chosen today; else the one last chosen
    for this child on any visit, so a follow-up is read on the same model
    as the visits before it (``carried`` is then True); else the default."""
    key = model_by_option(today_text)
    if key:
        return key, False
    if patient_id:
        from app.models import Measurement

        row = (Measurement.query
               .filter(Measurement.patient_id == patient_id, Measurement.code == "cz_model",
                       Measurement.value_text.isnot(None))
               .order_by(Measurement.recorded_at.desc(), Measurement.id.desc()).first())
        key = model_by_option(row.value_text) if row is not None else None
        if key:
            return key, True
    return _coronary_file()["default_model"], False


def _classification():
    return _coronary_file()["classification"]


def aneurysm_class(z, diameter_mm):
    """The AHA 2017 class of one coronary by its Z and its diameter, or
    ``None`` without a Z — except that a diameter of 8 mm or more is
    large/giant whatever the Z, and with no Z at all (the statement's own «or
    absolute dimension ≥8 mm»; the Korean paper's Table 5 classes its two
    children with no BSA as giant on that alone)."""
    classes = _classification()["classes"]
    giant = classes[-1]
    d = _number(diameter_mm)
    if d is not None and d >= 8:
        return giant["key"]
    if z is None:
        return None
    for c in classes[:-1]:
        if z < c["z_below"]:
            return c["key"]
    return giant["key"]


def coronaries(weight_kg, height_cm, sex, diameters, model="korean_2024", carried=False):
    """``{"bsa", "model", "rows": [{artery, mm, z, class}], …}`` for the
    diameters written by one model, or ``None`` with no diameter or no
    weight and height (or no sex, for a model that is by sex).

    The AHA 2017 class is given only where the model carries it
    (``aha_class``): Boston, whose equations the statement was built on, and
    the Korean model, whose paper applies it. A Dallaire Z gets no class —
    the owner's rule (2 Dec 2026): not swapped in for Boston on its own."""
    models = _coronary_models()
    meta = models.get(model) or models[_coronary_file()["default_model"]]
    model = next(k for k, v in models.items() if v is meta)
    w, h = _number(weight_kg), _number(height_cm)
    given = {a: _number(diameters.get(a)) for a in CORONARIES if _number(diameters.get(a))}
    if not given:
        return None
    no_z = not w or not h or (meta.get("form", "log_sex") == "log_sex"
                               and sex not in ("male", "female"))
    if no_z and not (meta.get("aha_class") and any(mm >= 8 for mm in given.values())):
        # Nothing to say without a Z — unless a diameter of 8 mm or more is
        # giant on its own, which needs no weight, height or sex.
        return None
    bsa_name, bsa_fn = _MODEL_BSA[meta["bsa"]]
    s = None if no_z else bsa_fn(w, h)
    cls = _classification()
    rows = []
    for a, mm in given.items():
        z = None if no_z else coronary_z(mm, s, sex, a, model)
        rows.append({"artery": a, "mm": mm, "z": z,
                     "class": aneurysm_class(z, mm) if meta.get("aha_class") else None,
                     "missing": (meta.get("missing") or {}).get(a)})
    return {"bsa": s, "bsa_source": bsa_name, "model": meta["name"], "model_key": model,
            "carried": carried, "source": meta["source"],
            "checked": meta.get("coefficients_from"), "rows": rows,
            "aha_class": bool(meta.get("aha_class")), "no_class": meta.get("no_class"),
            "classes": {c["key"]: c for c in cls["classes"]},
            "class_source": cls["name"], "class_transcribed": cls["transcribed_from"],
            "serial_rule": cls["serial_rule"]}


def bsa(weight_kg=None, height_cm=None, formula=None):
    """``[{"formula", "source", "m2"}]`` — by the doctor's chosen formula, or
    by both when none is chosen. ``[]`` without both readings: half of what
    a formula needs is not an answer."""
    w, h = _number(weight_kg), _number(height_cm)
    if not w or not h or w <= 0 or h <= 0:
        return []
    names = [formula] if formula in BSA_FORMULAS else list(BSA_FORMULAS)
    return [{"formula": n, "source": BSA_FORMULAS[n][0],
             "m2": round(BSA_FORMULAS[n][1](w, h), 2)} for n in names]


def age_days(patient, on_date):
    """The child's age in whole days, or None when the file has no birth date.

    Days rather than the months everything else uses, because the screen this
    serves is defined in hours: "at 24 to 48 hours, before discharge".
    """
    dob = getattr(patient, "date_of_birth", None)
    if dob is None or on_date is None:
        return None
    return (on_date - dob).days


def read(values, patient=None, on_date=None, weight_kg=None, height_cm=None,
         bsa_formula=None, cz_model=None):
    """Both answers from a panel's ``{code: value}``, for the visit screen.

    Returns ``{"four_limb": …, "ductal": …}`` with either side ``None`` when
    nothing was measured for it, so the screen can show the halves it has
    without waiting for the ones it does not.
    """
    values = values or {}
    days = age_days(patient, on_date) if patient is not None else None
    return {
        "four_limb": four_limb(values.get("bp_right_arm"),
                               values.get("bp_left_arm"),
                               values.get("bp_right_leg"),
                               values.get("bp_left_leg")),
        "ductal": ductal(values.get("spo2_pre_ductal"),
                         values.get("spo2_post_ductal"), days),
        "bsa": bsa(weight_kg, height_cm, bsa_formula),
        # The coronary diameters as Z scores by the model the doctor chose
        # (Korean 2024, Boston 2007 or Dallaire 2011), kept for the child.
        "coronary": coronaries(weight_kg, height_cm, getattr(patient, "gender", None),
                               {a: values.get(a + "_mm") for a in CORONARIES},
                               *(cz_model or ("korean_2024", False))),
    }


# ------------------------------------------------- after an intervention --
def after_intervention(patient_id, on_date):
    """``{"done_on", "days", "implants"}`` for the heart panel, or ``None``
    when there is nothing to say: the newest «تاريخ التدخل اللي اتعمل» the
    cardiologist wrote and the days from it to this visit, and the devices
    the theatre recorded in this child (the implant register), by name."""
    from app.utils import panel_alerts

    done = panel_alerts._panel_date(patient_id, "intervention_done_on")
    implants = []
    try:
        from app.models.theatre import Operation, OperationImplant

        implants = [{"name": i.name, "manufacturer": i.manufacturer}
                    for i in OperationImplant.query
                    .join(Operation, OperationImplant.operation_id == Operation.id)
                    .filter(Operation.patient_id == patient_id)
                    .order_by(OperationImplant.id)]
    except Exception:  # noqa: BLE001 — a clinic without theatres has none
        implants = []
    if done is None and not implants:
        return None
    days = (on_date - done).days if done and on_date and on_date >= done else None
    return {"done_on": done, "days": days, "implants": implants}
