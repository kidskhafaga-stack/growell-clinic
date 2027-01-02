"""What the desk's screens do for the channels while they refresh.

There is no scheduler in this program: the day board and the till already
poll all day, and the WhatsApp queue rides on them. After each of those
answers — never before, so no screen waits on a mail server — this:

* reads the clinic's mailbox, at most every few minutes
  (``mail_channel.maybe_poll``, its turn taken with ``Setting.swap``);
* sends the saved reports that send themselves, each period once
  (``report_schedule.maybe_send``, REPORTS_PLAN.md ت-٤);
* reads Meta's answer on the WhatsApp templates still waiting for one,
  every half hour while any waits (``wa_meta_templates.maybe_follow``);
* lets a time kept after the doctor's apology go back to everybody when
  the family did not answer in time (``apology.maybe_expire``);
* renews Instagram's 60-day token when it is near its end
  (``social.instagram_token``), so an account nobody answered for a month
  does not quietly go dark.
"""


def _beat():
    from app.utils import mail_channel, social

    mail_channel.maybe_poll()
    # WhatsApp Cloud through the Cloudflare relay (CONNECTHUB_PLAN §14):
    # replies, incoming messages and receipts, at most once a minute.
    from app.utils import wa_relay
    wa_relay.maybe_pull()
    # Conversations nobody holds, and the ones past the escalation time
    # (``routing.sweep`` — at most once a minute, and only in «auto»).
    from app.utils import routing
    if routing.sweep()["assigned"] or routing.config()["mode"] == "auto":
        from app.extensions import db
        db.session.commit()
    # The templates waiting for Meta's answer (CONNECTHUB_PLAN §13): read
    # back every half hour while any waits, the answer put in the bell.
    from app.utils import wa_meta_templates
    wa_meta_templates.maybe_follow()
    # Times kept for families after the doctor's apology, past their hour,
    # go back to everybody (``apology.maybe_expire`` — every few minutes).
    from app.utils import apology
    apology.maybe_expire()
    # Saved reports that send themselves, each period once.
    from app.utils import report_schedule
    report_schedule.maybe_send()
    # A doctor's habits with each diagnosis (SMART_PATTERNS ج-٣), once a day.
    from app.utils import doctor_patterns
    doctor_patterns.maybe_refresh()
    # «اللي أخدوا A أخدوا X» — the clinic's vaccine pattern, once a day.
    from app.utils import vaccine_suggest
    vaccine_suggest.maybe_refresh()
    # The analysers' folders (LAB_GLAB360_PLAN م-٢ أ), every few minutes.
    from app.utils.facility import module_enabled

    if module_enabled("labs"):
        from app.utils import lab_device_import
        lab_device_import.maybe_scan()
    # The website's free places (WEBSITE_PLAN م-١٧): its requests in, what
    # is still free out, every few minutes — only when the clinic turned it on.
    from app.utils import site_outside
    site_outside.maybe_sync()
    if social.instagram_mode() == "login" and social.instagram_ready():
        social.instagram_token()
        from app.extensions import db
        db.session.commit()


def after_response(response):
    from flask import current_app

    app = current_app._get_current_object()

    def work():
        with app.app_context():
            try:
                _beat()
            except Exception:  # noqa: BLE001 — a heartbeat never breaks a screen
                from app.extensions import db
                db.session.rollback()
    response.call_on_close(work)
    return response


__all__ = ["after_response"]
