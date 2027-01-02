"""System settings (admin): clinic identity, logo and printout options."""
import io
import os
import uuid

from flask import (current_app, flash, g, jsonify, redirect, render_template,
                   request, url_for)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app.data_home import upload_dir
from app.blueprints.settings import settings_bp
from app.extensions import db
from app.i18n import t
from app.models import CONSENT_TYPES as _CONSENT_TYPES
from app.models import ActivityLog, Setting
from app.utils import clinical_rules as _clinical
from app.utils import patient_basics as _basics
from app.utils import consent as _consent
from app.utils import facility as _facility
from app.utils import jaundice as _jaundice
from app.utils.decorators import admin_required, client_ip, module_required, owner_required, medical_settings_required

ALLOWED_LOGO = {"png", "jpg", "jpeg", "webp", "svg", "gif"}

# Settings exposed on the form (text fields).
TEXT_KEYS = [
    # Who says yes to a family's booking request: "both" (the desk, then the
    # doctor — the clinic's decision) or "reception". Each doctor may set
    # their own over it (``booking_requests.policy_for``).
    "booking_approval",
    "clinic_name", "clinic_name_ar", "clinic_phone",
    "clinic_address", "clinic_address_en", "clinic_tagline",
    "product_name", "product_name_en",
    "program_slogan_ar", "program_slogan_en", "thermal_footer_text",
    "clinic_accent",
    # The child's picture: "round" (blank) or "rounded" corners.
    "avatar_shape",
    # The child's card: design, the mark (whose, colour, strength, where)
    # and the shortcuts — read and checked by `utils/card_look`.
    "card_style", "card_logo", "card_color", "card_opacity", "card_pos", "card_keys",
    # Changes to the books before the month is closed: "summary" (blank) or
    # the "full" book beside the ledger — offered where a hospital's parts
    # are on (`utils/open_month_trail`).
    "open_month_trail",
    # Under this, a partial refund does not wait for a manager. A full refund
    # always does. Zero makes every refund wait, which is how it behaved
    # before there was a line between them.
    "refund_no_approval_under",
    # Up to this share of a line (per cent) the desk gives a discount alone;
    # past it the discount waits for a manager. Blank: every one waits.
    "discount_no_approval_over",
    # What a refund takes off the doctor when the cashier ticked lines:
    # "lines" (blank) — those lines' own share — or "proportional", the
    # bill's share in proportion to the money (`refunds.share_rule`).
    "refund_share_rule",
    # How many days before a contract ends the program starts reminding.
    # Blank is the built-in 30 (`utils/contract_renewal.remind_days`).
    "contract_remind_days",
    # The patient's own account (deposits, money held for a family): blank
    # follows the facility — on for a hospital or a dental clinic — and
    # «on» / «off» is the clinic's own word. `app/utils/patient_credit`.
    "patient_credit_mode",
    # «المهلة» — how many days a bill paid in cash while the family's card was
    # out waits for the new card (blank 30, 0 no waiting). utils/coverage_card.
    "card_wait_days",
    # The deposit the hospital asks a cash patient for on admission, per
    # department — a figure the desk reads on the stay (`patient_credit`).
    "deposit_suggest:emergency", "deposit_suggest:inpatient",
    "deposit_suggest:nicu", "deposit_suggest:icu",
    # Where the clinic is. Needed wherever a stored UTC moment has to be
    # compared with a time a person typed (see app/utils/clock.py).
    "clinic_timezone",
    # Which published guideline the vaccination engine follows. A policy the
    # clinic sets, not a code path: the same product can have two positions —
    # Bexsero's course is the European label's from two months and the CDC's
    # from ten years — and switching recomputes from the doses already on file
    # without re-entering one.
    "vaccine_guideline_profile",
    # NOTE: WhatsApp / CRM settings (crm_mode, wa_*, templates) live in the
    # unified Patient Customer Service hub (messages.occasions). `queue_mode`
    # moved out of there to the clinic tab — it is how the queue is ordered,
    # and a clinic that never sends a message still has a queue.
    # Visit quick-chips (one per line) — common complaints + exam findings.
    "visit_complaint_chips", "visit_exam_chips", "visit_plan_chips",
    # The patient file's chips: other allergies (foods, environment) and long
    # illnesses. The *drug* allergy chips are not here and cannot be — they are
    # derived from the prescription matcher's own families, so that a chip and
    # the check it has to fire cannot drift apart. See app/utils/patient_chips.
    "patient_allergy_chips", "patient_chronic_chips",
    # ETA e-invoicing.
    "eta_mode", "eta_environment", "eta_client_id", "eta_client_secret",
    "eta_tax_number", "eta_activity_code", "eta_company_name",
    "eta_branch_address", "eta_signing_url", "eta_default_tax",
    "eta_vat_rate", "eta_send_gap", "eta_default_item_type", "eta_client_secret2",
    # Which bills accounts sign off before the tax invoice goes out. Empty =
    # none, and empty is the default — see `app.utils.invoice_signoff`.
    "invoice_signoff",
    # AI assistant (provider-agnostic).
    "ai_provider", "ai_api_key", "ai_model", "ai_base_url", "ai_system_prompt",
    # ICD-11 from WHO. The credentials are the clinic's own, registered free
    # at icd.who.int/icdapi — there is no key of ours to embed, and one key
    # shared by every install is one key to be rate-limited for everybody.
    "icd11_client_id", "icd11_client_secret", "icd11_release",
    # Document numbering (F1): patient file + invoice/receipt series.
    "patient_number_scheme", "patient_number_prefix", "patient_number_prefix_fixed",
    "invoice_number_prefix", "invoice_number_scheme", "invoice_number_start",
    # Warehouse documents (W1): yearly (GRN-2026-000001) or continuous series.
    "store_number_scheme",
    # Unified currency (Financial Formatter): every amount renders with it.
    "currency_code",
    # Login security: lock an account after N failed attempts for M minutes.
    "login_max_attempts", "login_lockout_minutes",
    # …and per device, and the shortest password (SECURITY_PLAN أ-٢).
    "login_device_attempts", "login_device_window", "login_device_block",
    "password_min_length",
    # Two-step sign-in and the temporary password (SECURITY_PLAN أ-٤).
    "two_factor_required", "two_factor_deferrals", "temp_password_first_login",
    # The devices signed in (SECURITY_PLAN أ-٥): the idle lock, one device.
    "idle_lock_minutes", "single_login", "login_hours_from", "login_hours_to",
    # «Come back at once if…» on the emergency paper for the family — the
    # hospital's own words; the program writes none (DOCTOR_EASE ط-٦).
    "er_return_signs",
    # «Scan the wristband» — off / optional / required (`utils/band_scan`).
    "band_scan",
]
# The sign-in guards, logged with before/after whenever they change.
SECURITY_KEYS = ("login_max_attempts", "login_lockout_minutes",
                 "login_device_attempts", "login_device_window",
                 "login_device_block", "password_min_length",
                 "two_factor_required", "two_factor_deferrals",
                 "temp_password_first_login", "idle_lock_minutes", "single_login",
                 "login_hours_from", "login_hours_to")

TOGGLE_KEYS = ["show_logo_login", "show_logo_print", "eta_enabled", "ai_enabled",
               # ط-٥: after checkout, the «payment done» screen with the
               # printer instead of the receipt printing by itself. Off.
               "payment_success_screen",
               # The bell's security alerts (SECURITY_PLAN أ-٥ (٤)), on
               # out of the box — a box left unticked writes "0".
               "alert_failed_burst", "alert_device_locked", "alert_new_device",
               "alert_after_hours",
               "ai_patient_context", "ai_anonymize", "ai_discussion",
               "ai_dx_suggest",
               # The assistant's second look at a lab result before release.
               "ai_lab_review",
               # The assistant reads a control's insert into the QC form.
               "ai_lab_insert",
               # The assistant reads the medical and management boards.
               "ai_boards",
               # «Ask the reports»: the question and the builder's words go to
               # the assistant, never a record (REPORTS_PLAN.md ت-٣).
               "ai_reports_ask",
               # Voice dictation in the visit (ب-٥): the browser sends the
               # voice to its own speech service, so it is off until a person
               # who may decide that switches it on.
               "voice_dictation",
               # The search at the top of the side menu (DOCTOR_EASE_PLAN.md
               # ب-٩). On unless the administration switches it off, for the
               # whole clinic — the owner's choice of who decides.
               "nav_find",
               # The clinician has read the jaundice table and accepted it.
               # Until then the calculator answers nothing.
               "jaundice_table_confirmed",
               # Appointments board: visit-type breakdown panel + its parts.
               "board_show_breakdown", "board_breakdown_month",
               "board_breakdown_newold",
               # Workflow policies: doctor privacy + refund manager sign-off
               # + the cashier shift gate (no open shift, no collection).
               "doctors_see_own_only", "refund_approval_required",
               # A discount past what the desk may give waits for a manager
               # (`utils/discount_approval`). Off unless switched on.
               "discount_approval_required", "discount_named_needs_approval",
               # Money taken at the desk for today's booking marks it arrived.
               "arrive_on_payment",
               "require_shift_to_collect",
               # «Pay first» in emergency — a child triaged non-urgent only,
               # never an urgent or untriaged one (`utils/er_pay_first`).
               "er_pay_first",
               # The skin test before an antibiotic injection in emergency —
               # on unless the hospital switches it off (`utils/skin_test`).
               "er_skin_test",
               # Whether the program looks for a newer version when it starts.
               # It only ever *says*; updating stays a decision somebody makes
               # in update.bat. One anonymous request to GitHub carrying no
               # clinic data, and a clinic that would rather not reach the
               # internet at all turns it off here.
               "update_check"]


# The settings a clinic types once and must never have handed back to it.
#
# Every one of these was rendered into the page as `value="…"`. Three of them
# behind `type="password"`, which draws dots and is not a secret: the real
# string sits in the HTML, readable in "view source", in the browser's own
# element inspector, in a page saved to disk, and in any screenshot of the
# source somebody sends for help. The two ETA secrets were not even that —
# they were plain text boxes with the key on screen.
#
# Held here rather than checked one by one at each use, so a fifth secret
# added next year is one line and not a thing somebody has to remember.
SECRET_KEYS = {"ai_api_key", "icd11_client_secret",
               "eta_client_secret", "eta_client_secret2"}


def _installed_now():
    """``{"revision", "short", "source"}`` for the copy that is running."""
    import os

    from app.utils.updates import _root, installed_revision

    revision = installed_revision()
    is_clone = os.path.isdir(os.path.join(_root(), ".git"))
    return {"revision": revision or "",
            "short": (revision or "")[:12],
            "source": "git" if is_clone else ("stamp" if revision else "none")}


def _can_restart():
    from app.utils import restart

    return restart.supported()


def _can_hand_off():
    """Read through the module rather than imported by name, so a test that
    patches `updates.can_hand_off` patches what this reads. Importing the
    function up front would bind the original and the patch would do nothing —
    which is a test that passes while proving the opposite."""
    from app.utils import updates

    return updates.can_hand_off()


def _update_pending():
    """What the last check found, without asking again.

    Reading rather than asking, because this renders on every settings page
    load and a network call there would put GitHub between an admin and their
    own clinic's name.
    """
    try:
        from app.utils.updates import remembered

        return remembered()
    except Exception:  # noqa: BLE001 — a notice never blocks a screen
        return None


def _secret_tail(value, keep=4, floor=12):
    """The last few characters of a saved secret, or ``""``.

    Asked directly: *"ليه ما نسبهوش معروض ومشفر بنقط؟"* — because dots over a
    value are not encryption, they are a rendering instruction, and the real
    string sits in the page underneath them. But the *need* behind the question
    is real: a clinic with two keys, or one that has just pasted a new one,
    wants to know **which** key is saved, and "a key is saved" does not say.

    So: the tail, and nothing else. Four characters cannot be worked back into
    a key — it is what every vendor that issues these shows on its own
    dashboard, for the same reason — and it is enough to tell one key from
    another when somebody is holding both.

    Nothing at all below ``floor``. On a short secret four characters is a
    third of it, and a third of a secret is a different kind of number from a
    thirtieth.
    """
    value = (value or "").strip()
    if len(value) < floor:
        return ""
    return value[-keep:]


def _keep_or_clear_secrets():
    """What to write for each secret, given what the form sent.

    A blank box means **keep what is saved**, not "delete it". The box renders
    empty by design now, so treating blank as a deletion would wipe the AI key
    every time somebody saved the clinic's name from another tab of the same
    form — and the first sign of it would be the assistant quietly refusing to
    answer.

    Which leaves no way to remove one, so there is an explicit way: a tick
    beside the box. Deleting a credential should take an action, not the
    absence of one.
    """
    out = {}
    for key in SECRET_KEYS:
        if request.form.get(f"clear_{key}"):
            out[key] = ""
            continue
        typed = (request.form.get(key) or "").strip()
        out[key] = typed if typed else (Setting.get(key) or "")
    return out


def _logo_dir():
    return upload_dir("clinic")


def _ai_form_config():
    """The AI settings as the form has them right now, over what was saved.

    Both the test and the model list work on the *unsaved* form, because
    pasting a key and finding out whether it works before committing it is the
    order a person actually works in.
    """
    from app.utils.ai import AI_PROVIDERS, get_config

    cfg = get_config()
    provider = (request.form.get("ai_provider") or "").strip()
    if provider not in AI_PROVIDERS:
        return cfg
    meta = AI_PROVIDERS[provider]
    cfg = dict(
        cfg, provider=provider, provider_label=meta["label"],
        local=bool(meta.get("local")),
        model=(request.form.get("ai_model") or "").strip() or meta["default_model"],
        base_url=(request.form.get("ai_base_url") or "").strip() or meta["base_url"],
    )
    # An empty key box means "use the saved one" rather than "no key": the
    # field renders blank on a saved password, and treating that as a deletion
    # would report a working setup as broken.
    typed = (request.form.get("ai_api_key") or "").strip()
    if typed:
        cfg["api_key"] = typed
    return cfg


@settings_bp.route("/update/check", methods=["POST"])
@admin_required
def update_check_now():
    """Ask GitHub whether there is a newer version, now, because somebody asked.

    Reported: *"مبقتش بشوف الإشعار"* — and the reason is that the check ran in
    exactly one place, the launch hook in `app/cli.py`. Once, at start-up, and
    never again. A clinic that leaves the program open all week is told about
    a release the following Monday, and one that was offline at nine o'clock is
    not told at all until the next restart.

    Nothing about *what* is checked changes: the same anonymous GET to GitHub's
    public API, carrying no clinic data of any kind, and the same rule that the
    program only ever **says** — updating stays a decision somebody makes in
    `update.bat`, with a backup in front of it. This only removes "wait until
    you next restart" from the list of things standing between a person and the
    answer.
    """
    from app.utils.updates import (forget, installed_revision,
                                   latest_revision, pending, remember)

    installed = installed_revision()
    if not installed:
        # A copy that cannot say what it is. Saying "up to date" here would be
        # a guess, and a wrong one is how a notice becomes noise.
        return jsonify({"ok": False, "reason": "unknown_version"})

    found = pending()
    remember(found)
    if found:
        return jsonify({"ok": True, "behind": True, "installed": installed,
                        "latest": found["latest"], "notes": found["notes"],
                        # What the vendor wrote, grouped. Empty when they
                        # wrote none — the screen then shows the commit
                        # subjects above, which is a worse answer and a real
                        # one.
                        "release_notes": found.get("release_notes") or []})

    # `pending()` answers None for "up to date" and for "could not reach
    # GitHub" alike — which are different things to tell somebody who just
    # pressed a button and is waiting for an answer.
    if latest_revision() is None:
        # Offline. Whatever notice is stored stays stored — a clinic that has
        # not acted on one yet must not lose it to a blip in the connection.
        return jsonify({"ok": False, "reason": "unreachable",
                        "installed": installed})
    # Confirmed up to date, which is the one case that may clear the bell.
    # Somebody who has just updated presses this to check, and a notice left
    # sitting there afterwards is the program contradicting itself.
    forget()
    return jsonify({"ok": True, "behind": False, "installed": installed})


@settings_bp.route("/ai/models", methods=["POST"])
@admin_required
def ai_models():
    """Which models this key may actually use, asked of the provider.

    The bundled suggestions went stale in the way bundled lists always do: a
    clinic pressed "use the free setup", pasted a fresh key, and got *"this
    model is no longer available to new users"*. The id was right when it was
    written and wrong by the time somebody installed the program.

    Vendors retire models on their own schedule and nobody is going to ship a
    release of this program every time one does — so the list comes from the
    account that will be billed for it.
    """
    from flask import jsonify

    from app.utils.ai import as_json, list_models

    return jsonify(as_json(list_models(_ai_form_config())))


@settings_bp.route("/ai/test", methods=["POST"])
@admin_required
def ai_test():
    """Ask the provider one trivial question and say exactly what came back.

    Tested from the *unsaved* form when the form sends one, so somebody can
    paste a key and find out before committing it to the settings — which is
    the order a person actually works in.

    This is what makes the assistant something another clinic can set up
    alone. Until now they saved and found out whether it worked when a doctor
    pressed "suggest a dose" mid-consultation and nothing happened, with no
    way to tell a wrong key from a wrong model from a blocked firewall.
    """
    from app.utils.ai import test_connection

    tested = _ai_form_config()
    result = test_connection(tested)
    if result.get("ok"):
        flash(t("settings.ai_test_ok").replace("{p}", result["provider"])
              .replace("{m}", result["model"]), "success")
        # It worked — on values that are still only in the form. Without this
        # line somebody tests successfully, never presses save, and then finds
        # the assistant reporting itself "not ready" with no idea why.
        from app.utils.ai import same_as_saved
        if not same_as_saved(tested):
            flash(t("settings.ai_test_unsaved"), "warning")
    else:
        # The sentence, never the provider's own words. A clinic out of
        # credit used to be handed a JSON object quoting a vendor's field
        # names — see :func:`app.utils.ai._http_error`.
        from app.utils.ai import error_sentence

        flash(t("settings.ai_test_failed").replace(
            "{e}", error_sentence(result.get("error"))), "danger")
    return redirect(url_for("settings.index") + "#ai")


@settings_bp.route("/icd11/test", methods=["POST"])
@admin_required
def icd11_test():
    """One token request against WHO, so a mistyped secret costs a second.

    Separate from the import on purpose. The import is a walk of thousands of
    requests and takes minutes; discovering a wrong secret at the end of it is
    how a clinic decides the feature does not work and stops pressing the
    button.
    """
    from app.utils import icd_who

    result = icd_who.test_connection()
    if result.get("ok"):
        flash(t("icd11.test_ok"), "success")
    else:
        flash(_who_error(result.get("error")), "danger")
    return redirect(url_for("settings.index") + "#icd11")


def _who_error(error, walked=None, shape=None):
    """WHO's failure in the clinic's own words where we can name it.

    ``who_bad_credentials`` is the overwhelmingly common one and the only one
    the clinic can fix themselves, so it gets a sentence telling them where to
    re-copy the two strings. Anything else falls back to showing the raw
    reason rather than a reassuring translation of a problem we did not
    anticipate.
    """
    error = str(error or "")
    if error.startswith("who_"):
        named = t("icd11.error_" + error)
        if named != "icd11.error_" + error:      # a translation exists
            # How far the walk actually got, when the failure is one that
            # cannot be told apart without it.
            named = named.replace("{n}",
                                  str(walked if walked is not None else "?"))
            # The field names WHO actually sent, when there are any. Without a
            # way to reach the API from where this is written, this line is
            # how the shape of a response gets reported back.
            if shape:
                named += "  [" + ", ".join(shape) + "]"
            return named
    return t("icd11.test_failed").replace("{e}", error)


@settings_bp.route("/icd11/import", methods=["POST"])
@admin_required
def icd11_import():
    """Fetch the whole of ICD-11 once, then never speak to WHO again.

    Runs in the request rather than in a worker because this program has no
    worker and a clinic imports this exactly once, deliberately, while
    watching. The alternative — a background thread whose failure nobody sees
    — is worse for a one-off action somebody is standing in front of.
    """
    from flask import jsonify

    from app.utils import icd_progress, icd_who

    # The walk already counted — it takes an ``on_progress`` callback and its
    # own docstring says a spinner with no number cannot be told apart from a
    # hang. Nothing was passed, so every number it computed was discarded and
    # the screen sat still for minutes. See app/utils/icd_progress.py.
    icd_progress.start()
    result = icd_who.import_all(on_progress=icd_progress.note)
    icd_progress.finish(result.get("codes"), ok=result.get("ok"))

    if result.get("ok"):
        message, kind = t("icd11.import_ok").replace(
            "{n}", str(result["codes"])), "success"
    else:
        message, kind = _who_error(result.get("error"),
                                   result.get("walked"),
                                   result.get("shape")), "danger"

    # Answered as JSON when the page asked that way. The page has to stay
    # alive to poll for the count, so the button posts in the background
    # instead of navigating; a plain form post still works and still
    # redirects, which is what happens with no JavaScript.
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"ok": bool(result.get("ok")), "message": message,
                        "codes": result.get("codes") or 0})
    flash(message, kind)
    return redirect(url_for("settings.index") + "#icd11")


@settings_bp.route("/icd11/progress")
@admin_required
def icd11_progress():
    """How far the import has got — asked by the page while it runs."""
    from flask import jsonify

    from app.utils import icd_progress

    return jsonify(icd_progress.status())


def _provider_switch_fixups():
    """Fields that must not survive a change of AI provider.

    Reported as "the provider doesn't save — it stays on the first one", and
    the provider was in fact saving perfectly. What did not change was the
    address it talks to: ``ai_base_url`` is a free-text box holding whichever
    provider's endpoint was there first, and :func:`app.utils.ai.get_config`
    prefers a saved value over the selected provider's default. So a clinic
    that set up Claude and later picked Gemini kept posting Gemini's key to
    ``api.anthropic.com`` — the screen said one thing and the program did
    another, which is indistinguishable from the selection being ignored.

    A value is only kept across the switch when it was meant for the new
    provider: either the box was edited in this same submission, or the
    provider is ``custom``, where supplying the URL is the entire point.
    Otherwise it is cleared, and ``get_config`` falls back to the provider's
    own default — which stays right even when that default changes in a later
    release, as a copied-in literal would not.
    """
    from app.utils.ai import AI_PROVIDERS

    new = (request.form.get("ai_provider") or "").strip()
    old = (Setting.get("ai_provider") or "").strip()
    if not new or new == old or new not in AI_PROVIDERS:
        return {}

    out = {}
    for key in ("ai_base_url", "ai_model"):
        if key == "ai_base_url" and new == "custom":
            continue
        posted = (request.form.get(key) or "").strip()
        if posted == (Setting.get(key) or "").strip():
            out[key] = ""       # untouched, so it belongs to the old provider
    return out


# The tabs on the settings screen, as the template names them. A posted tab is
# looked up in this list rather than trusted: it lands in a redirect URL, and a
# name arriving from a form is not somewhere to put unchecked text.
#
# **Two tabs were missing from it.** «إكلينيكي» and «نص الموافقة» were added to
# the screen and never to this list (nor to the template's own copy), so
# ``?tab=consent`` — the link the patient file prints beside the consent
# wording, and the settings doors page's card — opened the clinic tab, and
# saving either one redirected there too. One list now, grouped by the door
# it belongs to (SETTINGS_PLAN إ-٢), and the template draws its buttons from
# it, so a tab cannot be on the screen and missing from the list again.
SETTINGS_TAB_DOORS = (
    ("medical", ("clinical", "consent")),
    ("operational", ("clinic", "logo", "numbering", "board", "phrases",
                     "policies", "eta")),
    ("it", ("ai", "update")),
)
SETTINGS_TABS = [tab for _door, tabs in SETTINGS_TAB_DOORS for tab in tabs]


def _medical_keys():
    """Every setting the medical part of the form writes: the thresholds,
    the consent wording, and the jaundice table's acceptance."""
    keys = [rule["key"] for rule in _clinical.registry()]
    keys += [_consent.setting_key(kind, lang)
             for kind in _consent.kinds_offered() for lang in ("ar", "en")]
    return keys + [_jaundice.CONFIRMED_KEY]


def _save_clinical_and_consent():
    """The thresholds and the consent wording, from the posted form."""
    # The consent wording, one key per kind per language. Not in
    # `TEXT_KEYS` because that list is fixed and this one is the seven
    # consent kinds times two languages — and because blank has to mean
    # *use the default*, not "store an empty consent". Clearing the box is
    # how a clinic puts the program's own wording back.
    # The clinical thresholds. Saved with the same rule the consent
    # wording follows — blank means "use the default", so clearing a box
    # is how somebody puts the program's own number back. Anything that is
    # not a number is dropped rather than stored: a threshold that cannot
    # be parsed would be silently ignored by the rule that reads it, which
    # is the worst of both, so it never gets written in the first place.
    for rule in _clinical.registry():
        raw = (request.form.get(rule["key"]) or "").strip()
        if not raw:
            Setting.set(rule["key"], "")
            continue
        try:
            float(raw.replace(",", "."))
        except ValueError:
            continue
        Setting.set(rule["key"], raw.replace(",", "."))

    for kind in _consent.kinds_offered():
        for lang in ("ar", "en"):
            key = _consent.setting_key(kind, lang)
            Setting.set(key, (request.form.get(key) or "").strip())


def _saved_tab():
    tab = (request.form.get("active_tab") or "").strip()
    return tab if tab in SETTINGS_TABS else "clinic"




def _er_places():
    """The emergency's partitions, counted from the bed setup — ``None`` for
    a clinic without an emergency (hospital parts follow their module)."""
    from app.utils.facility import is_configured, module_enabled

    if not (is_configured() and module_enabled("emergency")):
        return None
    from app.utils import emergency

    # The number is built in the bed setup, a screen of the beds module.
    return {"n": len(emergency.partitions()["rows"]), "door": module_enabled("beds")}

def _discount_people():
    from app.utils import discount_approval

    return discount_approval.people()


@settings_bp.route("/", methods=["GET", "POST"])
@admin_required
def index():
    if request.method == "POST":
        # Worked out before anything is written, because it compares what was
        # posted against what is still saved.
        overrides = _provider_switch_fixups()
        # The full book is a hospital's choice: a clinic that is not offered
        # it keeps the review, whatever the form says (`open_month_trail`).
        from app.utils import open_month_trail

        if (request.form.get("open_month_trail") or "") not in ("", "full") or (
                request.form.get("open_month_trail") == "full"
                and not open_month_trail.offered()):
            overrides["open_month_trail"] = open_month_trail.mode() if open_month_trail.mode() == "full" else ""
        # A blank secret box means "keep it", so it cannot be folded into the
        # plain text loop below — that one writes whatever was posted.
        overrides.update(_keep_or_clear_secrets())
        security_before = {k: Setting.get(k, "") or "" for k in SECURITY_KEYS}
        for key in TEXT_KEYS:
            if key in overrides:
                Setting.set(key, overrides[key])
                continue
            Setting.set(key, (request.form.get(key) or "").strip())
        # The sign-in locks and the password length, written down with what
        # they were (SECURITY_PLAN أ-٢): turning a lock off is a decision
        # somebody should be able to find later.
        security_after = {k: Setting.get(k, "") or "" for k in SECURITY_KEYS}
        if security_after != security_before:
            from app.utils.access_audit import describe

            ActivityLog.record(
                "settings.security", user_id=current_user.id, entity="setting",
                detail=describe(security_before, security_after)[:1000],
                ip_address=client_ip())
        # The thresholds and the consent wording — the medical door's part
        # of this form, saved the same way from `settings.medical`.
        _save_clinical_and_consent()

        for key in TOGGLE_KEYS:
            Setting.set(key, "1" if request.form.get(key) else "0")

        # Who says «موافق» on a discount — written whenever the box list was
        # on the form, so unticking everyone hands it back to the admins.
        if request.form.get("discount_approvers__present"):
            from app.models import User as _U

            picked = {int(x) for x in request.form.getlist("discount_approvers") if x.isdigit()}
            real = {u.id for u in _U.query.filter(_U.id.in_(picked or {0}),
                                                  _U.is_active.is_(True))}
            Setting.set("discount_approvers", ",".join(str(i) for i in sorted(real)))
        # «ترتيب الكشف» — written only when the form says one of the two, so
        # a save from anywhere that does not carry it leaves it alone.
        if request.form.get("queue_mode") in ("number", "time"):
            Setting.set("queue_mode", request.form["queue_mode"])

        # Which details the clinic counts as basic. **Written whenever the
        # form carries the marker**, not only when something is ticked: a
        # clinic that unticks the last box is saying «ask for none», and a
        # save that skipped an empty answer would quietly hand the default
        # back and go on nagging about files the clinic had decided were fine.
        if request.form.get(_basics.SETTING + "__present"):
            chosen = request.form.getlist(_basics.SETTING)
            Setting.set(_basics.SETTING,
                        ",".join(k for k in _basics.ORDER if k in chosen))
            # One service on a quick registration, then the missing details
            # in a window before the next — off until the clinic says so.
            Setting.set(_basics.POLICY_SETTING,
                        "1" if request.form.get(_basics.POLICY_SETTING) else "0")

        # Who accepted the bilirubin table, and when. A tick in a box is not a
        # sign-off: the gate exists because a person took responsibility for a
        # hand-transcribed clinical table, and "somebody ticked it" names
        # nobody. Withdrawing the acceptance clears the name with it.
        _jaundice.note_approval(
            bool(request.form.get(_jaundice.CONFIRMED_KEY)), current_user)

        # Logo upload.
        file = request.files.get("logo")
        if file and file.filename:
            ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
            if ext in ALLOWED_LOGO:
                name = f"{uuid.uuid4().hex}.{ext}"
                os.makedirs(_logo_dir(), exist_ok=True)
                file.save(os.path.join(_logo_dir(), secure_filename(name)))
                _remove_logo_file(Setting.get("clinic_logo"))
                Setting.set("clinic_logo", name)
            else:
                flash(t("settings.bad_logo"), "warning")

        # Program (PediaPro) logo upload — the software's own brand mark.
        pfile = request.files.get("program_logo")
        if pfile and pfile.filename:
            ext = pfile.filename.rsplit(".", 1)[-1].lower() if "." in pfile.filename else ""
            if ext in ALLOWED_LOGO:
                name = f"{uuid.uuid4().hex}.{ext}"
                os.makedirs(_logo_dir(), exist_ok=True)
                pfile.save(os.path.join(_logo_dir(), secure_filename(name)))
                _remove_logo_file(Setting.get("program_logo"))
                Setting.set("program_logo", name)
            else:
                flash(t("settings.bad_logo"), "warning")

        # ط-١ — the black-and-white logo for the thermal receipt.
        tfile = request.files.get("thermal_logo")
        if tfile and tfile.filename:
            ext = tfile.filename.rsplit(".", 1)[-1].lower() if "." in tfile.filename else ""
            if ext in ALLOWED_LOGO:
                name = f"{uuid.uuid4().hex}.{ext}"
                os.makedirs(_logo_dir(), exist_ok=True)
                tfile.save(os.path.join(_logo_dir(), secure_filename(name)))
                _remove_logo_file(Setting.get("thermal_logo"))
                Setting.set("thermal_logo", name)
            else:
                flash(t("settings.bad_logo"), "warning")

        ActivityLog.record("settings.update", user_id=current_user.id,
                           entity="settings", ip_address=client_ip())
        db.session.commit()
        flash(t("settings.saved"), "success")
        # Come back to the tab that was being edited. Every tab on this screen
        # posts the *same* form, so saving the tax settings used to answer by
        # redrawing the clinic-name tab — the person saving had to find their
        # way back to where they were, on every save. The hash is never sent
        # to a server, so the tab rides along as a field instead.
        return redirect(url_for("settings.index", _anchor=_saved_tab()))

    from app.utils.ai import AI_PROVIDERS, free_providers, trial_defaults
    from app.utils import patient_chips, phrases

    from app.utils.clock import COMMON_ZONES, DEFAULT_TZ, valid_zone
    from app.utils.icd import coverage as icd_coverage
    from app.utils.money import CURRENCIES

    from app.models import VaccineScheduleTemplate
    from app.utils.vaccines import guideline_profile

    values = {row.key: row.value for row in Setting.query.all()}
    # Which secrets exist, and just enough of each to recognise it.
    saved_secrets = {k: _secret_tail(values.get(k)) for k in SECRET_KEYS
                     if (values.get(k) or "").strip()}
    for key in SECRET_KEYS:
        values[key] = ""
    from app.utils import numbering, open_month_trail

    return render_template(
        "settings/index.html", values=values, ai_providers=AI_PROVIDERS,
        # «مين يقول موافق على الخصم» — everyone who could be named.
        discount_people=_discount_people(),
        tab_doors=SETTINGS_TAB_DOORS, tab_ids=SETTINGS_TABS,
        # The full book of changes before closing: a hospital's choice.
        trail_offered=open_month_trail.offered(),
        # How many places the emergency has for a session (its partitions),
        # or None where there is no emergency to speak of.
        er_places=_er_places(),
        saved_secrets=saved_secrets,
        # The file number's letters: what the clinic's name asks for, what is
        # actually in force, and every series that already exists in the
        # files on record. Read-only — this screen does not settle anything;
        # issuing a number does.
        number_prefix_suggested=numbering.suggest(),
        number_prefix_now=numbering.prefix_for(
            values.get("patient_number_scheme") or numbering.DEFAULT_SCHEME),
        number_series=numbering.series(),
        # What this copy is, and how it knows. A clone can answer for itself;
        # a downloaded copy reads the stamp `update.bat` wrote.
        installed_revision=_installed_now(),
        # The consent wording: what this program says, and what the clinic
        # wrote instead. Both, so the screen can show the default underneath
        # the box a clinic has overridden and clearing it can put it back.
        # Every clinical threshold with what is in force, its default, where
        # the default came from, and whether the current value is weaker than
        # it. See app/utils/clinical_rules.py.
        clinical_rules=_clinical.for_screen(),
        # Shown in full on the settings screen, because the box in front of it
        # asks a clinician to accept these numbers and nobody can accept a
        # table they cannot see.
        jaundice_table=_jaundice.table(),
        # Who signed the table off, so the screen can say so rather than
        # showing a ticked box that names nobody.
        jaundice_approval=_jaundice.approval(),
        offers_newborn=_facility.offers("newborn_care"),
        consent_types=_consent.kinds_offered(),
        consent_defaults={kind: {lang: _consent.default_statement(kind, lang)
                                 for lang in ("ar", "en")}
                          for kind in _CONSENT_TYPES},
        consent_own={kind: {lang: _consent.clinic_statement(kind, lang)
                            for lang in ("ar", "en")}
                     for kind in _CONSENT_TYPES},
        update_pending=_update_pending(),
        # The «basic details» card: the whole vocabulary to draw, and what
        # this clinic has actually asked for.
        basics_fields=_basics.ORDER,
        basics_setting=_basics.SETTING,
        basics_required=_basics.required(),
        basics_policy=_basics.policy_on(),
        basics_policy_setting=_basics.POLICY_SETTING,
        # Whether this copy can start the external updater at all: Windows,
        # and the hand-off script actually on disk. Without it the template's
        # `{% if can_hand_off %}` is an undefined name — falsy, silent, and
        # the button simply never appears on the machines that can use it.
        can_hand_off=_can_hand_off(),
        # «أعد تشغيل السيرفر»: only where serve.bat starts it again.
        can_restart=_can_restart(),
        # Handed over rather than written into the template, so adding a
        # reference is one edit and not two — a picker that has drifted from
        # the list the engine reads offers a clinic a policy it will not get.
        guideline_profiles=VaccineScheduleTemplate.GUIDELINE_PROFILES,
        guideline_current=guideline_profile(),
        free_ai=free_providers(), trial_ai=trial_defaults(),
        # How many codes each classification actually holds, so the screen can
        # say "not loaded" rather than let a doctor's empty search say it.
        icd_coverage=icd_coverage(),
        currencies=CURRENCIES, zones=COMMON_ZONES, default_tz=DEFAULT_TZ,
        # A zone the machine cannot resolve is the Windows-without-tzdata
        # case, and it has to be visible: silently falling back would put the
        # wrong-by-three-hours numbers back on the screen.
        zone_broken=not valid_zone(values.get("clinic_timezone") or DEFAULT_TZ),
        # The *clinic's* list, not the signed-in doctor's. This screen used to
        # call the doctor-aware reader, so an admin with phrases of their own
        # was shown them under a heading that said "the clinic's" — and saving
        # wrote them over it.
        complaint_chips=phrases.clinic_phrases("complaint"),
        exam_chips=phrases.clinic_phrases("exam"),
        plan_chips=phrases.clinic_phrases("plan"),
        # `editable`, never `chips`: this screen saves back what it renders,
        # and the drug allergy chips are derived from the matcher rather than
        # stored. Handing them to an editor would freeze a copy of them.
        allergy_chips=patient_chips.editable("allergy"),
        chronic_chips=patient_chips.editable("chronic"),
        drug_allergy_chips=patient_chips.drug_allergy_chips(),
    )


@settings_bp.route("/setup", methods=["GET", "POST"])
@owner_required
def setup():
    """First-run wizard (and later editor) for the facility profile — three
    separate layers: administrative type, capabilities (services & specialties)
    and the software modules they switch on. Optionally seeds demo data."""
    from app.utils.facility import (
        BASE_MODULES, CAPABILITY_GROUPS, CAPABILITY_MODULES,
        DEFAULT_FACILITY_TYPE, FACILITY_TYPES, TEMPLATES, TOGGLEABLE_MODULES,
        apply_facility, capabilities, default_caps_for, facility_type,
        is_configured, module_enabled,
    )

    if request.method == "POST":
        type_key = (request.form.get("facility_type") or "").strip()
        if type_key not in FACILITY_TYPES:
            type_key = DEFAULT_FACILITY_TYPE
        name = (request.form.get("facility_name") or "").strip()
        caps = request.form.getlist("capabilities")
        modules = request.form.getlist("modules")
        apply_facility(type_key, name, caps, modules)
        # The ticked services/specialties bring their base coded services with
        # them (idempotent — re-running the wizard only adds what's new).
        from app.utils.services import seed_services_for_caps
        n_services = seed_services_for_caps(caps)
        ActivityLog.record("settings.facility_setup", user_id=current_user.id,
                           entity="settings", detail=type_key, ip_address=client_ip())
        db.session.commit()
        if n_services:
            flash(t("wizard.services_seeded").replace("{n}", str(n_services)), "info")

        if request.form.get("seed_demo"):
            from app.utils.demo import seed_demo
            if not seed_demo().get("skipped"):
                db.session.commit()
                flash(t("wizard.seeded"), "success")

        flash(t("wizard.saved"), "success")
        return redirect(url_for("main.dashboard"))

    configured = is_configured()
    current_type = facility_type()
    if configured:
        current_caps = set(capabilities())
        current_modules = {m for m in TOGGLEABLE_MODULES if module_enabled(m)}
    else:
        current_caps = set(default_caps_for(current_type))
        from app.utils.facility import derive_modules
        current_modules = set(derive_modules(current_caps))
    # Client-side maps so the UI can auto-tick capabilities/modules.
    type_caps = {k: FACILITY_TYPES[k]["caps"] for k in FACILITY_TYPES}
    cap_modules = {c: sorted(m) for c, m in CAPABILITY_MODULES.items()}
    template_data = {k: {"type": v["type"], "caps": v["caps"]}
                     for k, v in TEMPLATES.items()}
    return render_template(
        "settings/setup.html", facility_types=FACILITY_TYPES,
        capability_groups=CAPABILITY_GROUPS, toggleable=TOGGLEABLE_MODULES,
        templates=TEMPLATES, current_type=current_type,
        current_caps=current_caps, current_modules=current_modules,
        type_caps=type_caps, cap_modules=cap_modules, base_modules=BASE_MODULES,
        template_data=template_data, configured=configured,
    )


@settings_bp.route("/visit-types", methods=["GET", "POST"])
@admin_required
def visit_types():
    """Manage the editable visit-type catalogue (كشف / متابعة / تطعيم / …)."""
    from app.models import VISIT_TYPE_COLORS, VisitType
    from app.utils.visit_types import ensure_seeded
    import re

    ensure_seeded()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add":
            key = re.sub(r"[^a-z0-9_]", "", (request.form.get("key") or "").strip().lower())
            if not key:
                flash(t("visit_types.bad_key"), "danger")
            elif VisitType.query.filter_by(key=key).first():
                flash(t("visit_types.dup_key"), "warning")
            else:
                last = db.session.query(db.func.max(VisitType.sort_order)).scalar() or 0
                color = request.form.get("color") or "blue"
                db.session.add(VisitType(
                    key=key, name_ar=(request.form.get("name_ar") or "").strip() or None,
                    name_en=(request.form.get("name_en") or "").strip() or None,
                    minutes=request.form.get("minutes", type=int) or 15,
                    color=color if color in VISIT_TYPE_COLORS else "blue",
                    sort_order=last + 1, is_active=True, is_system=False))
                ActivityLog.record("settings.visit_type_add", user_id=current_user.id,
                                   entity="visit_type", detail=key, ip_address=client_ip())
                db.session.commit()
                flash(t("visit_types.added"), "success")
        elif action == "edit":
            vt = db.session.get(VisitType, request.form.get("id", type=int))
            if vt is not None:
                vt.name_ar = (request.form.get("name_ar") or "").strip() or None
                vt.name_en = (request.form.get("name_en") or "").strip() or None
                vt.minutes = request.form.get("minutes", type=int) or vt.minutes
                color = request.form.get("color") or vt.color
                vt.color = color if color in VISIT_TYPE_COLORS else vt.color
                vt.is_active = bool(request.form.get("is_active"))
                db.session.commit()
                flash(t("visit_types.saved"), "success")
        elif action == "delete":
            vt = db.session.get(VisitType, request.form.get("id", type=int))
            if vt is None or vt.is_system:
                flash(t("visit_types.cant_delete"), "warning")
            else:
                db.session.delete(vt)
                db.session.commit()
                flash(t("visit_types.deleted"), "info")
        return redirect(url_for("settings.visit_types"))

    types = VisitType.query.order_by(VisitType.sort_order, VisitType.id).all()
    return render_template("settings/visit_types.html", types=types,
                           colors=VISIT_TYPE_COLORS)


@settings_bp.route("/abbreviations", methods=["GET", "POST"])
@medical_settings_required
def abbreviations():
    """قايمتي الاختصارات، والمخالفات اللي اتلاقت — `IMT.04`.

    **والتلاتة على شاشة واحدة عن قصد.** دليل ٤ بيطلب إن المخالفات
    **تترصد**، والقايمة اللي بتتكتب في مكان والمخالفات اللي بتتقرا في
    مكان تاني بتخلّي اللي بيكتب القايمة ما يشوفش أثرها.
    """
    from app.models import ABBREV_KINDS, Abbreviation
    from app.utils import abbreviations as ab

    if request.method == "POST":
        action = (request.form.get("action") or "").strip()
        if action == "add":
            text = (request.form.get("text") or "").strip()[:40]
            kind = (request.form.get("kind") or "").strip()
            if not text or kind not in ABBREV_KINDS:
                flash(t("abbrev.not_saved"), "error")
            elif Abbreviation.query.filter_by(text=text).first():
                # نفس الرمز مرتين معناه حُكمين متضاربين على حاجة واحدة.
                flash(t("abbrev.already_there"), "error")
            else:
                db.session.add(Abbreviation(
                    text=text, kind=kind,
                    means=(request.form.get("means") or "").strip()[:120]
                    or None,
                    note=(request.form.get("note") or "").strip()[:200]
                    or None))
                db.session.commit()
                flash(t("abbrev.saved"), "success")
        elif action == "toggle":
            row = db.session.get(Abbreviation,
                                 request.form.get("id", type=int))
            if row is not None:
                # **إيقاف مش مسح**: التاريخ يفضل مقروء، والمخالفات
                # القديمة تفضل مفهومة.
                row.is_active = not row.is_active
                db.session.commit()
                flash(t("abbrev.saved"), "success")
        ActivityLog.record("settings.abbreviations", user_id=current_user.id,
                           entity="abbreviation", detail=action,
                           ip_address=client_ip())
        db.session.commit()
        return redirect(url_for("settings.abbreviations"))

    return render_template(
        "settings/abbreviations.html",
        kinds=ABBREV_KINDS,
        rows=Abbreviation.query.order_by(Abbreviation.kind,
                                         Abbreviation.text).all(),
        violations=ab.violations(limit=50),
        scanned=ab.SCANNED)


@settings_bp.route("/risks", methods=["GET", "POST"])
@medical_settings_required
def risks():
    """Which risks this place looks for, on what timeframe, with which tool.

    **The whole of the policy the program is allowed to hold**, and nothing
    clinical is in it. ICD.10 (ب) / ICD.11 (ب) / ICD.12 put the tool and its
    contents to the hospital in as many words, so the program keeps the name
    the hospital gave and the frequency it stated, and computes nothing from
    either. See `utils/risks`.

    **Admin, not a doctor.** This is configuration — which risks the place's
    own policy covers — and not a decision about a child. Recording the
    assessment itself is the ward's, at the bedside, with no capability at all.
    """
    from app.models.risk_assessment import RISK_KINDS, STANDARDS
    from app.utils import risks as risk_rules

    from app.utils import blood as blood_rules

    if request.method == "POST":
        for kind in RISK_KINDS:
            risk_rules.save_policy(
                kind,
                on=bool(request.form.get(f"on_{kind}")),
                hours=request.form.get(f"hours_{kind}"),
                tool=request.form.get(f"tool_{kind}"))
        # **The setting that had no screen at all.** `blood_watch_minutes` was
        # read by `utils/blood` and could only be set by editing the database
        # — a policy the hospital is asked for that the hospital cannot state.
        # It lives here because it is the same kind of answer as the risk
        # frequencies beside it: how often this place looks at a patient.
        try:
            minutes = int((request.form.get("blood_watch_minutes")
                           or "").strip())
        except (TypeError, ValueError):
            minutes = 0
        Setting.set(blood_rules.INTERVAL_SETTING,
                    str(minutes) if minutes > 0 else "")
        # ونفس الحكاية للتقييد — CSS.12 (و). اتحطّت جنبها لأنها نفس نوع
        # الإجابة: كل قد إيه المكان ده بيبصّ على مريض.
        from app.utils import restraint as tied

        try:
            tied_minutes = int((request.form.get("restraint_watch_minutes")
                                or "").strip())
        except (TypeError, ValueError):
            tied_minutes = 0
        Setting.set(tied.INTERVAL_SETTING,
                    str(tied_minutes) if tied_minutes > 0 else "")
        # وتالت واحدة: SAS.17 — «مراقبة فسيولوجية بانتظام» أثناء التخدير
        # والتسكين. تلاتتهم نفس السؤال، فبيتكتبوا في نفس الشاشة.
        from app.utils import sedation as sed_rules

        try:
            sed_minutes = int((request.form.get("sedation_watch_minutes")
                               or "").strip())
        except (TypeError, ValueError):
            sed_minutes = 0
        Setting.set(sed_rules.INTERVAL_SETTING,
                    str(sed_minutes) if sed_minutes > 0 else "")
        # ودي مهلة كتابة مش فترة مراقبة — `ICD.18` دليل ٤. جنبهم لأن
        # نفس الشكل: رقم المستشفى بتقوله والبرنامج بيقيس عليه.
        from app.utils import verbal_order as vo_rules

        try:
            vo_minutes = int((request.form.get("verbal_order_minutes")
                              or "").strip())
        except (TypeError, ValueError):
            vo_minutes = 0
        Setting.set(vo_rules.TIMEFRAME_SETTING,
                    str(vo_minutes) if vo_minutes > 0 else "")
        # وخامسة: مهلة الرد على الاستشارة — `ACT.10` (د).
        from app.utils import opinions as op_rules

        try:
            op_minutes = int((request.form.get("consultation_minutes")
                              or "").strip())
        except (TypeError, ValueError):
            op_minutes = 0
        Setting.set(op_rules.TIMEFRAME_SETTING,
                    str(op_minutes) if op_minutes > 0 else "")
        # وسادسة، نص مش رقم: معايير الخروج من الإفاقة — `SAS.20` (ح).
        Setting.set(sed_rules.CRITERIA_SETTING,
                    (request.form.get("recovery_criteria") or "").strip()[:500])
        # وسابعة: فرز السقوط في العيادة — `ICD.10` (د) ودليل ٤. معايير
        # المستشفى بكلامها، سطر لكل معيار، ومقفول لحد ما يتشغّل.
        from app.utils import fall_screen

        fall_screen.save_policy(bool(request.form.get("fall_outpatient")),
                                request.form.get("fall_outpatient_criteria"),
                                request.form.get("fall_outpatient_measures"))
        ActivityLog.record("settings.risks", user_id=current_user.id,
                           entity="setting", detail="risk policy",
                           ip_address=client_ip())
        db.session.commit()
        flash(t("risks.policy_saved"), "success")
        return redirect(url_for("settings.risks"))

    enabled = risk_rules.enabled_kinds()

    def _restraint_minutes():
        from app.utils import restraint as tied

        return tied.interval_minutes()

    def _sedation_minutes():
        from app.utils import sedation as sed_rules

        return sed_rules.interval_minutes()

    def _verbal_minutes():
        from app.utils import verbal_order as vo_rules

        return vo_rules.timeframe_minutes()

    def _consultation_minutes():
        from app.utils import opinions as op_rules

        return op_rules.timeframe_minutes()

    def _recovery_criteria():
        from app.utils import sedation as sed_rules

        return sed_rules.criteria()

    def _fall_outpatient():
        from app.utils import fall_screen

        return {"on": fall_screen._get(fall_screen.ON_SETTING) == "1",
                "criteria": "\n".join(fall_screen.criteria()),
                "measures": fall_screen.measures()}

    return render_template(
        "settings/risks.html", kinds=RISK_KINDS, standards=STANDARDS,
        blood_watch_minutes=blood_rules.interval_minutes() or "",
        restraint_watch_minutes=_restraint_minutes() or "",
        sedation_watch_minutes=_sedation_minutes() or "",
        verbal_order_minutes=_verbal_minutes() or "",
        consultation_minutes=_consultation_minutes() or "",
        recovery_criteria=_recovery_criteria() or "",
        fall_outpatient=_fall_outpatient(),
        policy={k: {"on": k in enabled,
                    "hours": risk_rules.interval_hours(k) or "",
                    "tool": risk_rules.tool_name(k)} for k in RISK_KINDS})


def _device_matches(dev, needle, lang):
    """Name in either language, plus the maker, model and serial — a device is
    usually looked for by the label on its side, not by what we called it."""
    if not needle:
        return True
    haystack = " ".join(filter(None, [
        dev.name, dev.name_en, dev.manufacturer, dev.model, dev.serial_number,
        dev.display_name(lang)])).lower()
    return all(word in haystack for word in needle.lower().split())


@settings_bp.route("/devices", methods=["GET", "POST"])
@admin_required
def devices():
    """Manage the medical-device registry (Spirometry / ECG / Echo / …)."""
    from app.models import (CONNECTION_TYPES, DEVICE_TYPES, IMPORT_MODES,
                            MedicalDevice)

    def _date(name):
        raw = (request.form.get(name) or "").strip()
        if not raw:
            return None
        from datetime import datetime as _dt
        try:
            return _dt.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            return None

    if request.method == "POST":
        action = request.form.get("action")
        if action == "delete":
            dev = db.session.get(MedicalDevice, request.form.get("id", type=int))
            if dev is not None:
                if dev.services:
                    dev.is_active = False  # keep history, just deactivate
                    flash(t("devices.deactivated"), "info")
                else:
                    db.session.delete(dev)
                    flash(t("devices.deleted"), "info")
                db.session.commit()
            return redirect(url_for("settings.devices"))

        dev = (db.session.get(MedicalDevice, request.form.get("id", type=int))
               if action == "edit" else MedicalDevice())
        name = (request.form.get("name") or "").strip()
        if not name:
            flash(t("common.required") + ": " + t("devices.name"), "danger")
            return redirect(url_for("settings.devices"))
        dev.name = name
        dev.name_en = (request.form.get("name_en") or "").strip() or None
        dev.manufacturer = (request.form.get("manufacturer") or "").strip() or None
        dev.model = (request.form.get("model") or "").strip() or None
        dtype = (request.form.get("device_type") or "other").strip()
        dev.device_type = dtype if dtype in DEVICE_TYPES else "other"
        conn = (request.form.get("connection_type") or "manual").strip()
        dev.connection_type = conn if conn in CONNECTION_TYPES else "manual"
        imode = (request.form.get("import_mode") or "manual").strip()
        dev.import_mode = imode if imode in IMPORT_MODES else "manual"
        dev.software = (request.form.get("software") or "").strip() or None
        dev.serial_number = (request.form.get("serial_number") or "").strip() or None
        dev.purchase_date = _date("purchase_date")
        dev.warranty_until = _date("warranty_until")
        dev.is_active = bool(request.form.get("is_active")) if action == "edit" else True
        if action != "edit":
            db.session.add(dev)
        ActivityLog.record(f"settings.device_{action or 'add'}", user_id=current_user.id,
                           entity="medical_device", detail=name, ip_address=client_ip())
        db.session.commit()
        # A device with no fields cannot have a study recorded on it, so a new
        # one arrives with the ones its type normally captures. Only ever fills
        # an empty device, so editing one never resurrects deleted fields.
        from app.utils.device_templates import seed_device_measurements

        if seed_device_measurements(dev):
            flash(t("devices.template_seeded"), "info")
        flash(t("devices.saved"), "success")
        return redirect(url_for("settings.devices"))

    every = (MedicalDevice.query
             .order_by(MedicalDevice.device_type, MedicalDevice.name).all())
    lang = getattr(g, "lang", "ar")
    q = (request.args.get("q") or "").strip()
    f_type = (request.args.get("type") or "").strip()
    f_conn = (request.args.get("conn") or "").strip()
    f_status = (request.args.get("status") or "").strip()

    rows = [d for d in every if _device_matches(d, q, lang)]
    if f_type:
        rows = [d for d in rows if d.device_type == f_type]
    if f_conn:
        rows = [d for d in rows if d.connection_type == f_conn]
    if f_status == "active":
        rows = [d for d in rows if d.is_active]
    elif f_status == "inactive":
        rows = [d for d in rows if not d.is_active]

    return render_template(
        "settings/devices.html", devices=every, rows=rows,
        q=q, f_type=f_type, f_conn=f_conn, f_status=f_status,
        device_types=DEVICE_TYPES, connection_types=CONNECTION_TYPES,
        import_modes=IMPORT_MODES)


@settings_bp.route("/devices/<int:device_id>/measurements", methods=["GET", "POST"])
@admin_required
def device_measurements(device_id):
    """Define the measurement fields a device's report captures (its template):
    name, unit and a normal range per field, so manual results can be flagged."""
    from app.models import DeviceMeasurement, MedicalDevice

    device = db.get_or_404(MedicalDevice, device_id)

    if request.method == "POST":
        action = request.form.get("action")
        if action == "add_missing":
            # «أضف الخانات الناقصة»: the catalogue's fields this device lacks
            # (the echo's shunt fields, ق-٢), nothing it has is touched.
            from app.utils.device_templates import add_missing
            n = add_missing(device)
            db.session.commit()
            ActivityLog.record("device.fields_added", user_id=current_user.id,
                               entity="medical_device", entity_id=device.id,
                               detail=str(n), ip_address=client_ip())
            db.session.commit()
            flash(t("measure.added_missing", n=n), "success")
            return redirect(url_for("settings.device_measurements", device_id=device.id))
        if action == "delete":
            m = db.session.get(DeviceMeasurement, request.form.get("id", type=int))
            if m is not None and m.device_id == device.id:
                db.session.delete(m)
                db.session.commit()
                flash(t("measure.deleted"), "info")
            return redirect(url_for("settings.device_measurements", device_id=device.id))

        def _num(name):
            raw = (request.form.get(name) or "").strip()
            try:
                return float(raw) if raw != "" else None
            except ValueError:
                return None

        name = (request.form.get("name") or "").strip()
        if not name:
            flash(t("common.required") + ": " + t("measure.name"), "danger")
            return redirect(url_for("settings.device_measurements", device_id=device.id))
        m = (db.session.get(DeviceMeasurement, request.form.get("id", type=int))
             if action == "edit" else DeviceMeasurement(device_id=device.id))
        m.name = name
        m.name_en = (request.form.get("name_en") or "").strip() or None
        m.unit = (request.form.get("unit") or "").strip() or None
        m.normal_low = _num("normal_low")
        m.normal_high = _num("normal_high")
        m.sort_order = request.form.get("sort_order", type=int) or 0
        if action != "edit":
            db.session.add(m)
        db.session.commit()
        flash(t("measure.saved"), "success")
        return redirect(url_for("settings.device_measurements", device_id=device.id))

    from app.utils.device_templates import missing_for
    return render_template("settings/device_measurements.html", device=device,
                           missing=missing_for(device))


@settings_bp.route("/data")
@admin_required
def data_tools():
    from app.models import Invoice, Patient
    from app.utils.backups import list_backups

    from app.utils import demo_trace

    from app.utils import demo_sections

    plan = demo_trace.manifest()
    stats = {
        "patients": Patient.query.count(),
        "invoices": Invoice.query.count(),
        "seeded": Setting.get("demo_seeded") == "1",
        # الأقسام المفتوحة اللي لسه مالهاش بيانات تجريبية — والزرار بيحمّل
        # لها هي بس.
        "demo_missing": demo_sections.missing(),
        # كام صف تجريبي لسه موجود — والزرار بيبان بيهم.
        "demo_rows": sum(len(ids) for ids in plan.values()),
        # متحمّلة قبل الكشف — ليها شاشة تدوّر عليها وتعرضها قبل المسح.
        "old_demo": Setting.get("demo_seeded") == "1" and not plan,
    }
    bset = {
        "enabled": Setting.get("backup_auto_enabled", "1") != "0",
        "hour": Setting.get("backup_hour", "2"),
        "keep": Setting.get("backup_keep", "14"),
        "every": Setting.get("backup_every_days", "1"),
        "include_files": Setting.get("backup_include_files", "1") != "0",
    }
    from app.utils.backups import backup_password
    # Whether a passphrase is set — never the passphrase itself. A screen that
    # prints it back has undone the point of keeping it out of the database.
    bset["encrypted"] = bool(backup_password())
    # Each kind carries its own rhythm and its own count. A shared quota would
    # let the nightly database snapshots push the weekly full archives off the
    # end — a fortnight of databases and not one copy of the photographs.
    bset["full_every"] = Setting.get("backup_full_every_days", "7")
    bset["full_keep"] = Setting.get("backup_full_keep", "4")
    # The number the split makes necessary: a clinic taking only the quick
    # snapshot can believe it is covered for months, and find out on the day
    # the disk dies that every photograph is gone.
    from app.utils.backups import full_backup_age_days, full_backup_overdue
    bset["full_age"] = full_backup_age_days()
    bset["full_overdue"] = full_backup_overdue(bset["full_age"],
                                               bset["full_every"])
    # SECURITY_PLAN أ-١ — the day and week layers, the copy carried off the
    # machine, and the monthly restore test.
    from app.utils import backups as _bk
    bset.update(_bk.retention_settings())
    bset["plan"] = _bk.retention_plan(bset["keep"], bset["full_keep"],
                                      bset["daily_days"], bset["weekly_weeks"])
    bset["offsite_dir"] = _bk.offsite_dir() or ""
    bset["offsite"] = _bk.offsite_status()
    bset["offsite_overdue"] = _bk.offsite_overdue()
    bset["drill"] = _bk.drill_status()
    bset["drill_alarm"] = _bk.drill_alarm()
    from app.utils.export import datasets_for, parse_date
    start = parse_date(request.args.get("from"))
    end = parse_date(request.args.get("to"))
    return render_template("settings/data.html", stats=stats,
                           backups=list_backups(), bset=bset,
                           exports=datasets_for(start, end),
                           ex_from=request.args.get("from", ""),
                           ex_to=request.args.get("to", ""))


@settings_bp.route("/data/money-check", methods=["GET", "POST"])
@admin_required
def money_check():
    """Every stored amount to the piastre, and the books balanced
    (MONEY_SAFETY_PLAN.md ف-٤, `utils/money_check`).

    Read on GET. «Round to the piastre» (POST) takes a backup, writes each
    change with an activity line naming the row and the figures before and
    after, compares the totals, and takes a second backup.

    A family or a member of staff whose account is below zero is **listed,
    never changed**: «فى ناس زي العاملين ممكن ياخدو خدمة وتفضل بالسالب لغاية
    ما يتسوى الحساب» — that is a debt waiting to be settled, not an error.
    """
    from app.utils import money_check as check

    result = None
    if request.method == "POST":
        result = check.fix(user=current_user, ip_address=client_ip())
        if result["changed"]:
            flash(t("money_check.fixed", n=len(result["changed"])),
                  "success" if result["totals_match"] else "danger")
        else:
            flash(t("money_check.nothing_to_fix"), "info")
    report = check.scan()
    from app.models import Patient

    owing = {p.id: p for p in Patient.query.filter(
        Patient.id.in_(report["negative"] or [0])).all()}
    return render_template("settings/money_check.html", report=report,
                           result=result, owing=owing)


@settings_bp.route("/data/export/<kind>")
@admin_required
def data_export(kind):
    """Download a dataset (patients / invoices / appointments / vaccinations)
    as CSV or Excel (?fmt=xlsx)."""
    from app.models import ActivityLog
    from app.utils.export import export_response

    from app.utils.export import parse_date

    start = parse_date(request.args.get("from"))
    end = parse_date(request.args.get("to"))
    resp = export_response(kind, (request.args.get("fmt") or "csv").lower(),
                           start=start, end=end)
    if resp is None:
        flash(t("common.not_found"), "warning")
        return redirect(url_for("settings.data_tools"))
    # The range goes in the audit line too: "somebody exported the invoices" and
    # "somebody exported March" are different events to be reading about later.
    span = f"{start or '-'}..{end or '-'}"
    ActivityLog.record("data.export", user_id=current_user.id, entity="export",
                       detail=f"{kind} {span}", ip_address=client_ip())
    db.session.commit()
    return resp


@settings_bp.route("/data/backup-settings", methods=["POST"])
@admin_required
def backup_settings():
    Setting.set("backup_auto_enabled",
                "1" if request.form.get("backup_auto_enabled") else "0")
    hour = request.form.get("backup_hour", type=int)
    Setting.set("backup_hour", str(min(max(hour if hour is not None else 2, 0), 23)))
    every = request.form.get("backup_every_days", type=int)
    if every not in (1, 2, 7):
        every = 1
    Setting.set("backup_every_days", str(every))
    # How often the *full* archive (with the pictures) is taken. Separate from
    # the quick one because the halves have different natures: the database is
    # small and changes constantly, the uploads are large and barely change.
    full_every = request.form.get("backup_full_every_days", type=int)
    if full_every not in (1, 7, 14, 30):
        full_every = 7
    Setting.set("backup_full_every_days", str(full_every))
    keep = request.form.get("backup_keep", type=int)
    Setting.set("backup_keep", str(min(max(keep if keep is not None else 14, 1), 365)))
    # And its own count. Sharing one quota would let the nightly database
    # snapshots evict the weekly full archives, leaving a clinic with a
    # fortnight of databases and no copy of the photographs at all — the exact
    # loss the full archive exists to prevent.
    full_keep = request.form.get("backup_full_keep", type=int)
    Setting.set("backup_full_keep",
                str(min(max(full_keep if full_keep is not None else 4, 1), 365)))
    # The day and week layers (SECURITY_PLAN أ-١). 0 switches a layer off.
    before = {k: Setting.get(k, d) for k, d in (
        ("backup_daily_days", "30"), ("backup_weekly_weeks", "13"))}
    daily = request.form.get("backup_daily_days", type=int)
    Setting.set("backup_daily_days",
                str(min(max(daily if daily is not None else 30, 0), 365)))
    weekly = request.form.get("backup_weekly_weeks", type=int)
    Setting.set("backup_weekly_weeks",
                str(min(max(weekly if weekly is not None else 13, 0), 104)))
    after = {k: Setting.get(k) for k in before}
    if after != before:
        ActivityLog.record("backup.retention", user_id=current_user.id,
                           entity="system",
                           detail=f"{before} -> {after}"[:250],
                           ip_address=client_ip())
    # Photos live on disk, not in the database — without them a restore brings
    # every record back with a broken picture beside it.
    Setting.set("backup_include_files",
                "1" if request.form.get("backup_include_files") else "0")
    db.session.commit()
    flash(t("settings.saved"), "success")
    return redirect(url_for("settings.data_tools"))


MIN_BACKUP_PASSWORD = 8


@settings_bp.route("/data/backup/retention-preview")
@admin_required
def backup_retention_preview():
    """What the numbers being typed would keep and delete — before saving."""
    from app.utils.backups import retention_plan

    a = request.args
    plan = retention_plan(a.get("keep"), a.get("full_keep"),
                          a.get("daily_days"), a.get("weekly_weeks"))
    return jsonify({"keep": len(plan["keep"]), "delete": len(plan["delete"]),
                    "keep_mb": round(plan["keep_bytes"] / 1048576, 1),
                    "delete_mb": round(plan["delete_bytes"] / 1048576, 1)})


@settings_bp.route("/data/backup/offsite", methods=["POST"])
@admin_required
def backup_offsite_set():
    """The folder the daily off-machine copy goes to (SECURITY_PLAN أ-١)."""
    folder = (request.form.get("backup_offsite_dir") or "").strip()
    if folder and not os.path.isdir(folder):
        flash(t("backups.offsite_err_missing_folder"), "danger")
        return redirect(url_for("settings.data_tools", _anchor="offsite"))
    old = Setting.get("backup_offsite_dir", "") or ""
    Setting.set("backup_offsite_dir", folder)
    if old != folder:
        ActivityLog.record("backup.offsite_dir", user_id=current_user.id,
                           entity="system", detail=f"{old} -> {folder}"[:250],
                           ip_address=client_ip())
    db.session.commit()
    flash(t("settings.saved"), "success")
    return redirect(url_for("settings.data_tools", _anchor="offsite"))


@settings_bp.route("/data/backup/offsite/now", methods=["POST"])
@admin_required
def backup_offsite_now():
    from app.utils.backups import OffsiteError, offsite_copy

    try:
        name = offsite_copy()
    except OffsiteError as exc:
        flash(t("backups.offsite_err_" + str(exc)), "danger")
        return redirect(url_for("settings.data_tools", _anchor="offsite"))
    ActivityLog.record("backup.offsite", user_id=current_user.id,
                       entity="system", detail=name, ip_address=client_ip())
    db.session.commit()
    flash(t("backups.offsite_done", name=name), "success")
    return redirect(url_for("settings.data_tools", _anchor="offsite"))


@settings_bp.route("/data/backup/drill", methods=["POST"])
@admin_required
def backup_drill_now():
    """The restore test, now (SECURITY_PLAN أ-١) — on a temporary copy."""
    from app.utils.backups import restore_drill

    st = restore_drill()
    ActivityLog.record("backup.drill", user_id=current_user.id,
                       entity="system",
                       detail=f"{st.get('name')} ok={st.get('ok')} {st.get('reason') or ''}"[:250],
                       ip_address=client_ip())
    db.session.commit()
    if st.get("ok"):
        flash(t("backups.drill_ok_flash"), "success")
    else:
        r = st.get("reason") or "unreadable"
        key = ("backups.drill_why_" if r in ("no_copy", "changed_since")
               else "backups.why_") + r
        flash(t("backups.drill_bad_flash", why=t(key)), "danger")
    return redirect(url_for("settings.data_tools", _anchor="drill"))


@settings_bp.route("/data/backup-password", methods=["POST"])
@admin_required
def backup_password_set():
    """Set (or clear) the passphrase new backups are encrypted with.

    Written to ``clinic.env`` and not to the settings table. A key kept beside
    the thing it locks is decoration: anyone who took the database would have
    taken the passphrase in the same file.

    Only *new* snapshots are affected. Re-encrypting the existing ones would
    mean decrypting every archive on disk with a passphrase the admin may have
    typed wrong, and a backup folder is not a place to be clever.
    """
    from app import settings_file
    from app.utils.backups import backup_password

    value = (request.form.get("backup_password") or "").strip()

    # Turning encryption *off* has to be proved, and until now it was the one
    # thing on this screen that needed no proof at all: an empty box cleared
    # the passphrase, so anybody who reached this page could quietly unlock
    # every backup the clinic would take from then on — without knowing the
    # current passphrase and with nothing on screen to mark it as a decision.
    #
    # Two ways through, both deliberate. The passphrase itself, which is what
    # somebody who set it will have. Or the signed-in owner's own password,
    # for the case this exists to answer — the passphrase was lost, and the
    # clinic still has to be able to take backups it can restore. That second
    # door does not open any *existing* archive: those keep the key they were
    # written with, and nothing here can change that.
    current = backup_password()
    if current and not value:
        given = (request.form.get("current_password") or "").strip()
        owner = (request.form.get("owner_password") or "").strip()
        # No ``is_admin`` here: this endpoint is ``@admin_required``, so
        # anybody reaching this line already is one. Repeating the check would
        # read like the guarantee and be dead code — the real guarantee is on
        # the route, and that is where a test has to point.
        by_passphrase = bool(given) and given == current
        by_owner = bool(owner) and current_user.check_password(owner)
        if not (by_passphrase or by_owner):
            flash(t("backups.unlock_denied"), "danger")
            return redirect(url_for("settings.data_tools"))
        ActivityLog.record(
            "backup.unlock", user_id=current_user.id, entity="system",
            detail="owner_password" if by_owner and not by_passphrase
            else "passphrase", ip_address=client_ip())

    if value and len(value) < MIN_BACKUP_PASSWORD:
        flash(t("backups.pwd_too_short").replace(
            "{n}", str(MIN_BACKUP_PASSWORD)), "danger")
        return redirect(url_for("settings.data_tools"))
    if value and value != (request.form.get("backup_password_confirm") or "").strip():
        flash(t("backups.pwd_mismatch"), "danger")
        return redirect(url_for("settings.data_tools"))
    if not settings_file.set_value("BACKUP_PASSWORD", value):
        flash(t("backups.pwd_failed"), "danger")
        return redirect(url_for("settings.data_tools"))
    current_app.config["BACKUP_PASSWORD"] = value
    # The value never goes near the audit log — only that it changed.
    ActivityLog.record("backup.password", user_id=current_user.id,
                       entity="system", detail="set" if value else "cleared",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("backups.pwd_set" if value else "backups.pwd_cleared"), "success")
    return redirect(url_for("settings.data_tools"))


@settings_bp.route("/data/backup", methods=["POST"])
@admin_required
def backup_create():
    from app.utils.backups import create_backup

    # "db" is the quick one: the database without the pictures. Anything else
    # means the full archive, which is what an unqualified "take a backup" has
    # always meant and must keep meaning.
    kind = "db" if (request.form.get("kind") or "").strip() == "db" else "full"
    try:
        name = create_backup("manual", kind=kind)
    except Exception:  # noqa: BLE001 - surfaced to the admin as a flash
        flash(t("backups.failed"), "danger")
        return redirect(url_for("settings.data_tools"))
    ActivityLog.record("backup.create", user_id=current_user.id,
                       entity="system", detail=name, ip_address=client_ip())
    db.session.commit()
    # Every copy is opened and checked as it is made (`verify_backup`). One
    # that fails is said to fail here, in the moment somebody is looking.
    from app.utils.backups import read_check
    check = read_check(name) or {}
    if check.get("ok"):
        flash(t("backups.created_checked"), "success")
    else:
        flash(t("backups.created_check_failed",
                why=t("backups.why_" + (check.get("reason") or "unreadable"))),
              "danger")
    return redirect(url_for("settings.data_tools", _anchor="backup"))


@settings_bp.route("/data/backup/<name>/verify", methods=["POST"])
@admin_required
def backup_verify(name):
    """Open a copy the way a restore would and say whether it is whole —
    the same check every copy gets as it is made, on demand: before it goes
    onto a flash drive, after it comes back from one, or just to be sure."""
    from flask import abort

    from app.utils.backups import backup_path, verify_backup

    if not backup_path(name):
        abort(404)
    password = (request.form.get("password") or "").strip() or None
    check = verify_backup(name, password=password)
    ActivityLog.record("backup.verify", user_id=current_user.id,
                       entity="system",
                       detail=f"{name} {'ok' if check['ok'] else check['reason']}",
                       ip_address=client_ip())
    db.session.commit()
    if check["ok"]:
        counts = check.get("counts") or {}
        flash(t("backups.check_ok", patients=counts.get("patients", 0),
                visits=counts.get("visits", 0),
                invoices=counts.get("invoices", 0),
                files=check.get("files", 0)), "success")
    else:
        flash(t("backups.check_failed",
                why=t("backups.why_" + (check["reason"] or "unreadable"))),
              "danger")
    return redirect(url_for("settings.data_tools", _anchor="backup"))


@settings_bp.route("/data/backup/upload", methods=["POST"])
@admin_required
def backup_upload():
    """Accept a backup file from the admin's device (e.g. moving PCs or
    restoring an off-site copy). Validated as one of our SQLite databases,
    stored as backup-…-uploaded.db, restorable via the normal restore flow."""
    from app.utils.backups import save_uploaded_backup

    file = request.files.get("backup_file")
    if not file or not file.filename:
        flash(t("backups.upload_need_file"), "danger")
        return redirect(url_for("settings.data_tools"))
    try:
        name = save_uploaded_backup(
            file, password=(request.form.get("password") or "").strip() or None)
    except ValueError as exc:
        key = {"not_sqlite": "upload_not_sqlite", "too_big": "upload_too_big",
               "corrupt": "upload_corrupt", "wrong_app": "upload_wrong_app",
               "bad_password": "bad_password"}.get(
            str(exc), "upload_failed")
        flash(t(f"backups.{key}"), "danger")
        return redirect(url_for("settings.data_tools"))
    except Exception:  # noqa: BLE001 - surfaced to the admin as a flash
        flash(t("backups.upload_failed"), "danger")
        return redirect(url_for("settings.data_tools"))
    ActivityLog.record("backup.upload", user_id=current_user.id,
                       entity="system", detail=name, ip_address=client_ip())
    db.session.commit()
    flash(t("backups.uploaded", name=name), "success")
    return redirect(url_for("settings.data_tools"))


@settings_bp.route("/data/backup/<name>/download")
@admin_required
def backup_download(name):
    from flask import abort, send_file
    from app.utils.backups import backup_path

    path = backup_path(name)
    if not path:
        abort(404)
    return send_file(path, as_attachment=True, download_name=name)


@settings_bp.route("/data/backup/<name>/restore", methods=["POST"])
@admin_required
def backup_restore(name):
    from app.utils.backups import restore_backup

    # Typed confirmation — restoring overwrites the live database.
    if (request.form.get("confirm") or "").strip() != "RESTORE":
        flash(t("backups.bad_confirm"), "danger")
        return redirect(url_for("settings.data_tools"))
    # The admin's own password, typed again (SECURITY_PLAN أ-١): a session
    # left open on the reception computer must not be enough to replace
    # every record the clinic has.
    if not current_user.check_password(request.form.get("admin_password") or ""):
        ActivityLog.record("backup.restore_refused", user_id=current_user.id,
                           entity="system", detail=name[:250],
                           ip_address=client_ip())
        db.session.commit()
        flash(t("backups.restore_bad_admin_password"), "danger")
        return redirect(url_for("settings.data_tools"))
    password = (request.form.get("password") or "").strip() or None
    try:
        pre = restore_backup(name, password=password)
    except ValueError as exc:
        # Two failures worth naming rather than calling both "restore failed",
        # which sends somebody looking for a corrupt file that isn't corrupt:
        # a snapshot taken under a passphrase since changed, and one written
        # by a newer version of the program.
        keys = {"bad_password": "backups.bad_password",
                "backup_newer": "backups.newer_refused"}
        if str(exc) == "backup_broken":
            # Refused before anything was touched — say that, and why.
            from app.utils.backups import read_check
            why = (read_check(name) or {}).get("reason") or "unreadable"
            flash(t("backups.broken_refused", why=t("backups.why_" + why)),
                  "danger")
        else:
            flash(t(keys.get(str(exc), "backups.restore_failed")), "danger")
        return redirect(url_for("settings.data_tools"))
    except Exception:  # noqa: BLE001 - surfaced to the admin as a flash
        flash(t("backups.restore_failed"), "danger")
        return redirect(url_for("settings.data_tools"))
    ActivityLog.record("backup.restore", user_id=current_user.id,
                       entity="system", detail=f"{name} (pre={pre})",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("backups.restored", pre=pre), "success")
    # Say when the shape was brought forward. It already happened silently, and
    # silence is what made the original problem so hard to place.
    from app.utils.backups import restore_check
    _ok, reason, info = restore_check(name, password)
    if reason == "older":
        flash(t("backups.upgraded_from").replace(
            "{version}", str(info.get("app_version") or "—")), "info")
    return redirect(url_for("settings.data_tools"))


@settings_bp.route("/data/backup/<name>/delete", methods=["POST"])
@admin_required
def backup_delete(name):
    from app.utils.backups import delete_backup

    if delete_backup(name):
        ActivityLog.record("backup.delete", user_id=current_user.id,
                           entity="system", detail=name, ip_address=client_ip())
        db.session.commit()
        flash(t("backups.deleted"), "info")
    return redirect(url_for("settings.data_tools"))


@settings_bp.route("/data/seed-demo", methods=["POST"])
@admin_required
def seed_demo_data():
    from app.utils.demo import seed_demo

    result = seed_demo()
    if result.get("skipped"):
        flash(t("data_tools.already_seeded"), "warning")
    else:
        ActivityLog.record("data.seed_demo", user_id=current_user.id,
                           entity="system", ip_address=client_ip())
        db.session.commit()
        flash(t("data_tools.seeded"), "success")
    return redirect(url_for("settings.data_tools"))


@settings_bp.route("/data/remove-demo", methods=["POST"])
@owner_required
def remove_demo_data():
    """يشيل اللي الزرع عمله — **وبس**.

    مش `reset_all`: ده بيمسح كل حاجة تشغيلية. ده بيمسح الصفوف اللي
    الكشف بيقول إن الزرع عملها، وبيسيب أي صف تجريبي بقى تحت شغل حقيقي
    — **وبيقول إنه ساب**.
    """
    from app.utils import demo_trace

    removed, kept = demo_trace.remove()
    db.session.commit()
    if not removed and not kept:
        flash(t("data_tools.no_demo"), "warning")
    else:
        flash(t("data_tools.demo_removed") % {
            "rows": sum(removed.values())}, "success")
        if kept:
            # **مش فشل** — ده صف تجريبي بقى تحت شغل حقيقي، ومسحه كان
            # هيكسر الشغل ده. واللي قدام الشاشة لازم يعرف.
            flash(t("data_tools.demo_kept") % {
                "rows": sum(kept.values())}, "info")
    return redirect(url_for("settings.data_tools"))


@settings_bp.route("/data/old-demo", methods=["GET", "POST"])
@owner_required
def old_demo():
    """التجريبية اللي اتحمّلت قبل الكشف — **تتشاف الأول، وبعدين تتمسح**.

    الكشف هنا تخمين بالوقت (``old_demo``)، فمحدّش بيمسح بيه من غير ما
    يشوف هو لقى إيه. والتأكيد بيحمل العدد اللي اتعرض: لو اتغيّر ما بين
    العرض والتأكيد — حد سجّل حاجة في النص — الشاشة بتتعرض تاني بدل ما
    تمسح حاجة محدّش شافها.
    """
    from app.utils import demo_trace, old_demo as finder

    if not finder.applies():
        flash(t("data_tools.no_demo"), "warning")
        return redirect(url_for("settings.data_tools"))
    found = finder.preview()
    if request.method == "GET":
        return render_template("settings/old_demo.html", found=found)

    if found is None or not found["total"] or \
            request.form.get("expected") != str(found["total"]):
        flash(t("data_tools.old_demo_changed"), "warning")
        return redirect(url_for("settings.old_demo"))
    finder.adopt(found["found"])
    removed, kept = demo_trace.remove()
    ActivityLog.record("data.remove_old_demo", user_id=current_user.id,
                       entity="system", ip_address=client_ip(),
                       detail=f"{sum(removed.values())} removed, "
                              f"{sum(kept.values())} kept")
    db.session.commit()
    flash(t("data_tools.demo_removed") % {"rows": sum(removed.values())},
          "success")
    if kept:
        flash(t("data_tools.demo_kept") % {"rows": sum(kept.values())}, "info")
    return redirect(url_for("settings.data_tools"))


@settings_bp.route("/data/reset", methods=["POST"])
@owner_required
def reset_data():
    from app.utils.demo import reset_all

    # Require an explicit typed confirmation to avoid accidents.
    if (request.form.get("confirm") or "").strip() != "DELETE":
        flash(t("data_tools.bad_confirm"), "danger")
        return redirect(url_for("settings.data_tools"))

    reset_all()
    # A reset clinic still needs its base coded services + visit-type pricing.
    from app.utils.services import seed_services
    seed_services()
    ActivityLog.record("data.reset", user_id=current_user.id, entity="system",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("data_tools.reset_done"), "success")
    return redirect(url_for("settings.data_tools"))


@settings_bp.route("/logo/delete", methods=["POST"])
@admin_required
def delete_logo():
    _remove_logo_file(Setting.get("clinic_logo"))
    Setting.set("clinic_logo", "")
    db.session.commit()
    flash(t("settings.logo_removed"), "info")
    return redirect(url_for("settings.index"))


@settings_bp.route("/thermal-logo/delete", methods=["POST"])
@admin_required
def delete_thermal_logo():
    _remove_logo_file(Setting.get("thermal_logo"))
    Setting.set("thermal_logo", "")
    db.session.commit()
    flash(t("settings.logo_removed"), "info")
    return redirect(url_for("settings.index"))


@settings_bp.route("/program-logo/delete", methods=["POST"])
@admin_required
def delete_program_logo():
    _remove_logo_file(Setting.get("program_logo"))
    Setting.set("program_logo", "")
    db.session.commit()
    flash(t("settings.logo_removed"), "info")
    return redirect(url_for("settings.index"))


def _remove_logo_file(filename):
    if not filename:
        return
    path = os.path.join(_logo_dir(), filename)
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


# ------------------------------------------------------- readiness wizard --
@settings_bp.route("/wizard")
@admin_required
def wizard():
    """One screen that says whether this clinic can open, and what is missing.

    A clinic is installed once and configured over a fortnight, in the wrong
    order, by whoever is free — and the pieces depend on each other without
    saying so. Commissions need services. Booking needs working hours. Taking
    money needs a till. The gap is found on the first real morning, with a
    family already at the desk.

    Deliberately a **checklist that inspects**, not a slideshow that asks.
    Every row is answered by looking at the database, so it is right whether
    the setting was made here, on the ordinary screen, or restored from a
    backup — and a clinic can do half of it, leave, and come back to exactly
    where it stopped without being asked anything twice.
    """
    from app.utils.readiness import summary

    return render_template("settings/wizard.html", state=summary())


@settings_bp.route("/wizard/dismiss", methods=["POST"])
@admin_required
def wizard_dismiss():
    """Stop the reminder. The screen stays reachable from settings.

    A clinic that has decided it does not want vaccinations should not be
    nagged about vaccinations for ever — but the checklist itself remains,
    because "what did we never finish setting up" is a question that comes
    back six months later.
    """
    Setting.set("wizard_dismissed", "0" if request.form.get("undo") else "1")
    db.session.commit()
    return redirect(url_for("settings.wizard"))


@settings_bp.route("/wizard/seed-drugs", methods=["POST"])
@admin_required
def wizard_seed_drugs():
    """Load the Egyptian drug register — 25,000 trade names with their prices.

    Offered as a press rather than done silently at install: it is the
    clinic's catalogue, and a clinic that keeps its own short curated list
    should be able to say no.
    """
    from app.utils.egypt_drugs import seed_register

    added = seed_register()
    ActivityLog.record("settings.seed_drugs", user_id=current_user.id,
                       entity="settings", detail=str(added),
                       ip_address=client_ip())
    db.session.commit()
    flash(t("wizard.drugs_seeded").replace("{n}", str(added)), "success")
    return redirect(url_for("settings.wizard"))


# ---------------------------------------------------------------- licence ---
# The screen a clinic reaches when the program has gone read-only, and the one
# it uses to renew before that happens. Owner-only: the licence is the
# practice's commercial relationship with whoever sold them the program, not
# something a receptionist should be able to replace.
#
# Every endpoint here begins `settings.licence`, which is what
# `app.utils.read_only.ALLOWED_PREFIXES` allows through — the way out of
# ------------------------------------------------ the developer's door ----
@settings_bp.route("/support", methods=["GET", "POST"])
@owner_required
def support():
    """The developer's door: the owner makes the account, opens a window for
    a set time with a reason, closes it, and reads what happened inside
    (see `app.models.support_access`).

    The owner **in person**. A developer inside a window holds the owner's
    powers, and this is the one screen those powers must not reach — the
    request hook refuses it, and this says so again.
    """
    from datetime import datetime

    from flask import abort

    from app.models import SupportWindow, User
    from app.models.support_access import DURATIONS
    from app.utils import support_access

    if not current_user.is_owner_in_person:
        abort(403, description=t("support.owner_in_person"))

    if request.method == "POST":
        action = (request.form.get("action") or "").strip()
        try:
            if action == "make":
                row = support_access.make_vendor(
                    current_user, request.form.get("username"),
                    request.form.get("full_name"),
                    request.form.get("password"))
                db.session.flush()
                ActivityLog.record("support.account", user_id=current_user.id,
                                   entity="user", entity_id=row.id,
                                   detail=row.username, ip_address=client_ip())
            elif action == "password":
                vendor = db.get_or_404(User, request.form.get("user_id", type=int))
                support_access.set_vendor_password(
                    current_user, vendor, request.form.get("password"))
                ActivityLog.record("support.password", user_id=current_user.id,
                                   entity="user", entity_id=vendor.id,
                                   ip_address=client_ip())
            elif action == "open":
                vendor = db.get_or_404(User, request.form.get("user_id", type=int))
                row = support_access.open_for(
                    current_user, vendor, request.form.get("hours"),
                    request.form.get("reason"))
                db.session.flush()
                ActivityLog.record("support.open", user_id=current_user.id,
                                   entity="support_window", entity_id=row.id,
                                   detail=row.reason, ip_address=client_ip())
            elif action == "close":
                row = db.get_or_404(SupportWindow,
                                    request.form.get("window_id", type=int))
                support_access.close(current_user, row)
                ActivityLog.record("support.close", user_id=current_user.id,
                                   entity="support_window", entity_id=row.id,
                                   ip_address=client_ip())
            else:
                raise ValueError("unknown action")
        except ValueError:
            db.session.rollback()
            flash(t("support.refused"), "warning")
        else:
            db.session.commit()
            flash(t("common.saved"), "success")
        return redirect(url_for("settings.support"))

    return render_template("settings/support.html",
                           vendors=support_access.vendors(),
                           windows=support_access.windows(),
                           durations=DURATIONS, now=datetime.utcnow())


# read-only must not itself be read-only.
@settings_bp.route("/licence")
@owner_required
def licence():
    from app.utils import licensing

    verdict = licensing.status()
    return render_template(
        "settings/licence.html", verdict=verdict,
        fingerprint=licensing.machine_fingerprint(),
        installed=licensing.read_licence(),
        warn_days=licensing.WARN_WITHIN_DAYS)


@settings_bp.route("/licence/install", methods=["POST"])
@owner_required
def licence_install():
    """Save a licence sent by the vendor.

    Pasted or uploaded, because both are how it actually arrives — a WhatsApp
    message somebody copies, or an attachment they save. The file wins when
    both are given, since choosing a file is the more deliberate act.
    """
    from app.utils import licensing

    raw = (request.form.get("licence") or "").strip()
    upload = request.files.get("file")
    if upload and upload.filename:
        try:
            raw = upload.read().decode("utf-8", "ignore").strip()
        except Exception:  # noqa: BLE001
            raw = ""

    try:
        verdict = licensing.install(raw)
    except licensing.LicenceError as error:
        flash(t(f"licence.err_{error}"), "danger")
        return redirect(url_for("settings.licence"))

    # Recorded like any other change to how the clinic runs. The licence's
    # text is not written to the log — the serial says which one it was, and
    # the log is read by people who should not be able to lift a licence out
    # of it.
    ActivityLog.record("settings.licence", user_id=current_user.id,
                       entity="settings",
                       detail=(verdict.serial or verdict.state)[:80],
                       ip_address=client_ip())
    db.session.commit()

    if verdict.ok:
        flash(t("licence.saved"), "success")
    else:
        flash(t(f"licence.state_{verdict.state}"), "warning")
    return redirect(url_for("settings.licence"))


@settings_bp.route("/doors")
@login_required
@module_required("settings")
def doors():
    """«كل الإعدادات في أبوابها» (SETTINGS_PLAN.md إ-١): every settings
    screen as a card in its door, each a link to the screen as it is today.
    A card the person cannot open is grey with the reason, not hidden.

    Behind the settings module like the rest of this blueprint: a role
    without it is refused the page (tests/test_permission_sweep.py)."""
    from app.utils import settings_doors

    return render_template("settings/doors.html",
                           doors=settings_doors.doors(current_user))


# ------------------------------------------- «الإعدادات الطبية» — إ-٣
#: The medical door's screens a medical director reaches from this page,
#: ``(key, endpoint, module)`` — each still guarded by its own route.
MEDICAL_SCREENS = (
    ("panels", "panels.index", "panels"),
    ("panel_alerts", "panels.alerts", "panels"),
    ("g6pd", "panels.g6pd_list", "panels"),
    ("drugs", "prescriptions.drugs", "prescriptions"),
    ("investigations", "prescriptions.investigations", "prescriptions"),
    ("fenton", "growth.fenton_file", "growth"),
    ("abbreviations", "settings.abbreviations", None),
    ("risks", "settings.risks", None),
)


@settings_bp.route("/medical", methods=["GET", "POST"])
@login_required
@medical_settings_required
def medical():
    """«الإعدادات الطبية» (SETTINGS_PLAN.md إ-٣): the thresholds and the
    consent wording on their own page, for the medical director the clinic
    granted ``medical_settings`` — the same two cards as the settings
    screen's medical tabs, saved the same way, and nothing of the money,
    the backups or the AI keys beside them. Every save that changes a value
    is in the activity log with what it was and what it became (إ-٤)."""
    from app.utils.access_audit import describe

    if request.method == "POST":
        keys = _medical_keys()
        before = {k: Setting.get(k, "") or "" for k in keys}
        _save_clinical_and_consent()
        _jaundice.note_approval(
            bool(request.form.get(_jaundice.CONFIRMED_KEY)), current_user)
        after = {k: Setting.get(k, "") or "" for k in keys}
        if after != before:
            ActivityLog.record(
                "settings.medical", user_id=current_user.id, entity="setting",
                detail=describe(before, after)[:1000], ip_address=client_ip())
        db.session.commit()
        flash(t("settings.saved"), "success")
        tab = request.form.get("active_tab")
        return redirect(url_for("settings.medical",
                                tab=tab if tab in ("clinical", "consent") else "clinical"))

    from app.utils.facility import module_enabled

    tab = request.args.get("tab")
    screens = [{"key": key, "endpoint": ep} for key, ep, mod in MEDICAL_SCREENS
               if (mod is None or module_enabled(mod))
               and ep in current_app.view_functions]
    return render_template(
        "settings/medical.html",
        tab=tab if tab in ("clinical", "consent") else "clinical",
        screens=screens,
        # Only what the two cards read — never the whole settings table, whose
        # secrets this page's holder is precisely the person not to hand.
        values={_jaundice.CONFIRMED_KEY: Setting.get(_jaundice.CONFIRMED_KEY, "") or ""},
        clinical_rules=_clinical.for_screen(),
        jaundice_table=_jaundice.table(),
        jaundice_approval=_jaundice.approval(),
        offers_newborn=_facility.offers("newborn_care"),
        consent_types=_consent.kinds_offered(),
        consent_defaults={kind: {lang: _consent.default_statement(kind, lang)
                                 for lang in ("ar", "en")}
                          for kind in _CONSENT_TYPES},
        consent_own={kind: {lang: _consent.clinic_statement(kind, lang)
                            for lang in ("ar", "en")}
                     for kind in _CONSENT_TYPES})


# ------------------------------------------------ «🌐 الأهل أونلاين» — أ-١
def _heart_card_door():
    """أ-١٢: the door to «what the family sees» on the heart card, for whoever
    the heart rules' door lets in (the panels part on; the administrator or a
    doctor who works the heart panel)."""
    from app.utils import cardio_followup as sched
    from app.utils.facility import module_enabled

    if not module_enabled("panels"):
        return None
    from app.utils import parents_cards as pcards
    return {"on": pcards.on("cardiology"), "approved": pcards.approved("cardiology") is not None,
            "may": current_user.is_admin or sched.can_approve(current_user)}


def _qa_on():
    from app.utils import parents_questions as pq
    return pq.on()


def _qa_module():
    from app.utils import parents_questions as pq
    return pq.module_on()


def _other_card_doors():
    """The specialty cards after the heart one (السكر…), each for the
    administrator or a doctor of its panel."""
    from app.utils.facility import module_enabled

    if not module_enabled("panels"):
        return []
    from app.utils import parents_cards as pcards
    return [{"key": k, "card": c, "on": pcards.on(k), "approved": pcards.approved(k) is not None}
            for k, c in pcards.cards().items()
            if k != "cardiology" and (current_user.is_admin or pcards.can_approve(current_user, k))]


def _launch_checklist():
    """أ-١٤ «قبل التشغيل»: what this clinic still has to do before sending
    families the link (``utils/parents_launch``)."""
    from app.utils import parents_launch as launch
    from app.utils import parents_readings as prd

    lang = getattr(g, "lang", "ar")
    sep = "، " if lang == "ar" else ", "
    names = prd.labels(lang)
    out = launch.checklist(url_for)
    for r in out["rows"]:
        a = r["args"]
        if r["key"] == "requests":
            r["what"] = sep.join(t("parents_req.k_" + k) for k in a["kinds"])
        elif r["key"] == "readings":
            r["what"] = sep.join(names.get(k, k) for k in a["kinds"])
        elif r["key"] == "brand":
            r["what"] = sep.join(t("parents_launch.missing_" + k) for k in a["missing"])
        elif a.get("card"):
            r["what"] = a["card"]["ar" if lang == "ar" else "en"]
        else:
            r["what"] = ""
    return out


def _save_app_icon(file, po):
    """Keep an uploaded phone icon next to the logo. Returns the stored name,
    or None when it is not a picture of the allowed kinds, or too small."""
    from PIL import Image

    from app.data_home import upload_dir

    # The kind is read from the picture itself, never from the file's name:
    # the stored name is built only from this table and a random id.
    kinds = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
    data = file.read()
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            ext = kinds.get(im.format or "")
            if ext is None or min(im.size) < po.ICON_MIN:
                return None
    except Exception:  # noqa: BLE001 — not a picture
        return None
    name = f"icon_{uuid.uuid4().hex}.{ext}"
    folder = upload_dir("clinic")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "wb") as fh:
        fh.write(data)
    old = os.path.basename(Setting.get(po.ICON_KEY) or "")
    if old and old != name:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass
    Setting.set(po.ICON_KEY, name)
    return name


def _link_ask_ctx():
    """أ-١٨ — the WhatsApp «بوابة الأهل» card: the mode, whether messages go
    out on their own, and the clinic's number for the website's button."""
    from app.utils import parents_link_ask as pla
    from app.utils import parents_outside as po
    from app.utils import whatsapp as wa

    number = "".join(ch for ch in (Setting.get(po.WHATSAPP_KEY) or "") if ch.isdigit())
    if number.startswith("0"):
        number = "20" + number[1:]
    return {"link_mode": pla.mode(), "wa_number": number,
            "site_message": pla.SITE_MESSAGE["en" if getattr(g, "lang", "ar") == "en" else "ar"],
            "wa_auto": wa.resolve_provider(wa.get_config(), "parents_link") != "web"}


@settings_bp.route("/parents-online", methods=["GET", "POST"])
@admin_required
def parents_online():
    """The parents' page outside the clinic (PARENTS_ONLINE_PLAN.md أ-١).

    The address and the key live in ``clinic.env`` only — this screen says
    whether they are written, never what the key is. The clinic's own
    choices (how long a page stays up, the hours and the line shown to
    parents) are ordinary settings. «جرّب الاتصال» uploads a made-up child's
    page and opens it back; «حدّث صفحة العيادة» sends the name and logo.
    A failure outside is a calm message, never an error page (§8).
    """
    from app.utils import parents_outside as po

    tried = None
    app_numbers = None
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "app":
            # أ-١٥: الاسم اللي تحت الأيقونة على الموبايل.
            changes = []
            for k in (po.SHORT_KEY, po.SHORT_EN_KEY):
                v = " ".join((request.form.get(k) or "").split())[:po.SHORT_MAX]
                if (Setting.get(k) or "") != v:
                    changes.append(f"{k}: {(Setting.get(k) or '')!r} → {v!r}")
                    Setting.set(k, v)
            # «أيقونة الموبايل»: a ready square icon instead of the logo.
            icon_file = request.files.get("app_icon")
            if icon_file and icon_file.filename:
                saved = _save_app_icon(icon_file, po)
                if not saved:
                    flash(t("parents_app.icon_bad", min=po.ICON_MIN), "warning")
                    return redirect(url_for("settings.parents_online") + "#app")
                changes.append(f"{po.ICON_KEY}: → {saved}")
            if changes:
                ActivityLog.record("parents_online.app", user_id=current_user.id,
                                   entity="setting", detail="; ".join(changes)[:1000],
                                   ip_address=client_ip())
            db.session.commit()
            flash(t("parents_app.saved"), "success")
            return redirect(url_for("settings.parents_online") + "#app")
        if action == "app_icon_reset":
            from app.data_home import upload_dir

            old = os.path.basename(Setting.get(po.ICON_KEY) or "")
            if old:
                try:
                    os.remove(os.path.join(upload_dir("clinic"), old))
                except OSError:
                    pass
                Setting.set(po.ICON_KEY, "")
                ActivityLog.record("parents_online.app", user_id=current_user.id,
                                   entity="setting", detail=f"{po.ICON_KEY}: {old} → (logo)",
                                   ip_address=client_ip())
                db.session.commit()
            flash(t("parents_app.icon_reset_done"), "success")
            return redirect(url_for("settings.parents_online") + "#app")
        if action == "app_stats":
            app_numbers = po.app_stats()
            if app_numbers is None:
                flash(t("parents_app.stats_none"), "warning")
        if action == "save":
            changes = []
            raw = (request.form.get("keep_days") or "").strip()
            try:
                days = min(po.KEEP_MAX, max(po.KEEP_MIN, int(raw)))
            except ValueError:
                days = po.KEEP_DEFAULT
            fields = {po.KEEP_KEY: str(days)}
            for k in (po.HOURS_KEY, po.HOURS_EN_KEY, po.ANNOUNCE_KEY, po.ANNOUNCE_EN_KEY,
                      po.MAP_KEY, po.WHATSAPP_KEY):
                fields[k] = (request.form.get(k) or "").strip()[:2000]
            login = request.form.get(po.LOGIN_KEY, "")
            fields[po.LOGIN_KEY] = login if login in po.LOGIN_MODES else po.LOGIN_MODES[0]
            fam = request.form.get(po.FAMILY_KEY, "")
            fields[po.FAMILY_KEY] = fam if fam in po.FAMILY_MODES else po.FAMILY_MODES[0]
            try:
                fdays = min(po.KEEP_MAX, max(po.FAMILY_DAYS_MIN,
                                             int(request.form.get(po.FAMILY_DAYS_KEY) or "")))
            except ValueError:
                fdays = po.FAMILY_DAYS_DEFAULT
            fields[po.FAMILY_DAYS_KEY] = str(fdays)
            for k in (po.ALLERGY_KEY, po.PROBLEMS_KEY):
                fields[k] = "1" if request.form.get(k) == "1" else "0"
            if fields[po.MAP_KEY] and not fields[po.MAP_KEY].startswith("https://"):
                flash(t("parents_online.map_https"), "danger")
                fields[po.MAP_KEY] = Setting.get(po.MAP_KEY) or ""
            for k, v in fields.items():
                if (Setting.get(k) or "") != v:
                    changes.append(f"{k}: {(Setting.get(k) or '')[:40]!r} → {v[:40]!r}")
                    Setting.set(k, v)
            if changes:
                ActivityLog.record("parents_online.settings", user_id=current_user.id,
                                   entity="setting", detail="; ".join(changes)[:1000],
                                   ip_address=client_ip())
            db.session.commit()
            flash(t("parents_online.saved"), "success")
            return redirect(url_for("settings.parents_online"))
        if action == "requests":
            from app.utils import parents_requests as pr
            changes = []
            for k in pr.KINDS:
                before = pr.config(k)
                after = pr.save_config(
                    k, request.form.get(f"req_{k}_on") == "1",
                    request.form.get(f"req_{k}_pay"), request.form.get(f"req_{k}_service"),
                    request.form.get(f"req_{k}_when"), request.form.get(f"req_{k}_deposit"))
                if pr.config(k) != before:
                    changes.append(f"{k}: {after}")
            # §3-ي «ادفع أونلاين»
            changes += pr.save_pay_config(request.form.get("pay_on") == "1", request.form.get("pay_instapay"),
                                          request.form.get("pay_wallet"), request.form.get("pay_name"))
            if changes:
                ActivityLog.record("parents_online.requests", user_id=current_user.id,
                                   entity="setting", detail="; ".join(changes)[:1000],
                                   ip_address=client_ip())
            db.session.commit()
            flash(t("parents_online.saved"), "success")
            return redirect(url_for("settings.parents_online") + "#requests")
        if action == "readings":
            from app.utils import parents_readings as prd
            before = prd.config()
            after = prd.save_config(request.form.get("read_on") == "1",
                                    request.form.getlist("read_kind"))
            if after != before:
                ActivityLog.record("parents_online.readings", user_id=current_user.id,
                                   entity="setting", detail=f"on={after['on']} kinds={','.join(after['kinds'])}",
                                   ip_address=client_ip())
            db.session.commit()
            flash(t("parents_online.saved"), "success")
            return redirect(url_for("settings.parents_online") + "#readings")
        if action == "uploads":
            from app.utils import parents_uploads as pu
            before, after = pu.on(), request.form.get("ups_on") == "1"
            pu.save(after)
            if after != before:
                ActivityLog.record("parents_online.uploads", user_id=current_user.id,
                                   entity="setting", detail=f"on={after}", ip_address=client_ip())
            db.session.commit()
            flash(t("parents_online.saved"), "success")
            return redirect(url_for("settings.parents_online") + "#uploads")
        if action == "link_ask":
            from app.utils import parents_link_ask as pla
            before, after = pla.mode(), request.form.get("link_mode", "off")
            pla.save(after)
            if pla.mode() != before:
                ActivityLog.record("parents_online.link_ask", user_id=current_user.id,
                                   entity="setting", detail=f"{before} → {pla.mode()}", ip_address=client_ip())
            db.session.commit()
            flash(t("parents_online.saved"), "success")
            return redirect(url_for("settings.parents_online") + "#link-ask")
        if action == "questions":
            from app.utils import parents_questions as pq
            before, after = pq.on(), request.form.get("qa_on") == "1"
            pq.save(after)
            if after != before:
                ActivityLog.record("parents_online.questions", user_id=current_user.id,
                                   entity="setting", detail=f"on={after}", ip_address=client_ip())
            db.session.commit()
            flash(t("parents_online.saved"), "success")
            return redirect(url_for("settings.parents_online") + "#questions")
        if action in ("try", "brand"):
            if not po.configured():
                flash(t("parents_online.not_configured"), "warning")
                return redirect(url_for("settings.parents_online"))
            try:
                from app.utils import parents_launch as launch
                if action == "try":
                    tried = po.try_page()
                    launch.note_try(tried.get("version"))
                    po.push_brand()
                    launch.note_brand()
                else:
                    po.push_brand()
                    launch.note_brand()
                    db.session.commit()
                    flash(t("parents_online.brand_sent"), "success")
                    return redirect(url_for("settings.parents_online"))
            except po.OutsideError as exc:
                reason = str(exc).split(" ")[0].rstrip(":")
                known = ("key_mismatch", "kv_missing", "no_answer", "not_the_parents_worker",
                         "upload_refused")
                flash(t(f"parents_online.err_{reason}" if reason in known
                        else "parents_online.err_other"), "danger")
                current_app.logger.info("parents page: %s", exc)
            ActivityLog.record(f"parents_online.{action}", user_id=current_user.id,
                               entity="setting", detail="ok" if tried else "failed",
                               ip_address=client_ip())
            db.session.commit()
    form = {k: Setting.get(k) or "" for k in (po.HOURS_KEY, po.HOURS_EN_KEY, po.ANNOUNCE_KEY,
                                              po.ANNOUNCE_EN_KEY, po.MAP_KEY, po.WHATSAPP_KEY)}
    form.update({po.LOGIN_KEY: po.login_mode(), po.FAMILY_KEY: po.family_mode(),
                 po.FAMILY_DAYS_KEY: po.family_days(),
                 po.ALLERGY_KEY: po.shows(po.ALLERGY_KEY), po.PROBLEMS_KEY: po.shows(po.PROBLEMS_KEY)})
    from app.models import Service
    from app.utils import parents_readings as prd
    from app.utils import parents_requests as pr
    from app.utils import parents_uploads as pu
    services = Service.query.filter(Service.is_active.is_(True)).order_by(Service.name).all()
    return render_template("settings/parents_online.html", clinic_week_lines=_clinic_week_lines(), st=po.status(), tried=tried,
                           keep=po.keep_days(), form=form, po=po, brand=po.brand(),
                           req_kinds=pr.KINDS, req_cfg={k: pr.config(k) for k in pr.KINDS},
                           pay_cfg=pr.pay_config(),
                           req_module={k: pr._module_on(k) for k in pr.KINDS}, services=services,
                           read_kinds=prd.KINDS, read_cfg=prd.config(), read_module=prd.module_on(),
                           read_labels=prd.labels(getattr(g, "lang", "ar")), ups_on=pu.on(), qa_on=_qa_on(), qa_module=_qa_module(), **_link_ask_ctx(),
                           app_form={k: Setting.get(k) or "" for k in (po.SHORT_KEY, po.SHORT_EN_KEY)},
                           logo_size=po.logo_size(), app_numbers=app_numbers,
                           custom_icon=bool(po.custom_icon_path()),
                           heart_card_door=_heart_card_door(), other_card_doors=_other_card_doors(),
                           launch=_launch_checklist())


@settings_bp.route("/parents-online/files.zip")
@admin_required
def parents_online_files():
    """The Cloudflare files and the guide, as one zip for the IT person.
    No key is in it: the IT person types it into ``wrangler secret put``."""
    from flask import Response

    from app.utils import parents_outside as po

    ActivityLog.record("parents_online.files", user_id=current_user.id, entity="setting",
                       ip_address=client_ip())
    db.session.commit()
    return Response(po.files_zip(), mimetype="application/zip",
                    headers={"Content-Disposition": "attachment; filename=clinic-parents.zip"})


@settings_bp.route("/loyalty", methods=["GET", "POST"])
@admin_required
def loyalty():
    """🎁 نقاط الولاء — LOYALTY_PLAN.md ن-١.

    Off out of the box. The admin turns it on, says whether the parents see
    it, sets how points are earned and how long they last, and keeps the
    reward list. A reward taken before is stopped, never deleted.
    """
    from app.utils import loyalty as ly

    if request.method == "POST":
        n = min(request.form.get("n", type=int) or 0, ly.MAX_REWARDS + 1)
        rows = []
        for i in range(n):
            f = lambda k: request.form.get(f"r{i}_{k}", "")  # noqa: E731
            if request.form.get(f"r{i}_remove"):
                continue
            if not f("ar").strip() and not f("en").strip() and not f("key"):
                continue   # the empty row left for a new reward
            rows.append((request.form.get(f"r{i}_order", type=float) or i,
                         {"key": f("key"), "kind": f("kind"), "icon": f("icon"), "ar": f("ar"),
                          "en": f("en"), "cost": f("cost"), "value": f("value"),
                          "limit": f("limit") or 0, "on": bool(request.form.get(f"r{i}_on")),
                          "from": f("from"), "to": f("to")}))
        rows = [r for _, r in sorted(rows, key=lambda x: x[0])]
        try:
            ly.save_settings(bool(request.form.get("on")), bool(request.form.get("show")),
                             request.form.get("money_unit"), request.form.get("pts_money"),
                             request.form.get("pts_vax"), request.form.get("days"), rows,
                             user_id=current_user.id, ip=client_ip())
        except ly.RewardError as e:
            db.session.rollback()
            flash(t(e.key, n=e.n), "error")
            return redirect(url_for("settings.loyalty"))
        flash(t("loyalty.saved"), "success")
        return redirect(url_for("settings.loyalty"))

    from app.utils.clock import local_today
    today = local_today()
    rewards = ly.rewards_all()
    return render_template("settings/loyalty.html", c=ly.cfg(), rewards=rewards,
                           used=ly.used_counts(), kinds=ly.KINDS, today=today,
                           live={r.get("key"): ly.live(r, today) for r in rewards},
                           max_rewards=ly.MAX_REWARDS)


# ------------------------------------------------- the clinic's hours (one place)
def _clinic_week_lines():
    from app.utils import clinic_hours

    return clinic_hours.lines("ar")


@settings_bp.route("/clinic-hours", methods=["GET", "POST"])
@admin_required
def clinic_hours():
    """«مواعيد العيادة والعنوان» — the week and the address, kept once and read
    by the website, the parents' page, the «outside our hours» reply and the
    printouts (utils/clinic_hours; the owner, 28 Dec 2026: «تبقى فى كله حته
    يتعملها اب ديت كده بدل ما كل حته تبقى بوعد»)."""
    from app.utils import clinic_hours as ch
    from app.utils import parents_outside as po
    from app.utils import site_outside as site

    if request.method == "POST":
        site.save_hours(request.form)
        for key in ("clinic_address", "clinic_address_en"):
            Setting.set(key, (request.form.get(key) or "").strip()[:300])
        Setting.set(ch.FOLLOW_KEY, "1" if request.form.get(ch.FOLLOW_KEY) == "1" else "0")
        ActivityLog.record("settings.clinic_hours", user_id=current_user.id,
                           entity="setting", detail="hours+address", ip_address=client_ip())
        db.session.commit()
        flash(t("clinic_hours.saved"), "success")
        # The parents' page carries them in its brand: sent now. The website
        # shows them after «انشر» — nothing goes there unseen.
        if po.configured():
            try:
                po.push_brand()
            except Exception:  # noqa: BLE001 — saved here; it goes with the next push
                flash(t("clinic_hours.parents_later"), "info")
        if site.configured():
            flash(t("clinic_hours.site_publish"), "info")
        return redirect(url_for("settings.clinic_hours"))

    hours, filled = site.hours_table(), None
    if request.args.get("fill") == "program":
        from_program = site.hours_from_program()
        filled = "ok" if from_program else "none"
        if from_program:
            hours = from_program
    return render_template(
        "settings/clinic_hours.html", hours=hours, days=site.DAYS, hours_filled=filled,
        preview=ch.lines("ar" if (getattr(g, "lang", "") or "ar") == "ar" else "en", site.hours_table()),
        follows=ch.follows(), follow_key=ch.FOLLOW_KEY,
        address=Setting.get("clinic_address") or "", address_en=Setting.get("clinic_address_en") or "",
        where={"site": site.configured(), "parents": po.configured(),
               "desk": ch.follows() and (Setting.get("wa_away_enabled") or "0") == "1"})
