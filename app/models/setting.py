"""Key/value system settings.

A simple, future-proof store for clinic-wide configuration (clinic name,
default growth reference, currency, etc.) that admins can edit without code
changes. Values are stored as strings; callers cast as needed.
"""
from datetime import datetime

from app.extensions import db

# Prefixes read as a group by `Setting.group`. Writing any key under one
# has to drop that group's cached read as well as its own.
GROUPED_PREFIXES = ("mod_enabled:", "risk:", "panel_edit:")

# Keys every page reads — the menu, the clock, the update notice — fetched in
# one query instead of one each. The side menu's search switch (`nav_find`)
# was the fourth single read on every screen; folded in with the other three
# the page costs fewer reads than before it existed.
EVERY_PAGE = ("facility_configured", "clinic_timezone", "update_check",
              "nav_find",
              # The layout asks it on every page, for the «who is calling»
              # pop-up (utils/telephony) — so it rides the one query.
              "telephony_enabled",
              # «اطلب من العيادة» (PARENTS_ONLINE_PLAN.md أ-٥): the bell asks
              # whether any kind is offered before it counts the waiting
              # requests, so a clinic that offers none pays no query for it.
              "parents_req_cert", "parents_req_vrep", "parents_req_med", "parents_req_appt", "parents_req_vax",
              # «اسأل الدكتور» (أ-١٣): the bell counts only while it is on.
              "parents_questions",
              # «بوابة الأهل» من الواتساب (أ-١٨): the same — the bell counts the
              # waiting link requests only while the clinic has it on.
              "parents_link_ask_mode",
              # The idle lock (SECURITY_PLAN أ-٥) is checked on every request.
              "idle_lock_minutes",
              # Read when the bell is rebuilt, so they ride the one query
              # instead of a round trip each: the security alerts (أ-٥ (٤))
              # and the update the last launch found (`updates.remembered`).
              "alert_failed_burst", "alert_device_locked", "alert_new_device", "alert_after_hours",
              "update_pending",
              # The WhatsApp budget the bell checks (``utils/wa_costs``).
              "wa_cost",
              # The complaints book's two times, read by the same rebuild —
              # the room the ratings («تقييم جديد», utils/rating_bell) need.
              "complaint_contact_hours", "complaint_close_days",
              # The doctor's apology (SERVICE_DESK_PLAN): the bell counts the
              # families to call only while it is on.
              "apology_mode",
              # The doctor's own message (رسائل الأطباء): the same.
              "doctor_note_mode",
              # The manager's approval of a discount (ر-٥): the bell counts the
              # discounts waiting only while it is on, and for whom.
              "discount_approval_required", "discount_approvers")
_EVERY_PAGE = "settings:every_page"


class Setting(db.Model):
    __tablename__ = "settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(80), unique=True, nullable=False, index=True)
    value = db.Column(db.Text)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    @classmethod
    def get(cls, key, default=None):
        """A setting's value, read from the database once per request.

        This is called from everywhere — templates, decorators, pricing — so
        on a busy screen the same handful of rows were being fetched hundreds
        of times to render one page.
        """
        from app.utils.request_cache import remember

        if key in EVERY_PAGE:
            value = remember(_EVERY_PAGE, cls._read_every_page).get(key)
        else:
            value = remember(f"setting:{key}", lambda: cls._read(key))
        return default if value is None else value

    @classmethod
    def _read_every_page(cls):
        rows = cls.query.filter(cls.key.in_(EVERY_PAGE)).all()
        return {r.key: r.value for r in rows}

    @classmethod
    def group(cls, prefix):
        """Every setting under ``prefix:``, as one query, cached per request.

        `module_enabled` is asked once per module while a page is drawn, and
        the sidebar draws every module — so fifteen keys meant fifteen round
        trips on every screen in the program. They are one table read.
        """
        from app.utils.request_cache import remember

        def load():
            rows = cls.query.filter(cls.key.like(f"{prefix}:%")).all()
            return {r.key: r.value for r in rows}

        return remember(f"settings:group:{prefix}", load)

    @classmethod
    def _read(cls, key):
        row = cls.query.filter_by(key=key).first()
        return row.value if row else None

    @classmethod
    def set(cls, key, value):
        from app.utils.request_cache import forget

        row = cls.query.filter_by(key=key).first()
        if row is None:
            row = cls(key=key, value=str(value))
            db.session.add(row)
        else:
            row.value = str(value)
        # A settings screen has to show what it just saved.
        forget(f"setting:{key}")
        if key in EVERY_PAGE:
            forget(_EVERY_PAGE)
        # And any grouped read that would still be holding the old value —
        # `module_enabled` reads every `mod_enabled:` row in one query and
        # caches the lot, so forgetting the single key alone would leave the
        # module switch you just flipped reading its previous answer for the
        # rest of the request.
        if key.startswith(GROUPED_PREFIXES):
            forget("settings:group:" + key.split(":", 1)[0])
        return row

    @classmethod
    def swap(cls, key, expected, value):
        """Set ``key`` to ``value`` only if it still holds ``expected``
        (``None``: only if there is no such row yet). True if this call did.

        For a turn that must be taken once: two requests — two threads, or
        two server processes — that both read "not yet" and both write "now"
        would both believe it was theirs. Asked in one statement, only one
        of them finds the old value still there.
        """
        from sqlalchemy.exc import IntegrityError

        from app.utils.request_cache import forget

        forget(f"setting:{key}")
        if key in EVERY_PAGE:
            forget(_EVERY_PAGE)
        if expected is None:
            try:
                with db.session.begin_nested():
                    db.session.add(cls(key=key, value=str(value)))
            except IntegrityError:
                return False                # somebody made it first
            return True
        changed = (cls.query.filter(cls.key == key, cls.value == expected)
                   .update({"value": str(value),
                            "updated_at": datetime.utcnow()},
                           synchronize_session=False))
        return changed == 1

    def __repr__(self):
        return f"<Setting {self.key}={self.value!r}>"
