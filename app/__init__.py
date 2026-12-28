"""Application factory for PediaPro."""
import os
import sqlite3
from datetime import datetime

from flask import render_template
from sqlalchemy import event
from sqlalchemy.engine import Engine

from config import config as config_map

from app import i18n
from app.extensions import db, login_manager
from app.utils.brand import PRIMARY as BRAND_PRIMARY
from app.utils.clock import local_today


def _busy_timeout_ms():
    """How long a writer waits for the lock before giving up, in ms.

    15 seconds unless ``SQLITE_BUSY_TIMEOUT_MS`` says otherwise — the load
    test (``tools/loadtest``) turns it to measure what the number buys, and
    a clinic that never sets it gets exactly the value it always had. A
    value that is not a whole number above zero is ignored rather than
    trusted: zero would turn every busy moment into "database is locked".
    """
    try:
        value = int(os.environ.get("SQLITE_BUSY_TIMEOUT_MS", "15000"))
    except ValueError:
        return 15000
    return value if value > 0 else 15000


@event.listens_for(Engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _record):
    """Make SQLite robust under the threaded dev server / bulk imports.

    WAL lets a writer and readers work concurrently, and a busy-timeout makes a
    momentarily-locked database wait instead of raising 'database is locked'
    (e.g. during patient bulk import). No-ops for non-SQLite backends."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute(f"PRAGMA busy_timeout={_busy_timeout_ms()}")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()


def _protect_forms(app):
    """Refuse a POST that didn't come from one of our own screens.

    Without this, any page anywhere can make a logged-in member of staff's
    browser submit a form here — their session goes along automatically. A
    refund, a deleted patient, a permission change: the member of staff sees
    nothing, and the audit log records *them* doing it.

    Every form carries the token, and ``base.html`` adds it to POSTs made by
    script. The public webhooks are exempt: a provider cannot know a token,
    and they prove themselves by signature instead (``webhook_auth``).
    """
    from flask_wtf.csrf import CSRFProtect

    csrf = CSRFProtect()
    csrf.init_app(app)
    app.extensions["csrf"] = csrf
    return csrf


def _harden_responses(app):
    """Headers that stop a stored file from becoming a page.

    Patient documents are served from the clinic's own origin, which means a
    file the browser decides to treat as HTML runs with the session of whoever
    opened it. ``save_document`` already refuses anything whose bytes aren't an
    image or a PDF; ``nosniff`` is the other half — it stops the browser
    second-guessing the type we sent and re-interpreting an X-ray as markup.

    The frame header is for the login form: a clinic reachable on the practice
    network should not be loadable inside somebody else's page.
    """
    @app.after_request
    def _headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy",
                                    "strict-origin-when-cross-origin")
        return response

    return app


def _apply_environment(app):
    """Let the environment override the config — read *now*, not at import.

    The config classes evaluate ``os.environ`` while their class bodies run,
    which is when ``config`` is first imported. ``run.py`` imports the app
    (and therefore config) at the top of the file and only reads
    ``clinic.env`` afterwards, so every value a clinic put in that file was
    read too late and silently ignored — the database location and the
    session key included, the two that matter most.

    Reading them here, as the app is built, is what makes ``clinic.env`` mean
    anything. An empty value is not an override: a blank ``SECRET_KEY=`` line
    must not hand the clinic an empty key.
    """
    for key in ("SECRET_KEY", "CLINIC_NAME", "DEFAULT_LANGUAGE",
                "BACKUP_PASSWORD"):
        value = (os.environ.get(key) or "").strip()
        if value:
            app.config[key] = value
    database = (os.environ.get("DATABASE_URL") or "").strip()
    if database:
        app.config["SQLALCHEMY_DATABASE_URI"] = database
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        # growell.db in the clinic's data folder (``app/data_home``) — the
        # instance path, which is that folder.
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(
            app.instance_path, "growell.db")
    # Secure cookies are correct behind TLS and a lock-out without it.
    if not app.config.get("DEBUG") and not app.config.get("TESTING"):
        behind_tls = (os.environ.get("HTTPS") or "0").strip() == "1"
        app.config["SESSION_COOKIE_SECURE"] = behind_tls
        app.config["REMEMBER_COOKIE_SECURE"] = behind_tls


def _serve_uploads_from_data(app):
    """``/static/uploads/…`` — answered from the clinic's data folder.

    Uploaded files moved out of the program (``app/data_home``), and every
    page, message and stored address still names them ``static/uploads/…``.
    So the address stays and only where it is read from changes: the static
    route answers ``uploads/<kind>/<file>`` from that kind's folder — the data
    folder, or the old one while a file there has not moved yet. Everything
    else under ``/static`` is the program's own and is served as before; the
    endpoint keeps its name, so nothing that lets ``static`` through changes.
    """
    from flask import abort, send_from_directory

    from app.data_home import upload_dir

    original = app.view_functions["static"]

    def static(filename):
        if filename.startswith("uploads/"):
            kind, _, name = filename[len("uploads/"):].partition("/")
            if not kind or not name or kind.startswith("."):
                abort(404)
            return send_from_directory(upload_dir(kind), name)
        return original(filename=filename)

    app.view_functions["static"] = static


def create_app(config_name="default"):
    app = Flask_app()

    # Resolve and apply configuration.
    cfg = config_map.get(config_name, config_map["default"])
    app.config.from_object(cfg)
    _apply_environment(app)

    # Ensure the instance folder — the clinic's data folder — exists.
    os.makedirs(app.instance_path, exist_ok=True)
    _serve_uploads_from_data(app)

    # Extensions.
    db.init_app(app)
    login_manager.init_app(app)
    csrf = _protect_forms(app)
    _harden_responses(app)
    i18n.init_app(app)
    from app.utils import money as _money
    _money.init_app(app)
    from app.utils import barcode39 as _barcode39
    _barcode39.init_app(app)
    from app.utils import once as _once
    _once.init_app(app)
    from app.utils import clock as _clock
    _clock.init_app(app)
    from app.utils import rx_complete as _rx_complete
    _rx_complete.init_app(app)
    # The shortest password, for the `minlength` of every new-password box
    # (SECURITY_PLAN أ-٢) — the server checks it again.
    from app.utils.passwords import min_length as _pw_min

    app.jinja_env.globals["password_min_length"] = _pw_min
    from app.utils.owner_lock import active as _owner_lock_active
    app.jinja_env.globals["owner_lock_active"] = _owner_lock_active
    # Who may say «موافق / لا» on a discount (``utils/discount_approval``):
    # the pop-up's buttons and the bill's are drawn for them only.
    from app.utils.discount_approval import can_decide as _discount_can_decide
    app.jinja_env.globals["discount_can_decide"] = _discount_can_decide
    # The licence guard. Armed here rather than in a before_request, because
    # what it protects is the database session and not the request: eighteen
    # of this program's screens write on a plain GET.
    from app.utils import read_only as _read_only
    _read_only.install(app, db)
    # SECURITY_PLAN أ-٥ (٥): every edit and deletion of a medical record.
    from app.utils import record_trail as _record_trail
    _record_trail.install(db)

    # Make sure models are imported so tables are registered.
    with app.app_context():
        from app import models  # noqa: F401

    # Blueprints.
    from app.blueprints.ai import ai_bp
    from app.blueprints.appointments import appointments_bp
    from app.blueprints.auth import auth_bp
    from app.blueprints.feedback import feedback_bp
    from app.blueprints.booking_page import booking_page_bp
    from app.blueprints.complaints import complaints_bp
    from app.blueprints.med_storage import med_storage_bp
    from app.blueprints.equipment import equipment_bp
    from app.blueprints.basics import basics_bp
    from app.blueprints.hand_hygiene import hand_hygiene_bp
    from app.blueprints.facility import facility_bp
    from app.blueprints.incidents import incidents_bp
    from app.blueprints.quality import quality_bp
    from app.blueprints.ipc import ipc_bp
    from app.blueprints.webhooks import webhooks_bp
    from app.blueprints.fhir_api import fhir_api_bp
    from app.blueprints.interop import interop_bp
    from app.blueprints.website import website_bp
    from app.blueprints.lab_intake import lab_intake_bp
    from app.blueprints.forms import forms_bp
    from app.blueprints.telephony import telephony_bp
    from app.blueprints.finance import finance_bp
    from app.blueprints.dentistry import dentistry_bp
    from app.blueprints.beds import beds_bp
    from app.blueprints.emergency import emergency_bp
    from app.blueprints.nicu import nicu_bp
    from app.blueprints.icu import icu_bp
    from app.blueprints.ward import ward_bp
    from app.blueprints.theatres import theatres_bp
    from app.blueprints.duty import duty_bp
    from app.blueprints.programs import programs_bp
    from app.blueprints.assessments import assessments_bp
    from app.blueprints.severity import severity_bp
    from app.blueprints.ambulance import ambulance_bp
    from app.blueprints.telemedicine import telemedicine_bp
    from app.blueprints.teaching import teaching_bp
    from app.blueprints.imaging import imaging_bp
    from app.blueprints.labs import labs_bp
    from app.blueprints.pharmacy import pharmacy_bp
    from app.blueprints.observations import observations_bp
    from app.blueprints.panels import panels_bp
    from app.blueprints.growth import growth_bp
    from app.blueprints.inventory import inventory_bp
    from app.blueprints.main import main_bp
    from app.blueprints.messages import messages_bp
    from app.blueprints.patients import patients_bp
    from app.blueprints.prescriptions import prescriptions_bp
    from app.blueprints.reports import reports_bp
    from app.blueprints.settings import settings_bp
    from app.blueprints.users import users_bp
    from app.blueprints.vaccinations import vaccinations_bp
    from app.blueprints.visits import visits_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(patients_bp)
    app.register_blueprint(appointments_bp)
    app.register_blueprint(visits_bp)
    app.register_blueprint(growth_bp)
    app.register_blueprint(dentistry_bp)
    app.register_blueprint(panels_bp)
    app.register_blueprint(observations_bp)
    app.register_blueprint(beds_bp)
    app.register_blueprint(emergency_bp)
    app.register_blueprint(nicu_bp)
    app.register_blueprint(icu_bp)
    app.register_blueprint(ward_bp)
    app.register_blueprint(theatres_bp)
    app.register_blueprint(duty_bp)
    app.register_blueprint(programs_bp)
    app.register_blueprint(assessments_bp)
    app.register_blueprint(severity_bp)
    app.register_blueprint(ambulance_bp)
    app.register_blueprint(telemedicine_bp)
    app.register_blueprint(teaching_bp)
    app.register_blueprint(labs_bp)
    app.register_blueprint(imaging_bp)
    app.register_blueprint(pharmacy_bp)
    app.register_blueprint(vaccinations_bp)
    app.register_blueprint(prescriptions_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(finance_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(messages_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(feedback_bp)
    app.register_blueprint(booking_page_bp)
    app.register_blueprint(complaints_bp)
    app.register_blueprint(med_storage_bp)
    app.register_blueprint(equipment_bp)
    app.register_blueprint(basics_bp)
    app.register_blueprint(hand_hygiene_bp)
    app.register_blueprint(facility_bp)
    app.register_blueprint(incidents_bp)
    app.register_blueprint(quality_bp)
    app.register_blueprint(ipc_bp)
    app.register_blueprint(webhooks_bp)
    # The providers post from their own servers and cannot carry a token of
    # ours; they prove themselves by signature instead (see webhook_auth).
    csrf.exempt(webhooks_bp)
    # The FHIR interface: read-only, a bearer key per receiver
    # (utils/fhir_api). Its screens are `interop`, behind a session.
    app.register_blueprint(fhir_api_bp)
    csrf.exempt(fhir_api_bp)
    app.register_blueprint(interop_bp)
    # «إدارة موقعك» (WEBSITE_PLAN.md): the clinic's website, from inside.
    app.register_blueprint(website_bp)
    # The laboratory middleware's door: a key per analyser (lab_device_import).
    app.register_blueprint(forms_bp)
    app.register_blueprint(lab_intake_bp)
    csrf.exempt(lab_intake_bp)
    # The switchboard's door: the clinic's telephone key (utils/telephony).
    app.register_blueprint(telephony_bp)
    csrf.exempt(telephony_bp)

    # Template globals for navigation rendering.
    from app.models.permissions import MODULE_ICONS, MODULES

    # Endpoints implemented so far; modules without one render as inert links
    # ("coming soon") until their phase lands.
    module_endpoints = {
        "dashboard": "main.dashboard",
        "patients": "patients.index",
        "appointments": "appointments.index",
        "visits": "visits.index",
        "growth": "growth.index",
        "vaccinations": "vaccinations.index",
        "dentistry": "dentistry.index",
        "panels": "panels.index",
        "observations": "observations.index",
        "beds": "beds.index",
        "emergency": "emergency.index",
        "nicu": "nicu.index",
        "icu": "icu.index",
        "ward": "ward.index",
        "theatres": "theatres.index",
        "labs": "labs.index",
        "imaging": "imaging.index",
        "pharmacy": "pharmacy.index",
        "duty": "duty.index",
        "programs": "programs.index",
        "ambulance": "ambulance.index",
        "telemedicine": "telemedicine.index",
        "teaching": "teaching.index",
        "prescriptions": "prescriptions.index",
        "inventory": "inventory.index",
        "finance": "finance.index",
        "reports": "reports.index",
        "ai": "ai.index",
        # Not `occasions`: that is where the WhatsApp connection and the
        # message templates are configured, and somebody whose job is
        # answering people arrived there every morning.
        "messages": "messages.desk",
        "settings": "settings.index",
        "users": "users.index",
    }

    from app.utils.version import app_version

    def _device_board_shown():
        from app.utils.device_board import shown
        return shown()

    def _nav_in_sections():
        from app.utils.nav_menu import in_sections
        return in_sections()

    def _nav_find_on():
        from app.utils.nav_menu import find_on
        return find_on()

    def _nav_arrange(items):
        from app.utils.nav_menu import arrange
        return arrange(items)

    def _patient_hold(patient_id):
        """The open hold on a file — for the banner on the stay, the
        emergency and the till (`templates/_hold_banner.html`)."""
        from app.utils import patient_flags
        return patient_flags.active(patient_id) if patient_id else None

    def _patient_precautions(patient_id, since=None):
        """Alert organisms on this child that infection control has not
        answered, or answered with more than standard precautions — for the
        stay (`utils/ipc`)."""
        from app.utils import ipc
        return ipc.for_patient(patient_id, since=since) if patient_id else []

    def _band_mode():
        from app.utils import band_scan

        return band_scan.mode()

    @app.context_processor
    def inject_navigation():
        from app.models import Setting
        from app.utils.facility import module_enabled
        return {
            "ALL_MODULES": MODULES,
            "MODULE_ICONS": MODULE_ICONS,
            "MODULE_ENDPOINTS": module_endpoints,
            "module_enabled": module_enabled,
            # «Scan the wristband» — off / optional / required (`utils/band_scan`).
            "band_mode": _band_mode,
            "device_board_shown": _device_board_shown,
            # The side menu in sections, only where a hospital part is on
            # (`utils/nav_menu`).
            "nav_in_sections": _nav_in_sections,
            "nav_arrange": _nav_arrange,
            "nav_find_on": _nav_find_on,
            "patient_hold": _patient_hold,
            "patient_precautions": _patient_precautions,
            "clinic_name": app.config.get("CLINIC_NAME", "PediaPro"),
            "now_date": local_today().isoformat(),
            "now_weekday": datetime.utcnow().weekday(),
            # Two forms, because the sidebar and the About page are asking
            # different questions. The short one is a credit line; the long one
            # is the licence terms, and terms squeezed into a 250px column at
            # 0.64rem are terms nobody has read.
            "copyright_short": "© Eng. Mohamed Khafaga",
            # The owner's wording, word for word: the protection is the
            # Egyptian law on intellectual property (No. 82 of 2002). Shown on
            # the login page, the error pages, the About page and the foot of
            # everything printed — one string, so they cannot differ.
            "copyright_notice": (
                "© 2026 Eng. Mohamed Khafaga · جميع الحقوق محفوظة · "
                "محمي بموجب القانون المصري رقم 82 لسنة 2002."
            ),
            # Read from the one place that works it out. It was typed here
            # as well, so the number on the sidebar and the number in a
            # backup's manifest were two copies of the same stale string.
            "app_version": app_version(),
        }

    @app.context_processor
    def inject_support():
        """The developer's door, for the banner: the developer sees when
        their own window closes, and the owner sees every window open.

        A function the banner calls rather than a value, and asked only for
        those two people — every other page load for every other person
        costs nothing.
        """
        from flask_login import current_user

        def support_open():
            try:
                if not current_user.is_authenticated:
                    return []
                from app.utils import support_access
                if current_user.is_vendor:
                    row = support_access.open_window(current_user)
                    return [row] if row else []
                if current_user.is_owner_in_person:
                    return support_access.any_open()
            except Exception:  # noqa: BLE001 - never break a page for a banner
                return []
            return []

        return {"support_open": support_open}

    @app.context_processor
    def inject_licence():
        """What the banner and the hidden buttons read.

        Wrapped, because a program that cannot start because its licence check
        raised is worse than an unlicensed one — and this runs on every page.
        """
        from app.utils.licensing import Licence

        try:
            from app.utils.licensing import status
            verdict = status()
        except Exception:  # noqa: BLE001
            verdict = Licence("dormant")
        return {"licence": verdict}

    @app.context_processor
    def inject_forms_door():
        """Whether to show «Forms» on the file, the visit and the stay
        (FORM_BUILDER_PLAN.md): for whoever designs them, or once a form this
        person may fill exists at that place. A function, read only where a
        page asks."""
        def forms_door(place="patient"):
            from flask_login import current_user as who

            if not getattr(who, "is_authenticated", False):
                return False
            from app.utils import custom_forms

            if place == "patient" and custom_forms.may_design(who):
                return True
            return bool(custom_forms.forms_for(place, who))
        return {"forms_door": forms_door}

    @app.context_processor
    def inject_telephone():
        """Whether the layout asks «is a call ringing for me?» — only with the
        telephone on and for someone who works the messages (utils/telephony).
        A function, so pages that never render the layout never read it."""
        def calls_popup():
            from flask_login import current_user as who

            if not getattr(who, "is_authenticated", False):
                return False
            from app.utils import telephony
            from app.utils.facility import module_enabled

            return (module_enabled("messages") and who.can_access("messages")
                    and telephony.enabled())
        return {"calls_popup": calls_popup}

    @app.context_processor
    def inject_paging():
        """The pager macro needs the offered page sizes and "showing 51–75"
        arithmetic; both belong to the paging helper, not to Jinja."""
        from app.utils.paging import (PER_PAGE_CHOICES, page_window, per_page)
        return {
            "per_page_choices": PER_PAGE_CHOICES,
            "current_per_page": per_page,
            "page_window": page_window,
        }

    @app.context_processor
    def inject_booking_policy():
        def booking_clinic_policy():
            from app.utils.booking_requests import clinic_policy
            return clinic_policy()
        return {"booking_clinic_policy": booking_clinic_policy}

    @app.context_processor
    def inject_rca_door():
        """Whether the menu shows «تحليل الأسباب»: the quality team, the
        administration, a department's head (RCA_PLAN.md). Asked lazily, and
        the list of heads is kept for a minute (``utils/rca.heads``)."""
        def rca_may_open(user):
            if not getattr(user, "is_authenticated", False):
                return False
            from app.utils import rca
            return rca.may_open(user)
        return {"rca_may_open": rca_may_open}

    @app.context_processor
    def inject_fhir_door():
        """Whether the child's file offers «share over FHIR»: only once an
        administrator turned the interface on (utils/fhir_api). Asked lazily."""
        def fhir_api_on():
            from app.utils import fhir_api
            return fhir_api.enabled()
        return {"fhir_api_on": fhir_api_on}

    @app.context_processor
    def inject_visit_types():
        """Expose the editable visit-type catalogue to templates: an active
        list for selects, plus label/colour resolvers for any stored key."""
        from flask import g
        from app.utils import visit_types as vt
        lang = getattr(g, "lang", "ar")
        return {
            "visit_types": vt.active_types(),
            "visit_type_label": lambda key: vt.label(key, lang),
            "visit_type_color": vt.color,
        }

    @app.context_processor
    def inject_basics_labels():
        """The names of the basic details, for the badge every picker shows.

        In the layout rather than on each screen because four different
        screens carry the same badge, and a label that says «phone» on one of
        them and nothing on the next is worse than no badge: the reception
        desk would learn that the warning means different things in different
        places, which is the same as learning to ignore it.
        """
        from app.i18n import translate as _t

        try:
            from app.utils.patient_basics import ORDER

            return {"basics_labels": {k: _t("basics.f_" + k) for k in ORDER},
                    "basics_missing_n": _t("basics.missing_n", n="{n}")}
        except Exception:  # noqa: BLE001 — never break a page over a badge
            return {"basics_labels": {}, "basics_missing_n": ""}

    @app.context_processor
    def inject_open_shift():
        """Topbar "close your shift" chip for cashiers with an open till."""
        from flask_login import current_user

        try:
            if (getattr(current_user, "is_authenticated", False)
                    and current_user.can_access("finance")):
                from app.models import CashierShift
                return {"my_open_shift": CashierShift.open_for(current_user.id)}
        except Exception:  # noqa: BLE001 - never break a page over the chip
            pass
        return {"my_open_shift": None}

    @app.context_processor
    def inject_category_label():
        """``category_label(key)`` — a client category's name for this clinic.

        Templates used to print ``t('categories.' ~ key)``, which only worked
        for the four built-in keys. A clinic-added category has no dictionary
        entry, so that printed the raw key at the user.
        """
        from flask import g

        def category_label(key):
            from app.utils.client_categories import label

            return label(key, getattr(g, "lang", "ar"))

        def client_categories_for(current=None):
            """The categories a dropdown should offer — the active ones, plus
            whichever this family is already on even if it was hidden, so
            saving their profile doesn't quietly move them."""
            from app.utils.client_categories import choices_for

            return choices_for(current)

        def payer_type_label(key):
            """A payer kind's name — same fix, same reason: the screens printed
            ``t('payer_types.' ~ key)``, which shows the raw key for anything
            a clinic added."""
            from app.utils.payer_types import label

            return label(key, getattr(g, "lang", "ar"))

        return {"category_label": category_label,
                "client_categories_for": client_categories_for,
                "payer_type_label": payer_type_label}

    @app.context_processor
    def inject_notifications():
        """Topbar bell: live alerts filtered to the current user's modules."""
        from flask_login import current_user

        from app.utils.notifications import get_notifications

        try:
            items = get_notifications(current_user)
        except Exception:  # noqa: BLE001 - never break a page over the bell
            items = []
        # The nudge for the person who will not open the bell. Read here
        # beside the bell itself so the two cannot drift: the pop-up is a way
        # of being told, the count is what there is to tell, and switching the
        # first off must never touch the second. See `app/utils/popups`.
        try:
            from app.utils.popups import for_user

            popups = for_user(current_user)
        except Exception:  # noqa: BLE001 - never break a page over a pop-up
            popups = []
        return {
            "notifications": items,
            "notif_count": sum(i.get("count", 0) for i in items),
            "popups": popups,
        }

    @app.context_processor
    def inject_clinic_settings():
        """Expose clinic identity/logo + product brand to all templates."""
        from flask import g, url_for

        from app.utils import card_look

        product_default = "PediaPro"
        defaults = {
            "name": app.config.get("CLINIC_NAME", "PediaPro"),
            "name_ar": None, "logo": None, "logo_url": None,
            "show_logo_login": True, "show_logo_print": True,
            "phone": None, "address": None, "address_en": None, "tagline": None,
        }
        try:
            from app.models import Setting

            rows = {r.key: r.value for r in Setting.query.all()}
            logo = rows.get("clinic_logo") or None
            lang = getattr(g, "lang", "ar")
            product = ((rows.get("product_name_en") if lang == "en" else None)
                       or rows.get("product_name") or product_default)
            # Program (PediaPro) identity — distinct from the clinic's own logo.
            # An uploaded logo (Settings) wins; otherwise fall back to the
            # default logo bundled in the repo at static/img/brand/ if present.
            prog_logo = rows.get("program_logo") or None
            if prog_logo:
                program_logo_url = url_for("static", filename="uploads/clinic/" + prog_logo)
            else:
                bundled = os.path.join(app.static_folder, "img", "brand",
                                       "pediapro-logo.png")
                program_logo_url = (url_for("static", filename="img/brand/pediapro-logo.png")
                                    if os.path.exists(bundled) else None)
            slogan_default = ("Smart Pediatrics Care Solution" if lang == "en"
                              else "حلول طب الأطفال الذكية")
            program_slogan = ((rows.get("program_slogan_en") if lang == "en"
                               else rows.get("program_slogan_ar")) or slogan_default)
            return {
                "clinic": {
                    "name": rows.get("clinic_name") or defaults["name"],
                    "name_ar": rows.get("clinic_name_ar"),
                    "tagline": rows.get("clinic_tagline"),
                    "logo": logo,
                    "logo_url": (url_for("static", filename="uploads/clinic/" + logo)
                                 if logo else None),
                    # ط-١: a black-and-white logo for the thermal roll,
                    # optional — without it the receipt prints the colour
                    # one in black and white.
                    "thermal_logo_url": (url_for("static", filename="uploads/clinic/"
                                                 + rows["thermal_logo"])
                                         if rows.get("thermal_logo") else None),
                    "show_logo_login": (rows.get("show_logo_login", "1") != "0"),
                    "show_logo_print": (rows.get("show_logo_print", "1") != "0"),
                    "phone": rows.get("clinic_phone"),
                    "address": rows.get("clinic_address"),
                    "address_en": rows.get("clinic_address_en"),
                },
                "product_name": product,
                "program": {
                    "name": product,
                    "slogan": program_slogan,
                    "logo_url": program_logo_url,
                    # The brand's own blue when the clinic has not chosen a
                    # colour. The program has shipped as PediaPro all along
                    # and looked nothing like its own logo.
                    "accent": ((rows.get("clinic_accent") or "").strip()
                               or BRAND_PRIMARY),
                    # The child's picture: round (as it always was) or
                    # rounded corners — the clinic's choice in Settings.
                    "avatar_shape": ("rounded" if rows.get("avatar_shape") == "rounded"
                                     else "round"),
                    # How the child's card looks on every screen — the
                    # clinic's choice in Settings (`utils/card_look`).
                    "card": card_look.read(rows, logo_url=(
                        url_for("static", filename="uploads/clinic/" + logo)
                        if logo else None)),
                },
            }
        except Exception:  # noqa: BLE001 - DB not ready yet (e.g. pre-init)
            return {"clinic": defaults, "product_name": product_default,
                    "program": {"name": product_default, "accent": BRAND_PRIMARY,
                                "slogan": "حلول طب الأطفال الذكية",
                                "logo_url": None, "accent": None,
                                "avatar_shape": "round",
                                "card": card_look.read({})}}

    @app.before_request
    def _support_door():
        """The developer's account, on every request (see
        `app.models.support_access`).

        Door shut — no window, or it ran out, or the owner closed it — signs
        the account out on this very click, even one that ticked "remember
        me". Door open — the request is written down, and the handful of
        things that stay the owner's alone are refused and written down too.

        **A request that cannot be written down does not go through.** The
        log is written before the screen runs; on a copy whose licence has
        lapsed nothing can be written, so the read-only page answers instead
        of the screen — unlogged access is not a fallback this door has.
        """
        from flask import abort, redirect, request, url_for
        from flask_login import current_user, logout_user

        if not current_user.is_authenticated or not current_user.is_vendor:
            return None
        if (request.endpoint or "") == "static":
            return None
        from app.extensions import db as _db
        from app.utils import support_access
        from app.utils.decorators import client_ip
        from app.i18n import t as _t

        window = support_access.open_window(current_user)
        if window is None:
            from app.models import ActivityLog
            ActivityLog.record("support_signed_out", user_id=current_user.id,
                               entity="user", entity_id=current_user.id,
                               ip_address=client_ip())
            logout_user()
            _db.session.commit()
            from flask import flash
            flash(_t("support.door_shut"), "warning")
            return redirect(url_for("auth.login"))
        refused = support_access.owner_only(request.endpoint, request.method)
        support_access.record(window, request.method, request.endpoint,
                              request.path, status=403 if refused else None,
                              refused=refused, ip_address=client_ip())
        _db.session.commit()
        if refused:
            abort(403, description=_t("support.owner_in_person"))
        return None

    @app.before_request
    def _the_device():
        """SECURITY_PLAN أ-٥: a device signed out — «اطرده», the idle lock, a
        new password — lands on the sign-in page told why, once; a device in
        moves its «last seen» when the person did something."""
        from flask import flash, g, redirect, request, url_for
        from flask_login import current_user, logout_user

        if (request.endpoint or "") == "static":
            return None
        from app.utils import user_sessions

        if current_user.is_authenticated:
            user_sessions.touch(current_user)
            return None
        reason = getattr(g, "session_ended", None)
        if reason is None:
            return None
        logout_user()
        from app.i18n import t as _t

        key = "sessions.out_" + reason
        msg = _t(key)
        flash(msg if msg != key else _t("sessions.out_kicked"), "warning")
        if user_sessions.is_activity() and request.endpoint != "auth.login":
            return redirect(url_for("auth.login", next=request.full_path if request.method == "GET" else None))
        return None

    @app.before_request
    def _auto_backup():
        """Daily automatic DB snapshot (throttled, silent, never breaks a request)."""
        from app.utils.backups import auto_backup_if_due
        auto_backup_if_due()

    @app.before_request
    def _first_run_wizard():
        """Send the admin to the setup wizard until the facility is configured.

        Everyone else keeps working on the sensible defaults (all modules on).
        """
        from flask import redirect, request, url_for
        from flask_login import current_user

        # Only the owner can run the facility setup, so only trap the owner;
        # a plain admin keeps working on the sensible defaults until then.
        if not current_user.is_authenticated or not current_user.is_owner:
            return None
        endpoint = request.endpoint or ""
        # Don't trap static assets, auth, the wizard itself, or public pages.
        # The readiness checklist is allowed through too. It is the screen
        # that *explains* what setup is still missing, so trapping it behind
        # the very step it is meant to introduce leaves a new owner with a
        # single form and no map.
        # `settings.licence` is here for the same reason the others are: a
        # locked-out owner who has not finished the setup wizard would
        # otherwise be redirected to a form that cannot save — the licence
        # blocks the write, the wizard blocks the licence screen, and there is
        # no way round the loop from inside the program.
        # `settings.support` too: a new clinic's owner may be letting the
        # developer in precisely to help finish the setup.
        allowed = ("static", "settings.setup", "settings.wizard",
                   "settings.licence", "settings.licence_install",
                   "settings.support",
                   "auth.logout", "auth.login", "main.set_theme")
        # `settings.wizard*` covers the checklist's own actions too — a POST
        # that gets swallowed by this redirect looks to the user like a button
        # that does nothing, which is exactly how the drug seeder behaved.
        if (endpoint in allowed or endpoint.startswith("settings.wizard")
                or endpoint.startswith(("feedback.", "webhooks."))):
            return None
        from app.utils.facility import is_configured
        try:
            if not is_configured():
                return redirect(url_for("settings.setup"))
        except Exception:  # noqa: BLE001 - never break on a half-built DB
            return None
        return None

    register_error_handlers(app)
    register_cli(app)

    return app


def Flask_app():
    """Create the bare Flask object with project template/static folders."""
    from flask import Flask

    from app.data_home import data_dir

    # The instance folder *is* the clinic's data folder: the database, the
    # backups, the licence, the version stamp — kept out of every update.
    return Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
        instance_path=data_dir(),
        instance_relative_config=True,
    )


def register_error_handlers(app):
    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def stale_form(error):
        """A form refused for its token — said in words, with the way back.

        It used to be the bare «Bad Request / The CSRF token has expired»,
        which reads as the program having broken. Nearly always it is a page
        left open longer than a token lives (``main.fresh_token`` keeps them
        fresh; a laptop that slept through it is what gets here). **Still
        refused, still a 400** — nothing the request asked for happened — only
        now the person is told so, with a button back to the page they were
        on, drawn fresh and so with a fresh token. A script gets JSON.
        """
        from flask import jsonify, request, url_for

        from app.i18n import t

        wants_json = (request.is_json
                      or request.accept_mimetypes.best == "application/json"
                      or request.headers.get("X-Requested-With") == "XMLHttpRequest")
        if wants_json:
            return jsonify({"ok": False, "error": t("errors.form_expired")}), 400
        back = request.referrer or ""
        # Our own pages only: a referrer is whatever the browser says it is.
        if not back.startswith(request.host_url):
            back = url_for("main.index")
        return render_template("errors/form_expired.html", back=back), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        return render_template("errors/500.html"), 500


def register_cli(app):
    """Register custom ``flask`` CLI commands (init-db, seed, create-admin)."""
    from app.cli import register_commands

    register_commands(app)
