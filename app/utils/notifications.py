"""In-app notification feed (the topbar bell).

Alerts are computed live from existing data — vaccines due, low / near-expiry
stock, unpaid invoices, today's appointments, birthdays this week and insurance
contracts about to expire — and cached briefly so the bell stays cheap on every
page. Each alert carries the module it belongs to, so it is only shown to users
who can reach it.
"""
import threading
import time
from datetime import date, timedelta
from app.utils.clock import local_today

# Short process-level cache so the (heavier) scans run at most every TTL seconds.
_CACHE = {"at": 0.0, "data": None, "handover": {}}
# What ``_compute`` found for the per-person handover bell, handed to
# ``_all`` to store beside the shared list once the list is stored.
_HANDOVER_NEXT = {}
# The week's ratings (``utils/rating_bell.recent``), worked out with the list
# and kept beside it for the per-person «تقييم جديد».
_RATINGS_NEXT = {}
# «خصم مستني موافقة» (``utils/discount_approval``): how many wait, and the
# answers each asker has not seen yet.
_DISCOUNTS_NEXT = {}
_LOCK = threading.Lock()
_TTL = 90
BIRTHDAY_AHEAD_DAYS = 7


def invalidate():
    _CACHE["at"] = 0.0
    _CACHE["data"] = None
    _CACHE["handover"] = {}
    _CACHE["ratings"] = []
    _CACHE["discounts"] = (0, {})


def _compute():
    today = local_today()
    items = []

    # --- cheap, indexed counts -------------------------------------------
    try:
        from app.models import Appointment
        from app.models.appointment import ACTIVE_STATUSES
        n = (Appointment.query
             .filter(Appointment.appt_date == today,
                     Appointment.status.in_(ACTIVE_STATUSES)).count())
        if n:
            items.append({"key": "appointments_today", "module": "appointments",
                          "icon": "calendar-check", "severity": "info", "count": n,
                          "endpoint": "appointments.index", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    try:
        from app.models import Invoice
        n = Invoice.query.filter(Invoice.status.in_(["unpaid", "partial"])).count()
        if n:
            items.append({"key": "unpaid_invoices", "module": "finance",
                          "icon": "cash-coin", "severity": "warning", "count": n,
                          "endpoint": "finance.invoices", "kwargs": {"status": "unpaid"}})
    except Exception:  # noqa: BLE001
        pass

    try:
        from app.models import VaccineInventory
        nexp = sum(1 for b in VaccineInventory.query.all()
                   if b.status in ("expired", "near_expiry"))
        if nexp:
            items.append({"key": "stock_expiry", "module": "inventory",
                          "icon": "hourglass-bottom", "severity": "danger", "count": nexp,
                          "endpoint": "inventory.index", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # A patient wrote to the clinic. Nothing else on this list is someone
    # waiting for an answer, so it is the one alert that ages badly — it goes
    # first, and it is loud.
    try:
        from app.utils.inbox import unread_count
        n = unread_count()
        if n:
            items.append({"key": "unread_messages", "module": "messages",
                          "icon": "chat-dots", "severity": "danger", "count": n,
                          "endpoint": "messages.inbox", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # A result the clinic asked for came back and nobody has read it. The
    # doctor otherwise meets it only by opening that child's visit — and the
    # child is not coming in today, which was the point of ordering it here.
    try:
        from app.utils.results_inbox import arrived_count
        n = arrived_count()
        if n:
            items.append({"key": "results_arrived", "module": "visits",
                          "icon": "file-earmark-medical", "severity": "danger",
                          "count": n, "endpoint": "visits.results", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # A family asked for a paper from its page outside (PARENTS_ONLINE_PLAN
    # أ-٥) and it is still waiting.
    try:
        from app.utils import parents_requests
        n = parents_requests.waiting_count() if parents_requests.any_on() else 0
        if n:
            items.append({"key": "parents_requests", "module": "patients",
                          "icon": "envelope-paper", "severity": "warning",
                          "count": n, "endpoint": "patients.parents_requests", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # A family wrote «بوابة الأهل» on WhatsApp and the program could not send
    # the page on its own (أ-١٨): a person sends it or closes it.
    try:
        from app.utils import parents_link_ask
        if parents_link_ask.mode() != "off":
            n = parents_link_ask.waiting_count()
            if n:
                items.append({"key": "parents_link_asks", "module": "patients",
                              "icon": "link-45deg", "severity": "warning",
                              "count": n, "endpoint": "patients.parents_requests",
                              "kwargs": {"_anchor": "link-asks"}})
    except Exception:  # noqa: BLE001
        pass

    # A family asked the doctor from its page (أ-١٣) and nobody has answered.
    # Counted while the clinic offers it (the switch is read with every page,
    # so an off clinic pays nothing); once it is off, the patients list still
    # shows what was sent before.
    try:
        from app.utils import parents_questions
        if parents_questions.on() and parents_questions.module_on():
            n = parents_questions.waiting_count()
            if n:
                items.append({"key": "parents_questions", "module": "visits",
                              "capability": "patient_medical",
                              "icon": "chat-left-text", "severity": "warning",
                              "count": n, "endpoint": "patients.parents_questions", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # The lab's released results waiting for a doctor before they go to the
    # family (LAB_GLAB360_PLAN.md م-٤) — only while the clinic sends them.
    try:
        from app.utils import lab_share
        n = lab_share.to_see_count() if lab_share.on() else 0
        if n:
            items.append({"key": "lab_results_to_see", "module": "visits",
                          "icon": "send-check", "severity": "warning",
                          "count": n, "endpoint": "labs.results_to_see", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # The free-reply window shuts 24 hours after the family last wrote. Nobody
    # is watching the inbox at eleven at night, which is when it closes.
    try:
        from app.utils.results_inbox import closing_windows
        n = len(closing_windows())
        if n:
            items.append({"key": "window_closing", "module": "messages",
                          "icon": "hourglass-bottom", "severity": "warning",
                          "count": n, "endpoint": "messages.inbox",
                          "kwargs": {"view": "open"}})
    except Exception:  # noqa: BLE001
        pass

    # Meta answered on a WhatsApp template (wa_meta_templates.maybe_follow):
    # approved ones send themselves from now on; a rejected one needs a look.
    try:
        from app.utils import wa_meta_templates
        told = wa_meta_templates.news()
        if told["rejected"]:
            items.append({"key": "wa_templates_rejected", "module": "messages",
                          "icon": "x-octagon", "severity": "warning",
                          "count": len(told["rejected"]), "endpoint": "messages.occasions",
                          "kwargs": {"_anchor": "meta-templates"}})
        if told["approved"]:
            items.append({"key": "wa_templates_approved", "module": "messages",
                          "icon": "patch-check", "severity": "info",
                          "count": len(told["approved"]), "endpoint": "messages.occasions",
                          "kwargs": {"_anchor": "meta-templates"}})
    except Exception:  # noqa: BLE001
        pass

    # A doctor wrote to the clinic that they will not be there: a person
    # checks the days the program read (utils/doctor_note).
    try:
        from app.utils import doctor_note
        n = doctor_note.count() if doctor_note.enabled() else 0
        if n:
            items.append({"key": "doctor_notes", "module": "appointments",
                          "icon": "chat-square-text", "severity": "warning",
                          "count": n, "endpoint": "appointments.doctor_notes", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # Families moved by a doctor's apology whose kept time ran out: the desk
    # calls them first (utils/apology). Not asked while the apology is off
    # (its default): the feed is a fixed number of reads
    # (tests/test_performance.py), and a switched-off part costs none.
    try:
        from app.utils import apology
        n = apology.released_count() if apology.mode() != "off" else 0
        if n:
            items.append({"key": "apology_rebook", "module": "appointments",
                          "icon": "telephone-outbound", "severity": "warning",
                          "count": n, "endpoint": "appointments.rebook", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    try:
        from app.models import StoreItem
        low = sum(1 for i in StoreItem.query.filter_by(is_active=True).all() if i.is_low)
        if low:
            items.append({"key": "low_stock", "module": "inventory",
                          "icon": "box-seam", "severity": "warning", "count": low,
                          "endpoint": "inventory.store", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    try:
        # A file on hold with a booking today or a bed now — somebody will be
        # asked about it before the day is out (`utils/patient_flags`).
        from app.utils import patient_flags as _flags
        n = len(_flags.held_today())
        if n:
            items.append({"key": "holds_today", "module": "patients",
                          "icon": "exclamation-octagon", "severity": "danger",
                          "count": n, "endpoint": "patients.holds", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    try:
        # Contracts ending inside the clinic's reminder window **with no
        # renewal made** — one whose next contract is ready has nothing left
        # to do and is not counted. And, louder, a contract that ended with
        # no renewal while members still carry valid cards: their children
        # are billed the cash price from that day (`utils/contract_renewal`).
        from app.utils import contract_renewal as _renewal
        ending, lapsed = _renewal.needing_attention(today)
        if lapsed:
            items.append({"key": "contracts_lapsed", "module": "finance",
                          "icon": "file-earmark-x", "severity": "danger",
                          "count": len(lapsed),
                          "endpoint": "finance.payers", "kwargs": {}})
        if ending:
            items.append({"key": "contracts_expiring", "module": "finance",
                          "icon": "file-earmark-text", "severity": "warning",
                          "count": len(ending),
                          "endpoint": "finance.payers", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    try:
        from sqlalchemy import or_ as _or

        from app.models import Patient
        from app.models.patient import own_phone_cutoff
        n = (Patient.query
             .filter(Patient.is_active.is_(True),
                     Patient.date_of_birth <= own_phone_cutoff(),
                     _or(Patient.own_phone.is_(None), Patient.own_phone == ""))
             .count())
        if n:
            # Points at the work list, not at a filtered patient list: the
            # complaint about this notification was that its only action was
            # reading the number off it.
            items.append({"key": "teens_no_phone", "module": "patients",
                          "icon": "telephone-plus", "severity": "info", "count": n,
                          "endpoint": "patients.phones", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    try:
        # Nobody on the file has a number at all. Worse than the one above and
        # it had no notification of its own — so a family the clinic simply
        # cannot contact was invisible until somebody needed to contact them.
        from app.utils.phonebook import unreachable
        n = len(unreachable())
        if n:
            items.append({"key": "no_contact", "module": "patients",
                          "icon": "telephone-x", "severity": "warning", "count": n,
                          "endpoint": "patients.phones", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # One read serves two bells: the manager's «طلبات استرداد مستنية» count
    # and, per requester, «اتوافق — سلّم الفلوس» (RECEPTION_MONEY_PLAN.md ر-٣).
    # The per-person part used to be its own query on *every* page, which put
    # the home page one over its ceiling (`tests/test_performance.py`); now it
    # rides this read and is kept beside the list, never inside it — the list
    # is shared by everybody logged in, and one person's refunds are theirs.
    handover = {}
    try:
        from app.extensions import db
        from app.models import RefundRequest
        rows = (db.session.query(RefundRequest.status, RefundRequest.requested_by)
                .filter(db.or_(RefundRequest.status == "pending",
                               db.and_(RefundRequest.status == "approved",
                                       RefundRequest.handed_at.is_(None),
                                       RefundRequest.payment_id.isnot(None))))
                .all())
        n = sum(1 for st, _who in rows if st == "pending")
        for st, who in rows:
            if st == "approved" and who:
                handover[who] = handover.get(who, 0) + 1
        if n:
            items.append({"key": "refund_requests", "module": "finance",
                          "icon": "arrow-counterclockwise", "severity": "warning",
                          "count": n, "endpoint": "finance.refund_requests",
                          "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass
    _HANDOVER_NEXT["v"] = handover
    try:
        from app.utils import rating_bell
        _RATINGS_NEXT["v"] = rating_bell.recent()
    except Exception:  # noqa: BLE001
        _RATINGS_NEXT["v"] = []
    try:
        from app.utils import discount_approval
        _DISCOUNTS_NEXT["v"] = (discount_approval.bell_rows()
                                if discount_approval.on() else (0, {}))
    except Exception:  # noqa: BLE001
        _DISCOUNTS_NEXT["v"] = (0, {})

    # --- vaccines due + birthdays this week ------------------------------
    # Computed with a handful of bulk queries instead of a per-patient plan
    # build, so it stays cheap even with thousands of patients on the books.
    try:
        from sqlalchemy import or_

        from app.models import Patient, PatientVaccine, Vaccine
        from app.utils.vaccines import DUE_WINDOW_DAYS, add_months

        # Dose schedule per vaccine (default brand) — small, loaded once.
        schedule = {}
        for v in Vaccine.query.order_by(Vaccine.sort_order).all():
            brand = v.default_brand
            if brand is None:
                continue
            schedule[v.id] = [(d.dose_number, d.age_months) for d in brand.doses]

        # Every given dose, grouped by patient: {patient_id: {(vaccine_id, dose_number)}}.
        given = {}
        gq = (PatientVaccine.query
              .filter(or_(PatientVaccine.event_type == "given",
                          PatientVaccine.event_type.is_(None)))
              .with_entities(PatientVaccine.patient_id,
                             PatientVaccine.vaccine_id,
                             PatientVaccine.dose_number))
        for pid, vid, dnum in gq.all():
            given.setdefault(pid, set()).add((vid, dnum))

        vac_due = 0
        birthdays = 0
        cutoff = today + timedelta(days=DUE_WINDOW_DAYS)
        bday_end = today + timedelta(days=BIRTHDAY_AHEAD_DAYS)
        rows = (Patient.query.filter_by(is_active=True)
                .with_entities(Patient.id, Patient.date_of_birth).all())
        for pid, dob in rows:
            if dob:
                try:
                    bd = dob.replace(year=today.year)
                    if bd < today:
                        bd = bd.replace(year=today.year + 1)
                    if today <= bd <= bday_end:
                        birthdays += 1
                except ValueError:  # Feb 29
                    pass
                # Only chase courses started here (≥1 dose given) — a vaccine we
                # never gave may well have been taken at a government unit.
                gset = given.get(pid)
                if gset:
                    started_vids = {vid for vid, _ in gset}
                    patient_due = False
                    for vid in started_vids:
                        for dnum, age_m in schedule.get(vid, ()):
                            if (vid, dnum) not in gset and add_months(dob, age_m) <= cutoff:
                                patient_due = True
                                break
                        if patient_due:
                            break
                    if patient_due:
                        vac_due += 1
        if vac_due:
            items.append({"key": "vaccines_due", "module": "vaccinations",
                          "icon": "shield-exclamation", "severity": "warning", "count": vac_due,
                          "endpoint": "vaccinations.reminders", "kwargs": {}})
        if birthdays:
            # The desk, not the settings hub. The birthdays are on both, but
            # the hub now needs ``messages_setup`` — so a receptionist
            # following this bell used to land on a 403 for a thing they are
            # perfectly entitled to act on.
            items.append({"key": "birthdays", "module": "messages",
                          "icon": "balloon", "severity": "info", "count": birthdays,
                          "endpoint": "messages.desk", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # WhatsApp through Meta past 80% of the month's budget, or past all of it
    # (CONNECTHUB_PLAN §14). For the admin, and the doctors unless the clinic
    # said the admin alone (``roles``).
    try:
        from app.utils import wa_costs

        cfg = wa_costs.config()
        state = wa_costs.budget_state(cfg) if cfg["budget"] else None
        if state and state["level"] != "ok":
            alert = {"key": "wa_budget_" + state["level"], "icon": "cash-stack",
                     "severity": "danger" if state["level"] == "over" else "warning",
                     "count": state["percent"], "kwargs": {}}
            # The admin opens the costs screen from it. A doctor has no
            # customer-service module, so theirs only tells them, and opens
            # the dashboard.
            items.append(dict(alert, module="messages", capability="messages_setup",
                              endpoint="messages.costs"))
            if cfg["notify"] == "admin_doctor":
                items.append(dict(alert, module="dashboard", roles=["doctor"],
                                  endpoint="main.dashboard"))
    except Exception:  # noqa: BLE001
        pass

    # Complaints waiting for somebody: new ones nobody has spoken to yet, and
    # any past the clinic's timeframe. In the shared list — one count for the
    # whole clinic, worked out with the rest — and shown only to whoever can
    # handle them (``capability``).
    try:
        from app.utils.complaint_cases import open_counts

        from app.utils.facility import module_enabled

        c = open_counts()
        if c["attention"] and module_enabled("complaints"):
            items.append({"key": "complaints", "module": "dashboard",
                          "capability": "complaints_manage", "icon": "megaphone",
                          "severity": "danger" if c["late"] else "warning",
                          "count": c["attention"], "endpoint": "complaints.index",
                          "kwargs": {"view": "late"} if c["late"] else {}})
    except Exception:  # noqa: BLE001
        pass

    # Incident reports nobody has picked up, and the serious ones — QPI.10
    # (d): what needs management at once is told at once, to whoever reviews.
    try:
        from app.utils.incidents import open_counts as incident_counts

        from app.utils.facility import module_enabled

        c = incident_counts()
        if c["attention"] and module_enabled("quality"):
            items.append({"key": "incidents", "module": "dashboard",
                          "capability": "incident_manage", "icon": "exclamation-triangle",
                          "severity": "danger" if c["serious"] else "warning",
                          "count": c["attention"], "endpoint": "incidents.index",
                          "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # An organism the laboratory marks alert has grown and infection control
    # has not answered yet — told the moment the lab reports it, preliminary
    # or final, to whoever holds ``infection_control`` (`utils/ipc`).
    try:
        from app.utils.ipc import open_count as ipc_open

        from app.utils.facility import module_enabled

        n = ipc_open()
        if n and module_enabled("ipc"):
            items.append({"key": "ipc_alerts", "module": "dashboard",
                          "capability": "infection_control", "icon": "shield-exclamation",
                          "severity": "danger", "count": n,
                          "endpoint": "ipc.index", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # A suspected notifiable disease not yet reported (GAHAR IPC.18 ev. 2) —
    # the law's clock, so it rings until somebody records the report.
    try:
        from app.models import DiseaseReport

        from app.utils.facility import module_enabled

        n = (DiseaseReport.query.filter(DiseaseReport.reported_on.is_(None))
             .count() if module_enabled("ipc") else 0)
        if n:
            items.append({"key": "disease_reports", "module": "dashboard",
                          "capability": "infection_control", "icon": "send-exclamation",
                          "severity": "danger", "count": n,
                          "endpoint": "ipc.disease_reports", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # The pharmacy's open counts in one read (GAHAR MMS.08, MMS.16 ev. 4,
    # MMS.03 ev. 6, MMS.05 ev. 4): a recall still open, an adverse reaction
    # not yet reported nationally, a shortage announced to prescribers, and
    # an emergency cart used and not yet restocked — whose lateness is read
    # against the hospital's hours only when there is one. One query, because
    # the bell's rebuild is a fixed cost (`test_performance`).
    try:
        from app.extensions import db
        from app.models import AdverseReaction, CartUse, DrugRecall, DrugShortage
        from app.utils.facility import module_enabled

        if module_enabled("pharmacy"):
            recalls, adr, short, carts = db.session.query(
                db.session.query(db.func.count(DrugRecall.id))
                .filter(DrugRecall.closed_at.is_(None)).scalar_subquery(),
                db.session.query(db.func.count(AdverseReaction.id))
                .filter(AdverseReaction.reported_at.is_(None)).scalar_subquery(),
                db.session.query(db.func.count(DrugShortage.id))
                .filter(DrugShortage.ended_at.is_(None)).scalar_subquery(),
                db.session.query(db.func.count(CartUse.id))
                .filter(CartUse.replaced_at.is_(None)).scalar_subquery()).one()
            if carts:
                from app.utils.emergency_cart import late_count

                late = late_count()
                if late:
                    items.append({"key": "carts_late", "module": "beds",
                                  "icon": "heart-pulse", "severity": "danger",
                                  "count": late, "endpoint": "med_storage.carts_board",
                                  "kwargs": {}})
            if recalls:
                items.append({"key": "drug_recalls", "module": "pharmacy",
                              "icon": "arrow-counterclockwise", "severity": "danger",
                              "count": recalls, "endpoint": "med_storage.recalls", "kwargs": {}})
            if adr:
                items.append({"key": "adr_unreported", "module": "pharmacy",
                              "icon": "exclamation-diamond", "severity": "warning",
                              "count": adr, "endpoint": "pharmacy.adr_board", "kwargs": {}})
            if short:
                items.append({"key": "drug_shortages", "module": "dashboard",
                              "capability": "medication_order", "icon": "exclamation-octagon",
                              "severity": "warning", "count": short,
                              "endpoint": "prescriptions.shortages", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # The newest backup failed its check (`backups.verify_backup`): read from
    # the label kept beside it, never by opening the archive here. Under
    # `settings`, which is admin-only — it is theirs to take another copy.
    try:
        from app.utils.backups import newest_check
        _name, check = newest_check()
        if check and not check.get("ok"):
            items.append({"key": "backup_broken", "module": "settings",
                          "icon": "safe", "severity": "danger", "count": 1,
                          "endpoint": "settings.data_tools",
                          "kwargs": {"_anchor": "backup"}})
    except Exception:  # noqa: BLE001
        pass

    # The copy off this machine stopped, and the monthly restore test failed
    # or stopped running (SECURITY_PLAN أ-١). Small state files, never an
    # archive opened here.
    try:
        from app.utils.backups import drill_alarm, offsite_overdue
        if offsite_overdue():
            items.append({"key": "backup_offsite_late", "module": "settings",
                          "icon": "hdd-network", "severity": "danger", "count": 1,
                          "endpoint": "settings.data_tools",
                          "kwargs": {"_anchor": "offsite"}})
        if drill_alarm():
            items.append({"key": "backup_drill_bad", "module": "settings",
                          "icon": "clipboard-x", "severity": "danger", "count": 1,
                          "endpoint": "settings.data_tools",
                          "kwargs": {"_anchor": "drill"}})
    except Exception:  # noqa: BLE001
        pass

    # The owner's file on the server changed (SECURITY_PLAN أ-٣). Under
    # `settings`, so administrators see it; it lands on the users list,
    # where the crown says who the owner is now.
    try:
        from app.utils.owner_lock import check as owner_lock_changed
        if owner_lock_changed():
            items.append({"key": "owner_lock_changed", "module": "settings",
                          "icon": "shield-exclamation", "severity": "danger",
                          "count": 1, "endpoint": "users.index", "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # The sign-in log's alerts for the administrators (SECURITY_PLAN أ-٥ (٤)):
    # wrong passwords in a burst, a desk locked out, a new device, a sign-in
    # after hours — one query over the last day.
    try:
        from app.utils.security_alerts import items as security_items
        items.extend(security_items())
    except Exception:  # noqa: BLE001
        pass

    # The emergency file that skips two-step sign-in is on the server
    # (SECURITY_PLAN أ-٤): red for as long as it is there.
    try:
        from app.utils.two_factor import bypassed
        if bypassed():
            items.append({"key": "two_factor_bypassed", "module": "settings",
                          "icon": "shield-slash", "severity": "danger",
                          "count": 1, "endpoint": "auth.two_factor_status",
                          "kwargs": {}})
    except Exception:  # noqa: BLE001
        pass

    # A newer version of the program, as the last launch found it. Read from
    # what was stored rather than asked here: see `updates.remembered`. Under
    # `settings`, which is admin-only — updating is not a receptionist's
    # decision, and a notice they cannot act on is noise.
    try:
        from app.utils.updates import remembered
        if remembered():
            # Lands on the settings tab, not on `/update`. There is one
            # place a person *looks* at the version — what is installed, what
            # is new, whether to ask at launch — and `/update` is the place
            # they *act*, reached from there with its own confirmation. The
            # bell used to point at the acting screen, which is how a clinic
            # ended up with half the facts on each of two screens.
            items.append({"key": "update_available", "module": "settings",
                          "icon": "arrow-up-circle", "severity": "info",
                          "count": 1, "endpoint": "settings.index",
                          "kwargs": {"_anchor": "update"}})
    except Exception:  # noqa: BLE001
        pass

    return items


def _all():
    """The bell's list, worked out at most once per ``_TTL`` for everybody.

    **One request refreshes it; the others do not wait for that.** Found by
    the load test (``tools/loadtest``): on a clinic two years old the list
    took seconds to work out, and when it went stale in the middle of a busy
    morning **every request that arrived in those seconds worked it out
    again, all at once** — eight people waited over a minute for a screen
    that takes a quarter of a second. So when it is stale, the first request
    to notice recomputes it and the rest are handed the list they already
    had, which is at most one refresh old — as it always was.

    With no list at all (the first request after a start, or after
    ``invalidate``), there is nothing to hand out, so the others wait for the
    one working it out instead of repeating its work.
    """
    data = _CACHE["data"]
    if data is not None and (time.time() - _CACHE["at"]) <= _TTL:
        return data
    if data is not None:
        if not _LOCK.acquire(blocking=False):
            return data
    else:
        _LOCK.acquire()
    try:
        # Somebody else may have finished it while this one waited.
        if (_CACHE["data"] is not None
                and (time.time() - _CACHE["at"]) <= _TTL):
            return _CACHE["data"]
        fresh = _compute()
        _CACHE["handover"] = _HANDOVER_NEXT.pop("v", {})
        _CACHE["ratings"] = _RATINGS_NEXT.pop("v", [])
        _CACHE["discounts"] = _DISCOUNTS_NEXT.pop("v", (0, {}))
        _CACHE["data"] = fresh
        _CACHE["at"] = time.time()
        return fresh
    finally:
        _LOCK.release()


def _dismissed_map(user):
    """Per-user record of dismissed alerts: {key: {'c': count, 'd': 'YYYY-MM-DD'}}."""
    import json

    from app.models import Setting

    raw = Setting.get(f"notif_dismiss:{user.id}")
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return {}


def dismiss(user, key):
    """Mark an alert as seen for this user, snapshotting its current count so it
    reappears only if new items show up later (and it auto-clears next day)."""
    import json

    from app.extensions import db
    from app.models import Setting

    if user is None or not getattr(user, "is_authenticated", False):
        return
    current = next((it["count"] for it in _all() if it["key"] == key), 0)
    data = _dismissed_map(user)
    data[key] = {"c": int(current or 0), "d": local_today().isoformat()}
    Setting.set(f"notif_dismiss:{user.id}", json.dumps(data))
    db.session.commit()


def dismiss_all(user):
    """Mark every currently-visible alert as seen for this user at once."""
    import json

    from app.extensions import db
    from app.models import Setting

    if user is None or not getattr(user, "is_authenticated", False):
        return
    today_s = local_today().isoformat()
    data = _dismissed_map(user)
    for it in _all():
        if not user.can_access(it["module"]):
            continue
        data[it["key"]] = {"c": int(it["count"] or 0), "d": today_s}
    Setting.set(f"notif_dismiss:{user.id}", json.dumps(data))
    db.session.commit()


def get_notifications(user):
    """Alerts visible to this user (filtered by module access + dismissals)."""
    if user is None or not getattr(user, "is_authenticated", False):
        return []
    dismissed = _dismissed_map(user)
    today_s = local_today().isoformat()
    out = []
    # Added here rather than in ``_compute`` because it is **this person's**
    # count, and that cache is one list shared by everybody logged in — a
    # per-doctor number in it would show one doctor another's money.
    #
    # And it is counted whatever the pop-up is set to: switching off the knock
    # must not empty the room. See ``app/utils/popups``.
    try:
        from app.utils.popups import pending_count

        waiting = pending_count(user)
        if waiting:
            out.append({"key": "refund_notices", "module": "dashboard",
                        "icon": "arrow-counterclockwise", "severity": "warning",
                        "count": waiting, "endpoint": "main.my_clinic",
                        "kwargs": {}})
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        pass
    # **«اتوافق — سلّم الفلوس»** (RECEPTION_MONEY_PLAN.md ر-٣): the refunds
    # this person asked for that a manager approved and nobody has handed
    # over. Per person — it is the requester's family at the counter — and
    # never dismissed from here: it goes when the desk presses «سلّمت الفلوس».
    try:
        if user.can_access("finance") or user.can("cashier"):
            _all()
            mine = _CACHE.get("handover", {}).get(user.id, 0)
            if mine:
                out.insert(0, {"key": "refund_approved", "module": "finance",
                               "icon": "cash-coin", "severity": "info",
                               "count": mine, "endpoint": "finance.cashier",
                               "kwargs": {}})
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        pass
    # Assessments the specialists sent for a doctor's approval
    # (ASSESSMENTS_PLAN.md ت-١) — per person, because only a doctor approves.
    try:
        from app.utils import assessments as asm

        if asm.may_approve(user) and asm.on():
            n = len(asm.waiting_for(user))
            if n:
                out.append({"key": "assessments_review", "module": "patients",
                            "icon": "patch-check", "severity": "warning",
                            "count": n, "endpoint": "assessments.review",
                            "kwargs": {}})
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        pass
    # **A critical lab value nobody has read**, for the doctors it is for —
    # whoever ordered it, the child's doctor, the stay's responsible doctor
    # and whoever the rota has on now. Per person for the same reason as the
    # refunds above, and never dismissed from here: it goes when a doctor
    # says they have read it, on the order itself.
    try:
        from app.utils.facility import module_enabled

        # A film or a device study can be critical too (ICD.19), so the bell
        # rings wherever any of the three rooms is on — `critical_for` only
        # ever answers for somebody a result is for.
        if any(module_enabled(m) for m in ("labs", "imaging")):
            from app.utils.lab_results import critical_for

            critical = critical_for(user)
            if critical:
                out.insert(0, {"key": "lab_critical", "module": "labs",
                               "icon": "exclamation-octagon",
                               "severity": "danger", "count": len(critical),
                               "endpoint": "labs.critical", "kwargs": {}})
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        pass
    # **Emergency papers**, per person: one given in my name while I was in
    # the building, and — for the doctors who may approve — an outside paper
    # no doctor of ours has seen yet. Neither is dismissed from here: they go
    # when somebody confirms or approves them on the child's page.
    try:
        from app.utils.facility import module_enabled

        if module_enabled("emergency") and user.can_access("emergency"):
            from app.utils import emergency_orders as eo

            mine = len(eo.awaiting_confirmation(user))
            if mine:
                out.insert(0, {"key": "er_confirm", "module": "emergency",
                               "icon": "file-earmark-medical",
                               "severity": "warning", "count": mine,
                               "endpoint": "emergency.confirmations",
                               "kwargs": {}})
            if user.can("medication_order") and eo.is_doctor(user):
                outside = len(eo.waiting_doctor())
                if outside:
                    out.insert(0, {"key": "er_outside", "module": "emergency",
                                   "icon": "hourglass-split",
                                   "severity": "danger", "count": outside,
                                   "endpoint": "emergency.confirmations",
                                   "kwargs": {}})
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        pass
    # Conversations nobody answered (CONNECTHUB_PLAN.md م٥): the holder's own
    # past the clinic's alert time, and — for a supervisor — every one past
    # the escalation time. Per person, so not in the shared list.
    try:
        from app.utils import routing

        if user.can_access("messages") and routing.config()["mode"] != "off":
            mine = routing.mine_late(user)
            if mine:
                out.insert(0, {"key": "conversations_mine_late", "module": "messages",
                               "icon": "chat-left-dots", "severity": "warning",
                               "count": mine, "endpoint": "messages.inbox",
                               "kwargs": {"view": "mine"}})
            over = routing.for_supervisor(user)
            if over:
                out.insert(0, {"key": "conversations_escalated", "module": "messages",
                               "icon": "alarm", "severity": "danger",
                               "count": over, "endpoint": "messages.inbox",
                               "kwargs": {"view": "open"}})
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        pass
    # **«وصل تقييم جديد»**: the ratings since this person last opened the
    # answers (``utils/rating_bell``) — red when one of them is low.
    try:
        from app.utils import rating_bell

        _all()
        item = rating_bell.bell_item(user, _CACHE.get("ratings") or [], dismissed)
        if item:
            out.insert(0, item)
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        pass
    # **«خصم مستني موافقة»**: a manager hears what waits; the person who
    # asked hears the answer until they open it (``utils/discount_approval``).
    try:
        _all()
        waiting, answers = _CACHE.get("discounts") or (0, {})
        from app.utils import discount_approval

        if waiting and discount_approval.notified(user):
            out.insert(0, {"key": "discount_requests", "module": "finance",
                           "icon": "percent", "severity": "warning",
                           "count": waiting, "endpoint": "finance.discount_requests",
                           "kwargs": {}})
        mine = answers.get(user.id, 0)
        if mine:
            out.insert(0, {"key": "discount_answered", "module": "finance",
                           "icon": "percent", "severity": "info",
                           "count": mine, "endpoint": "finance.discount_requests",
                           "kwargs": {}})
    except Exception:  # noqa: BLE001 — the bell never breaks a page
        pass
    for it in _all():
        if not user.can_access(it["module"]):
            continue
        # An alert for the holders of a capability, not of a module — the
        # complaints book belongs to whoever handles complaints.
        if it.get("capability") and not user.can(it["capability"]):
            continue
        # An alert for some roles only: the doctors' copy of the WhatsApp
        # budget warning — not for a doctor who already gets the admin's.
        if it.get("roles"):
            if user.role not in it["roles"] or user.is_admin:
                continue
            if it.get("key", "").startswith("wa_budget") and user.can_access("messages") \
                    and user.can("messages_setup"):
                continue
        seen = dismissed.get(it["key"])
        # Hide if dismissed today and nothing new has arrived since.
        if seen and seen.get("d") == today_s and (it["count"] or 0) <= seen.get("c", 0):
            continue
        out.append(it)
    return out
