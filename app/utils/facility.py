"""Facility profile — three *separate* layers, configured not forked:

1. **Facility Type** — the administrative shape only (single-doctor clinic,
   medical center, hospital…). Used only to preset sensible defaults.
2. **Capabilities** (Services & Specialties) — what the facility actually
   offers (vaccination, ECG, ultrasound, lab, pharmacy…), grouped and
   multi-select. Any facility may offer any mix, regardless of its type.
3. **Modules** — the software modules switched on. Derived automatically from
   the chosen capabilities, then freely overridable.

Templates bundle a type + a capability set as a one-click starting point.
Nothing here is hardcoded into business logic — screens ask ``module_enabled``.
"""
import json

from app.models import Setting
from app.models.permissions import MODULES

# Modules that make no sense to disable — the app can't run without them.
ALWAYS_ON = {"dashboard", "settings", "users"}

# Modules that are **off until a clinic switches them on**, even on a copy
# that has never run the setup wizard.
#
# Everything else is on by default, and that is right for the paediatric core:
# it is what the program was before the wizard existed, and a clinic upgrading
# into a version that added the wizard must not lose screens it was using
# yesterday. A specialty is the opposite case. A paediatric clinic is not a
# dental clinic, and turning dentistry on for every existing clinic because
# the module now exists would put a tooth chart on their patients' files and
# a dental price list in their books without anybody asking for either.
#
# So the default runs the other way here: nothing until somebody says so.
OPT_IN_MODULES = {"dentistry", "panels", "observations", "beds",
                  "emergency", "nicu", "icu", "ward", "theatres", "labs",
                  "imaging", "pharmacy", "duty", "programs", "ambulance",
                  "telemedicine", "teaching"}

# **Parts of the program that are not modules** — they have no screen in the
# side menu of their own and no row in the roles table, but a clinic still
# decides whether it runs them. The owner, on a single-doctor clinic: «الجزء
# ده باين ليه فى العيادة ده شغل بتاع مستشفيات؟ وليه مش بيان فى المديولز؟» —
# the incident book, the root-cause analysis and infection control were
# showing to a clinic without a bed, and nothing let it switch them off.
#
# * ``complaints`` — the complaints book. On unless switched off, as it
#   always was: clinics take complaints too.
# * ``quality`` — incidents, root-cause analysis, the committees, the
#   measures and the guidelines (GAHAR QPI).
# * ``ipc`` — infection control: alert organisms, bundles, cleaning,
#   sterilisation, outbreaks and hand hygiene.
#
# ``quality`` and ``ipc`` are a hospital's: on a configured copy that never
# said, they follow the wards (``beds``) — a hospital that has them keeps
# them, a clinic without a bed does not see them. Ticking a ward, an ICU, an
# NICU, an emergency room or a theatre in the wizard switches them on.
#
# * ``website`` — «إدارة موقعك»: what a clinic that has its own website puts on
#   it, the «انشروا رأيي على الموقع» tick on the survey, and the site's booking
#   requests. The owner, 19 Dec 2026: «الموقع ده خاص بس بالعيادة دي لكن مش خاص
#   بالبرنامج … لو في اي حد عنده موقع وعايز يدير من عليه احنا هنفتح له». So it
#   is in every copy and **off until somebody switches it on** — a clinic with
#   no website sees no door and no new tick on its survey.
FACILITY_PARTS = ["complaints", "quality", "ipc", "website"]
HOSPITAL_PARTS = ("quality", "ipc")
#: Parts that are off until switched on, on every copy.
OFF_PARTS = ("website",)

# Modules an admin may turn on/off — and the parts, in the same grid.
TOGGLEABLE_MODULES = [m for m in MODULES if m not in ALWAYS_ON] + FACILITY_PARTS

# Every facility gets these regardless of capabilities.
#
# **``prescriptions`` is here because writing one is what a consultation is.**
# It was left out, and the consequence was not a missing tick: it is not an
# opt-in specialty, so it ships *on* — and then the first run of the wizard
# computed the enabled set as base + capabilities, `prescriptions` was in
# neither, and the screen a doctor uses every visit **switched itself off**.
# A single-doctor clinic ticking "general consultation" and losing the
# prescription writer is the report this fixed, and it is the exact thing the
# wizard exists not to do.
#
# The pharmacy capability is a different question and stays where it is: a
# counter, a queue and a handover are a clinic dispensing its own medicines.
# Writing the paper is not that, and a clinic whose families fill their
# prescriptions outside still writes them.
BASE_MODULES = ["patients", "appointments", "finance", "reports", "messages",
                "ai", "prescriptions",
                # The complaints book — a part, not a module; every facility
                # takes complaints (see FACILITY_PARTS).
                "complaints"]

# --- Layer 1: administrative facility types (NOT services) -----------------
# Each carries a default capability set the wizard pre-ticks; fully editable.
FACILITY_TYPES = {
    "single_doctor":     {"icon": "person-badge",
                          "caps": ["general_consultation", "followup"]},
    "multi_doctor":      {"icon": "people",
                          "caps": ["general_consultation", "followup"]},
    "polyclinic":        {"icon": "hospital",
                          "caps": ["general_consultation", "followup"]},
    "medical_center":    {"icon": "buildings",
                          "caps": ["general_consultation", "followup",
                                   "laboratory", "ultrasound", "pharmacy"]},
    "hospital":          {"icon": "hospital",
                          "caps": ["general_consultation", "followup", "laboratory",
                                   "ultrasound", "xray", "pharmacy",
                                   "emergency_care", "ward", "icu",
                                   "surgery"]},
    "diagnostic_center": {"icon": "activity",
                          "caps": ["ecg", "echo", "ultrasound", "laboratory"]},
    "pediatric_center":  {"icon": "emoji-smile",
                          "caps": ["general_consultation", "followup",
                                   "vaccination", "growth_monitoring"]},
    "specialized_center": {"icon": "star",
                           "caps": ["general_consultation", "followup"]},
}
DEFAULT_FACILITY_TYPE = "pediatric_center"

# --- Layer 2: capabilities (services & specialties), grouped ---------------
CAPABILITY_GROUPS = {
    "clinical":   ["general_consultation", "followup", "vaccination",
                   "growth_monitoring", "emergency_care", "home_care",
                   "dentistry", "newborn_care"],
    "diagnostic": ["ecg", "echo", "eeg", "spirometry", "audiology",
                   "vision_screening"],
    "imaging":    ["ultrasound", "xray", "ct", "mri"],
    "laboratory": ["laboratory", "sample_collection", "pathology"],
    "pharmacy":   ["pharmacy", "clinical_pharmacy"],
    "inpatient":  ["observation", "day_care", "ward", "nicu", "icu"],
    # A group of its own rather than a line inside "inpatient": a hospital
    # that operates and one that admits are different claims about a place,
    # and a day-case unit is the second without the first.
    "surgical":   ["surgery"],
}
ALL_CAPABILITIES = [c for group in CAPABILITY_GROUPS.values() for c in group]

# --- Layer 3: which modules each capability needs (existing modules only) ---
CAPABILITY_MODULES = {
    "general_consultation": {"visits"},
    "followup": {"visits"},
    "vaccination": {"vaccinations", "inventory"},
    "growth_monitoring": {"growth"},
    "dentistry": {"dentistry", "visits"},
    # Seeing newborns. Not the same as seeing children: a clinic whose
    # youngest patient is three has no use for an hour-by-hour bilirubin table
    # on its settings screen, and showing it implies they ought to be using
    # it. Same argument as `dentistry` — a paediatric clinic is not a dental
    # one, and it is not a neonatal one either.
    "newborn_care": {"visits", "growth"},
    # And the rota with it: a department that is open at three in the
    # morning is a department somebody is covering, and the shift they work
    # is the one thing about it the program could not pay for.
    "emergency_care": {"visits", "observations", "beds", "emergency", "duty", "quality", "ipc"},
    "home_care": {"visits"},
    "ecg": {"visits"}, "echo": {"visits"}, "eeg": {"visits"},
    "spirometry": {"visits"}, "audiology": {"visits"}, "vision_screening": {"visits"},
    # The sonar is a device study, like the echo: done in the clinic room.
    # Films, CT and MRI are radiology's, which is a module of its own.
    "ultrasound": {"visits", "inventory"},
    "xray": {"visits", "inventory", "imaging"},
    "ct": {"visits", "inventory", "imaging"},
    "mri": {"visits", "inventory", "imaging"},
    # A lab of its own means a bench of its own: the rack, the sample and the
    # result belong to whoever runs it. A clinic that *sends* its tests out
    # ticks nothing here and keeps ordering from the visit screen exactly as
    # before — which is why this switches on `labs` and the plain `visits`
    # ordering never depended on it.
    "laboratory": {"visits", "labs"},
    "sample_collection": {"visits", "labs"},
    "pathology": {"visits", "labs"},
    # A pharmacy of its own means a counter: the queue, the review and the
    # handover. A clinic that writes prescriptions for families to fill
    # outside ticks neither and keeps the writer exactly as it is.
    "pharmacy": {"prescriptions", "inventory", "pharmacy"},
    # A clinical pharmacist reads the charts of children in beds, so this
    # switches the beds on too — the ward screens are the whole of what the
    # capability means, and without them it would tick a box and change
    # nothing anybody could point at.
    "clinical_pharmacy": {"prescriptions", "pharmacy", "beds", "observations"},
    # Every one of these is somewhere a child is watched rather than seen
    # once, so each of them wants the rounds. A clinic that ticks "emergency"
    # in the wizard and then cannot record a second temperature has been sold
    # a department that does not work — which is the gap this module closes.
    "observation": {"visits", "observations"},
    "day_care": {"visits", "observations", "beds"},
    # Each of these three now has a screen of its own, so ticking the
    # capability has to switch that screen on as well. It did not for the two
    # slow ones: a hospital ticked "ward" in the wizard, got the bed board and
    # the rounds, and had nowhere that answered "who has nobody been round to
    # this morning" — the capability was real and the door to it was missing.
    "ward": {"visits", "observations", "beds", "ward", "duty", "quality", "ipc"},
    # A NICU is never a unit alone: the baby who goes home comes back to the
    # follow-up clinic, and the record it kept inside is the one that clinic
    # reads — the corrected age, the weight gain, the Fenton chart, the
    # birth doses (owner, 11 Dec 2026: «هيبقى معاها عيادة متابعة بعد
    # الحضانة»). Ticking «الحضّانات» used to leave growth, vaccinations and
    # the neonatal panel off, so the unit's own chart and its BCG/HepB had
    # nowhere to go. The wizard only pre-ticks these; a copy already set up
    # keeps whatever it saved.
    "nicu": {"visits", "observations", "beds", "nicu", "duty", "quality", "ipc",
             "growth", "vaccinations", "inventory", "panels"},
    "icu": {"visits", "observations", "beds", "icu", "duty", "quality", "ipc"},
    # The theatre list, and the bed the child wakes up in. `beds` because
    # ``recovery`` has been a unit kind since the wards were built and that is
    # where a case goes afterwards; `observations` because a recovery room is
    # readings at a five-minute interval and nothing else.
    "surgery": {"visits", "observations", "beds", "theatres", "quality", "ipc"},
}

# Ready-made presets: type + capabilities (modules derived).
TEMPLATES = {
    "pediatric_clinic":   {"icon": "emoji-smile", "type": "pediatric_center",
                           "caps": ["general_consultation", "followup",
                                    "vaccination", "growth_monitoring"]},
    "pediatric_dental_clinic": {"icon": "emoji-smile",
                                "type": "specialized_center",
                                "caps": ["general_consultation", "followup",
                                         "dentistry"]},
    "cardiology_clinic":  {"icon": "heart-pulse", "type": "specialized_center",
                           "caps": ["general_consultation", "followup",
                                    "ecg", "echo"]},
    "vaccination_center": {"icon": "shield-plus", "type": "specialized_center",
                           "caps": ["vaccination"]},
    "medical_center":     {"icon": "buildings", "type": "medical_center",
                           "caps": ["general_consultation", "followup",
                                    "laboratory", "ultrasound", "xray", "pharmacy"]},
    # **والمستشفى كانت نوع من غير قالب.** `FACILITY_TYPES["hospital"]`
    # موجود من زمان، إنما الطريق السريع — «ابدأ من قالب جاهز» — كان
    # خمسة كلهم عيادات ومراكز. فمستشفى كانت بتبدأ من صفر وتعلّم تسع
    # قدرات بإيدها، وهي أكتر منشأة محتاجة الطريق السريع.
    "hospital":           {"icon": "hospital", "type": "hospital",
                           "caps": ["general_consultation", "followup",
                                    "laboratory", "ultrasound", "xray",
                                    "pharmacy", "emergency_care", "ward",
                                    "nicu", "icu", "surgery"]},
}


# --- reads -----------------------------------------------------------------
def facility_type():
    return Setting.get("facility_type") or DEFAULT_FACILITY_TYPE


def is_configured():
    return Setting.get("facility_configured") == "1"


def capabilities():
    """The capability keys the facility offers (persisted as a JSON list)."""
    raw = Setting.get("facility_capabilities")
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return [c for c in data if c in CAPABILITY_MODULES]


def offers(capability):
    """Whether this clinic said it does this.

    The first thing to gate on a capability rather than a module, so this
    helper did not exist: `dentistry` is a module and `module_enabled`
    answered for it. Newborn care needs no module of its own — it is a few
    fields and a calculator on screens that already exist — and gating it on
    a module would have meant inventing one to hold a checkbox.

    Off for every clinic that has not run the wizard, which is the right way
    round: `capabilities()` is empty until somebody chooses, unlike modules,
    which stay on so an upgrading clinic does not lose screens it used
    yesterday. Nobody loses a screen they never had.
    """
    return capability in capabilities()


def default_caps_for(type_key):
    preset = FACILITY_TYPES.get(type_key) or FACILITY_TYPES[DEFAULT_FACILITY_TYPE]
    return list(preset["caps"])


def derive_modules(caps):
    """Modules implied by a capability set: the base set + each capability's
    required modules (limited to real, toggleable modules)."""
    wanted = set(BASE_MODULES)
    for cap in caps:
        wanted |= CAPABILITY_MODULES.get(cap, set())
    return [m for m in TOGGLEABLE_MODULES if m in wanted]


def module_enabled(module):
    """Is ``module`` switched on?

    ``ALWAYS_ON`` modules are never disabled. The rest are on until the wizard
    runs, which keeps a clinic upgrading into the wizard from losing screens
    it used yesterday — except the opt-in specialties, which are off until
    somebody asks for them however configured this copy is. See
    :data:`OPT_IN_MODULES`.
    """
    if module in ALWAYS_ON:
        return True
    if module in FACILITY_PARTS:
        return _part_enabled(module)
    # The licence narrows, it never widens. A clinic that has not switched a
    # specialty on does not get it because a licence mentions it, and one
    # that has switched it on loses it if the licence does not — so both
    # questions are asked and both have to say yes. A licence that says
    # nothing about modules (every one issued before the field existed)
    # answers yes to all of them.
    from app.utils.licensing import module_licensed
    if not module_licensed(module):
        return False
    # One read for every module rather than one per module. The sidebar asks
    # this about all of them while drawing any page, so this was fifteen
    # queries on every screen in the program.
    switches = Setting.group("mod_enabled")
    if module in OPT_IN_MODULES:
        value = switches.get(f"mod_enabled:{module}")
        if value is None:
            # A module split out of another follows its parent until somebody
            # sets it: radiology was part of the lab, and a copy that has not
            # yet run the upgrade's one-time split must not lose its films.
            from app.utils.licensing import SPLIT_FROM
            parent = SPLIT_FROM.get(module)
            if parent:
                value = switches.get(f"mod_enabled:{parent}")
        return value == "1"
    if not is_configured():
        return True
    return switches.get(f"mod_enabled:{module}") != "0"


def _part_enabled(part):
    """A part's switch; if never set, ``complaints`` is on and the hospital
    parts follow the wards on a configured copy (on before the wizard ran,
    as everything is). Not narrowed by the licence: these were never
    licensed separately, and a clinic must not lose its complaints book to a
    licence signed before the switch existed."""
    value = Setting.group("mod_enabled").get(f"mod_enabled:{part}")
    if value is not None:
        return value == "1"
    if part in OFF_PARTS:
        return False
    if part in HOSPITAL_PARTS and is_configured():
        return module_enabled("beds")
    return True


def enabled_modules():
    return [m for m in MODULES if module_enabled(m)]


# --- write -----------------------------------------------------------------
def apply_facility(type_key, facility_name, caps, modules):
    """Persist all three layers. ``caps``/``modules`` are the ticked sets.
    Does NOT commit — caller commits."""
    if type_key not in FACILITY_TYPES:
        type_key = DEFAULT_FACILITY_TYPE
    Setting.set("facility_type", type_key)
    if facility_name:
        Setting.set("clinic_name", facility_name)
        # The wizard is usually where the program first learns whose clinic
        # it is. A fresh copy needs nothing done — the letters derive from
        # the name on their own. This is for the copy that upgraded into
        # the derivation carrying the old shipped `PM`/`GC` rows, which a
        # stored value outranks: with no file number issued yet, the wizard
        # is allowed to clear them out. Once one is issued, it declines.
        from app.utils import numbering
        numbering.adopt_clinic_name()
    clean_caps = [c for c in caps if c in CAPABILITY_MODULES]
    Setting.set("facility_capabilities", json.dumps(clean_caps))
    # A clinic that does an echo, a sonar, a spirometry, an ECG or an EEG gets
    # the device board's door. Never taken away here: studies already ordered
    # still need it.
    from app.utils import device_board
    if any(c in device_board.CAPABILITIES for c in clean_caps):
        device_board.mark_used()
    wanted = set(modules)
    for m in TOGGLEABLE_MODULES:
        Setting.set(f"mod_enabled:{m}", "1" if m in wanted else "0")
    Setting.set("facility_configured", "1")
