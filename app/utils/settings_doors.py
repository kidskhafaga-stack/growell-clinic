"""«كل الإعدادات في أبوابها» — SETTINGS_PLAN.md إ-١.

One page, four doors, a card for every settings screen the program has. The
screens themselves do not move or change in this stage: each card is a link
to the screen as it is today, and every old link keeps working.

The doors (the owner's answers of 10 Dec 2026):

* ``medical`` — anything that changes a medical decision or what the doctor
  sees in the visit, and the consent wording;
* ``operational`` — the clinic as a place of work: name, logo, numbering,
  bookings, money, staff, printing;
* ``devices`` (3أ «الفنية») — the medical and lab devices and their labels;
* ``it`` (3ب) — update, backup, licence, links to other systems, messages,
  AI keys, security.

A card is shown only when its screen exists in this build and its module is
switched on: a clinic that runs at clinic level does not see the beds,
theatres, lab or imaging cards (``utils/facility.py``). A card the person
cannot open is still shown, grey, with the reason beside it — rather than
vanishing, so nobody wonders where a setting went.

``who`` is what the screen asks (``admin`` / ``owner`` / ``medical`` /
``module``). Since إ-٣ the medical screens ask ``medical``: the administrator,
or the medical director the clinic granted ``medical_settings``.

``tests/test_the_settings_doors.py`` walks every route in the program and
fails when a settings screen is in no door — a new settings screen gets its
door the day it is written.
"""

#: ``(door, icon)`` in page order.
DOORS = (
    ("medical", "heart-pulse"),
    ("operational", "building"),
    ("devices", "cpu"),
    ("it", "hdd-network"),
)

#: ``(door, card key, endpoint, url args, who, module)``. ``who`` is
#: ``"admin"``, ``"owner"``, ``"medical"`` (the administrator or whoever
#: holds ``medical_settings`` — إ-٣), ``"module"`` (the module's permission is
#: enough) or ``"login"`` (anyone signed in opens it; the screen itself says
#: who may change what). ``module`` hides the card while that part is
#: switched off.
CARDS = (
    # ── ١. الطبية ──────────────────────────────────────────────────────
    # The thresholds and the consent wording on their own page, for the
    # medical director the clinic granted them to (إ-٣).
    ("medical", "medical_page", "settings.medical", {}, "medical", None),
    ("medical", "clinical", "settings.index", {"tab": "clinical"}, "admin", None),
    ("medical", "consent", "settings.index", {"tab": "consent"}, "admin", None),
    ("medical", "panels", "panels.index", {}, "medical", "panels"),
    ("medical", "panel_alerts", "panels.alerts", {}, "medical", "panels"),
    ("medical", "g6pd", "panels.g6pd_list", {}, "medical", "panels"),
    ("medical", "eye_schedule", "panels.eye_schedule", {}, "medical", "panels"),
    # مدة القساطر حسب سياسة المستشفى (CSS.03 وحزم IPC) — موديول الأسرّة.
    ("medical", "line_policy", "beds.line_policy", {}, "admin", "beds"),
    ("medical", "dev_progress", "panels.dev_progress", {}, "medical", "panels"),
    ("medical", "cardio_followup", "panels.cardio_followup", {}, "admin", "panels"),
    ("medical", "score_bands", "visits.score_bands", {}, "module", "visits"),
    ("medical", "licensed_tools", "visits.licensed_tools", {}, "module", "visits"),
    ("medical", "drugs", "prescriptions.drugs", {}, "medical", "prescriptions"),
    ("medical", "investigations", "prescriptions.investigations", {}, "medical", "prescriptions"),
    ("medical", "rx_templates", "prescriptions.templates", {}, "module", "prescriptions"),
    ("medical", "vaccines", "vaccinations.manage", {}, "module", "vaccinations"),
    ("medical", "fenton", "growth.fenton_file", {}, "medical", "growth"),
    ("medical", "phrases", "visits.phrases_screen", {}, "module", "visits"),
    ("medical", "visit_templates", "visits.visit_templates_screen", {}, "module", "visits"),
    ("medical", "panel_templates", "visits.panel_templates_screen", {}, "module", "visits"),
    ("medical", "cert_texts", "visits.cert_texts", {}, "module", "visits"),
    ("medical", "studies", "visits.study_catalogue", {}, "module", "visits"),
    ("medical", "imaging_catalogue", "imaging.catalogue_page", {}, "module", "imaging"),
    ("medical", "abbreviations", "settings.abbreviations", {}, "medical", None),
    ("medical", "risks", "settings.risks", {}, "medical", None),
    ("medical", "guidelines", "quality.guideline_library", {}, "login", "quality"),
    ("medical", "autoverify", "labs.autoverify_rules", {}, "module", "labs"),
    ("medical", "micro", "labs.micro_lists", {}, "module", "labs"),
    # ── ٢. التشغيلية والإدارية ──────────────────────────────────────────
    ("operational", "identity", "settings.index", {"tab": "clinic"}, "admin", None),
    ("operational", "logo", "settings.index", {"tab": "logo"}, "admin", None),
    ("operational", "numbering", "settings.index", {"tab": "numbering"}, "admin", None),
    ("operational", "board", "settings.index", {"tab": "board"}, "admin", None),
    ("operational", "lists", "settings.index", {"tab": "phrases"}, "admin", None),
    ("operational", "policies", "settings.index", {"tab": "policies"}, "admin", None),
    ("operational", "eta", "settings.index", {"tab": "eta"}, "admin", None),
    ("operational", "visit_types", "settings.visit_types", {}, "admin", None),
    ("operational", "facility", "settings.setup", {}, "owner", None),
    ("operational", "wizard", "settings.wizard", {}, "admin", None),
    ("operational", "services", "finance.services", {}, "module", "finance"),
    ("operational", "payers", "finance.payers", {}, "module", "finance"),
    ("operational", "payer_forms", "finance.payer_forms", {}, "module", "finance"),
    ("operational", "cost_centres", "finance.cost_centre_list", {}, "admin", "finance"),
    ("operational", "shifts", "finance.shifts", {}, "module", "finance"),
    ("operational", "clinics", "appointments.clinics", {}, "module", "appointments"),
    ("operational", "schedules", "appointments.schedules", {}, "module", "appointments"),
    ("operational", "duty", "duty.index", {}, "module", "duty"),
    ("operational", "users", "users.index", {}, "admin", None),
    ("operational", "roles", "users.roles", {}, "admin", None),
    ("operational", "permissions", "users.permissions", {}, "admin", None),
    ("operational", "retention", "users.retention", {}, "admin", None),
    ("operational", "record_access", "users.record_access", {}, "admin", None),
    ("operational", "stock_lists", "inventory.lookups", {}, "module", "inventory"),
    ("operational", "beds", "beds.setup", {}, "module", "beds"),
    ("operational", "theatres", "theatres.setup", {}, "module", "theatres"),
    ("operational", "forms", "forms.index", {}, "login", None),
    ("operational", "website", "website.index", {}, "admin", "website"),
    # One place for the week and the address: the website, the parents page
    # and the away reply all read it (م-٢٦).
    ("operational", "clinic_hours", "settings.clinic_hours", {}, "admin", None),
    ("operational", "loyalty", "settings.loyalty", {}, "admin", None),
    # ── ٣أ. التقنية — الأجهزة («الفنية») ──────────────────────────────────
    ("devices", "devices", "settings.devices", {}, "admin", None),
    ("devices", "lab_devices", "labs.devices", {}, "module", "labs"),
    ("devices", "lab_labels", "labs.labels", {}, "module", "labs"),
    # ── ٣ب. التقنية — البرنامج (الآي تي) ──────────────────────────────────
    ("it", "update", "settings.index", {"tab": "update"}, "admin", None),
    ("it", "ai", "settings.index", {"tab": "ai"}, "admin", None),
    ("it", "licence", "settings.licence", {}, "owner", None),
    ("it", "support", "settings.support", {}, "owner", None),
    ("it", "data", "settings.data_tools", {}, "admin", None),
    ("it", "money_check", "settings.money_check", {}, "admin", None),
    ("it", "old_demo", "settings.old_demo", {}, "owner", None),
    ("it", "channels", "messages.channels_setup", {}, "module", "messages"),
    ("it", "calls", "messages.calls_setup", {}, "module", "messages"),
    ("it", "interop", "interop.index", {}, "admin", None),
    ("it", "parents_online", "settings.parents_online", {}, "admin", None),
    ("it", "audit", "users.audit", {}, "admin", None),
)

#: Routes the walk in the test catches by their name but that are not a
#: settings screen — each with why, so nobody adds a real one here.
NOT_SETTINGS = {
    "settings.index": "the page the tabs live on; its tabs are cards",
    "settings.icd11_progress": "a progress feed for the ICD-11 download (inside «الذكاء الاصطناعي»)",
    "settings.doors": "this page",
    "settings.backup_retention_preview": "a JSON feed for the backup screen's retention preview (inside «النسخ الاحتياطي»)",
    "messages.channels_instagram_start": "an OAuth hop of «قنوات الرسايل»",
    "messages.channels_instagram_callback": "an OAuth hop of «قنوات الرسايل»",
    "messages.channels_mail_oauth_start": "an OAuth hop of «قنوات الرسايل»",
    "messages.channels_mail_oauth_callback": "an OAuth hop of «قنوات الرسايل»",
    "messages.channels_tiktok_start": "an OAuth hop of «قنوات الرسايل»",
    "messages.channels_tiktok_callback": "an OAuth hop of «قنوات الرسايل»",
    "quality.risks": "the risk register — a record of risks, not a setting",
    "reports.management_board": "a report",
    "reports.cost_centres": "a report (what each cost centre brought in and cost)",
    "visits.followups": "the doctor's follow-up list, not a setting",
    "panels.cardio_children": "a list of children by septal defect (ق-٨) — a report; its doors are the heart follow-up table and the card under the panel",
    "visits.mine_followups_csv": "a download of that list",
    "settings.parents_online_files": "the Cloudflare files download (inside «الأهل أونلاين»)",
    "website.preview": "the preview of «إدارة موقعك» (its «انشر على الموقع» button)",
    "website.photo": "a photo of «إدارة موقعك», shown on that screen",
    "auth.two_factor_setup": "each person setting up their own phone for the two-step sign-in (the door is their profile); the clinic's rule for it is under «سياسات التشغيل»",
}


def _endpoints():
    from flask import current_app

    return {r.endpoint for r in current_app.url_map.iter_rules()}


def _can(user, who, module):
    if not getattr(user, "is_authenticated", False):
        return False
    if who == "owner":
        return bool(user.is_owner)
    if who == "admin":
        return bool(user.is_admin)
    if who == "login":
        return True
    if who == "medical":
        return bool(user.is_admin or user.can("medical_settings"))
    return bool(module) and user.can_access(module)


def doors(user):
    """``[{key, icon, cards: [{key, endpoint, args, who, module, can}]}]``
    — the cards this build has and this place runs, in page order. A door
    with no card is left out."""
    from app.utils.facility import module_enabled

    there = _endpoints()
    out = []
    for door, icon in DOORS:
        cards = []
        for d, key, endpoint, args, who, module in CARDS:
            if d != door or endpoint not in there:
                continue
            if module and not module_enabled(module):
                continue
            cards.append({"key": key, "endpoint": endpoint, "args": dict(args),
                          "who": who, "module": module,
                          "can": _can(user, who, module)})
        if cards:
            out.append({"key": door, "icon": icon, "cards": cards})
    return out


def in_a_door():
    """Every endpoint some card points at."""
    return {c[2] for c in CARDS}
