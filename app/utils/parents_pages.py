"""The child's page outside the clinic — PARENTS_ONLINE_PLAN.md أ-٢.

What goes on it is built from the child's file each time, sealed here with
``parents_crypto`` and sent by ``parents_outside``. The family opens it with
the child's date of birth and the last four digits of a number the clinic
has registered for them; the hint they see is the relation and the first
three digits, nothing more.

On it, in this stage: the vaccines the child had (as recorded — the brand
given, never a guess), what is left of the courses begun here, the next
dose, the latest weight with its date, and the next appointment. The
child's own numbers only — whether to show any clinic-wide figures to
parents is still the owner's open question (plan §9).

A page is made only when a person presses «اعمل صفحة الأهل»: nothing about
a child leaves the clinic on its own.
"""
import hashlib
import json
from datetime import datetime, timedelta

from app.extensions import db
from app.utils import parents_crypto as pc
from app.utils import parents_outside as po


class NoNumber(ValueError):
    """No registered number to open the page with."""


def _phones(patient):
    """``[(phone, relation)]`` — the numbers the clinic registered for the
    child's family, primary contact first, without repeats."""
    out, seen = [], set()
    fam = getattr(patient, "family", None)
    parents = sorted(list(getattr(fam, "parents", None) or []),
                     key=lambda p: (not p.is_primary_contact, p.id or 0))
    for p in parents:
        rel = p.relation if p.relation in pc.RELATIONS else "other"
        for ph in (p.phone, p.phone_alt):
            d = pc.digits(ph)
            if len(d) >= 7 and d not in seen:
                seen.add(d)
                out.append((d, rel))
    d = pc.digits(getattr(patient, "own_phone", None))
    if len(d) >= 7 and d not in seen:
        out.append((d, "self"))
    return out


def _vaccines(patient):
    from app.utils.vaccines import SHUT, patient_plan

    out = {}
    for lang in ("ar", "en"):
        plan = patient_plan(patient, lang)
        given, left = [], []
        nxt = None
        for item in plan:
            vname = item["vaccine"].display_name(lang)
            for d in item["doses"]:
                if d["status"] == "done" and d.get("given_date"):
                    given.append((d["given_date"], vname, d["dose_number"], d.get("brand_name") or ""))
                elif (item.get("started") and d["status"] not in SHUT
                      and d.get("event_type") != "refused" and d["status"] != "done"):
                    when = None if d.get("stale_date") else d.get("due_date")
                    left.append((when or "9999", vname, d["dose_number"], when or d.get("age_label") or ""))
        given.sort()
        left.sort()
        # The next dose is the earliest of what is left that has a date — a
        # course begun here, not a suggestion from the age.
        for when, vname, n, _ in left:
            if when != "9999":
                nxt = (when, vname, n)
                break
        out[lang] = {"given": given, "left": left, "next": nxt}
    return out


def payload(patient):
    """The page as the family's phone will draw it."""
    from app.models import Appointment
    from app.utils.dosing import latest_weight_record
    from app.utils.clock import local_today

    v = _vaccines(patient)
    ar, en = v["ar"], v["en"]
    cards = [{"label": "جرعات اتاخدت", "label_en": "Doses given", "value": str(len(ar["given"]))}]
    if ar["next"]:
        cards.append({"label": "الجرعة الجاية", "label_en": "Next dose",
                      "value": f"{ar['next'][1]} ({ar['next'][2]}) · {ar['next'][0]}",
                      "value_en": f"{en['next'][1]} ({en['next'][2]}) · {en['next'][0]}"})
    w = latest_weight_record(patient)
    if w is not None and w.weight_kg:
        cards.append({"label": "آخر وزن", "label_en": "Last weight",
                      "value": f"{w.weight_kg:g} كجم · {w.record_date.isoformat()}",
                      "value_en": f"{w.weight_kg:g} kg · {w.record_date.isoformat()}"})
    appt = (Appointment.query.filter(Appointment.patient_id == patient.id,
                                     Appointment.appt_date >= local_today(),
                                     Appointment.status == "scheduled")
            .order_by(Appointment.appt_date, Appointment.appt_time).first())
    if appt is not None:
        when = f"{appt.appt_date.isoformat()} {appt.appt_time.strftime('%H:%M')}"
        cards.append({"label": "الميعاد الجاي", "label_en": "Next appointment", "value": when})
    sections = [{
        "title": "💉 التطعيمات اللي اتاخدت", "title_en": "💉 Vaccines given",
        "rows": [[d, f"{n} ({k})", b] for d, n, k, b in ar["given"]],
        "rows_en": [[d, f"{n} ({k})", b] for d, n, k, b in en["given"]],
        "note": "" if ar["given"] else "مفيش جرعات متسجّلة في العيادة لسه.",
        "note_en": "" if en["given"] else "No doses recorded at the clinic yet."}]
    if ar["left"]:
        sections.append({
            "title": "📅 الباقي من التطعيمات اللي بدأت في العيادة",
            "title_en": "📅 What is left of the courses begun at the clinic",
            "rows": [[w2, f"{n} ({k})"] for _, n, k, w2 in ar["left"]],
            "rows_en": [[w2, f"{n} ({k})"] for _, n, k, w2 in en["left"]],
            "note": "المواعيد دي تقريبية، والعيادة هي اللي بتأكدها.",
            "note_en": "These dates are approximate; the clinic confirms them."})
    for c in cards:
        c.setdefault("value_en", c["value"])
    return {"name": patient.full_name, "updated": local_today().isoformat(),
            "cards": cards, "sections": sections}


def page_for(patient, kind="p", ref_id=None, ref_kind=None):
    from app.models import ParentPage

    return (ParentPage.query.filter_by(patient_id=patient.id, kind=kind, ref_id=ref_id,
                                       ref_kind=ref_kind, stopped_at=None)
            .order_by(ParentPage.id.desc()).first())


def link(page, source=None):
    """The page's link; ``source`` (``qr-rx``, ``wa`` …) goes before the
    ``#`` so the Worker can count where it was opened from (plan §3-ز) — it
    is never part of the key."""
    base = po.base_url()
    if not base:
        return None
    tag = f"?s={source}" if source else ""
    return f"{base}/{page.kind}/{page.page_id}{tag}#{page.link_key}"


def _put(patient, kind, ref_id, body, user=None, force=False, ref_kind=None):
    """Seal ``body`` for the family's numbers and put it at the page for
    (``kind``, ``ref_id``), made the first time. Returns the ParentPage."""
    from app.models import ActivityLog, ParentPage

    phones = _phones(patient)
    if not phones:
        raise NoNumber()
    page = page_for(patient, kind, ref_id, ref_kind)
    if page is None:
        page = ParentPage(patient_id=patient.id, kind=kind, ref_id=ref_id, ref_kind=ref_kind,
                          page_id=pc.new_page_id(), link_key=pc.new_link_key(),
                          created_by=getattr(user, "id", None))
        db.session.add(page)
    dob = patient.date_of_birth.isoformat()
    digest = hashlib.sha256(json.dumps([body, dob, phones, po.keep_days()], ensure_ascii=False,
                                       sort_keys=True).encode()).hexdigest()
    now = datetime.utcnow()
    if (not force and page.digest == digest and page.expires_at
            and page.expires_at - now > timedelta(days=po.keep_days() / 2)):
        return page
    exp = now + timedelta(days=po.keep_days())
    rec = pc.seal(page.page_id, page.link_key, body,
                  [pc.secret_for(dob, ph) for ph, _ in phones],
                  exp=int(exp.timestamp()), hints=[pc.hint_for(ph, rel) for ph, rel in phones])
    status, data = po._call("PUT", f"/api/{page.kind}/{page.page_id}", rec)
    if status == 401:
        raise po.OutsideError("key_mismatch")
    if status != 200:
        raise po.OutsideError(f"upload_refused ({status} {data.get('error', '')})")
    page.digest, page.uploaded_at, page.expires_at = digest, now, exp
    ActivityLog.record("parents_page.publish", user_id=getattr(user, "id", None), entity="patient",
                       entity_id=patient.id, detail=f"{page.kind}:{page.page_id}")
    db.session.commit()
    return page


def publish(patient, user=None, force=False):
    """Make or update the child's page; returns the ParentPage. Raises
    ``NoNumber`` or ``parents_outside.OutsideError``."""
    if not _phones(patient):
        raise NoNumber()
    return _put(patient, "p", None, payload(patient), user, force)


def stop(patient, user=None, kind="p", ref_id=None):
    from app.models import ActivityLog

    page = page_for(patient, kind, ref_id)
    if page is None:
        return False
    status, _ = po._call("DELETE", f"/api/{page.kind}/{page.page_id}")
    if status == 401:
        raise po.OutsideError("key_mismatch")
    page.stopped_at, page.stopped_by = datetime.utcnow(), getattr(user, "id", None)
    ActivityLog.record("parents_page.stop", user_id=getattr(user, "id", None), entity="patient",
                       entity_id=patient.id, detail=f"{page.kind}:{page.page_id}")
    db.session.commit()
    return True


# ---------------------------------------------------- one prescription (أ-٣)
def _rx_line(item, lang):
    parts = [item.dose, item.frequency, item.duration]
    line = " · ".join(p.strip() for p in parts if p and p.strip())
    if item.prn_reason:
        line = f"{line} · {'عند اللزوم' if lang == 'ar' else 'as needed'}: {item.prn_reason}".strip(" ·")
    if item.instructions:
        line = f"{line} — {item.instructions}" if line else item.instructions
    return line


def rx_payload(rx):
    """The prescription as written — the lines that print, in the doctor's
    own words; nothing worked out or added here."""
    from app.utils.clock import local_today

    printed = [it for it in rx.items if it.printed]
    doctor_ar = rx.doctor.doctor_print_name("ar") if rx.doctor else ""
    doctor_en = rx.doctor.doctor_print_name("en") if rx.doctor else doctor_ar
    cards = [{"label": "تاريخ الروشتة", "label_en": "Date", "value": rx.rx_date.isoformat()}]
    if doctor_ar:
        cards.append({"label": "الدكتور", "label_en": "Doctor", "value": doctor_ar,
                      "value_en": doctor_en})
    if rx.diagnosis:
        cards.append({"label": "التشخيص", "label_en": "Diagnosis", "value": rx.diagnosis})
    for c in cards:
        c.setdefault("value_en", c["value"])
    sections = [{
        "title": "💊 الأدوية", "title_en": "💊 Medicines",
        "rows": [[it.drug_name, _rx_line(it, "ar")] for it in printed],
        "rows_en": [[it.drug_name, _rx_line(it, "en")] for it in printed],
        "note": "" if printed else "مفيش أدوية في الروشتة دي.",
        "note_en": "" if printed else "No medicines on this prescription."}]
    if rx.notes:
        sections.append({"title": "📝 ملاحظات الدكتور", "title_en": "📝 Doctor's notes",
                         "rows": [[rx.notes]], "rows_en": [[rx.notes]], "note": "", "note_en": ""})
    return {"name": rx.patient.full_name, "updated": local_today().isoformat(),
            "cards": cards, "sections": sections}


def publish_rx(rx, user=None, force=False):
    """The prescription's own page (``rx``). Raises ``NoNumber`` or
    ``parents_outside.OutsideError``."""
    if not _phones(rx.patient):
        raise NoNumber()
    return _put(rx.patient, "rx", rx.id, rx_payload(rx), user, force)


def whatsapp_text(patient, page, lang="ar"):
    """The message that carries the link — and never the secret."""
    from app.models import Setting

    clinic = (Setting.get("clinic_name_ar") if lang == "ar" else None) or Setting.get("clinic_name") or ""
    if lang == "ar":
        return (f"صفحة {patient.full_name} في {clinic}: {link(page)}\n"
                "افتحوها بتاريخ ميلاد الطفل وآخر ٤ أرقام من رقم الموبايل المسجّل في العيادة.")
    return (f"{patient.full_name}'s page at {clinic}: {link(page)}\n"
            "Open it with the child's date of birth and the last 4 digits of the mobile registered at the clinic.")


# ------------------------------------------- a report or results (أ-٣ب)
def publish_doc(patient, ref_kind, ref_id, title, doc_ar, doc_en=None, user=None):
    """A report the clinic already makes as a page of its own (an approved
    assessment, lab results the doctor has seen) put on the parents' site as
    ``r``: shown inside the family's page in a sandboxed frame. Raises
    ``NoNumber`` or ``parents_outside.OutsideError``."""
    from app.utils.clock import local_today

    if not _phones(patient):
        raise NoNumber()
    body = {"name": title, "updated": local_today().isoformat(), "cards": [],
            "sections": [], "doc": doc_ar, "doc_en": doc_en or doc_ar}
    return _put(patient, "r", ref_id, body, user, force=True, ref_kind=ref_kind)


def station_link(patient, ref_kind, ref_id, title, make_docs, user=None):
    """The family's link to the report on the parents' site — or None when
    the site is not set up, the family has no number, or it did not answer;
    the caller then sends the way it did before. ``make_docs`` returns
    ``(doc_ar, doc_en)`` and is only called when the site is set up."""
    import logging

    if not po.configured() or patient is None or not _phones(patient):
        return None
    try:
        doc_ar, doc_en = make_docs()
        return link(publish_doc(patient, ref_kind, ref_id, title, doc_ar, doc_en, user), "wa")
    except po.OutsideError as exc:
        logging.getLogger(__name__).info("parents report page: %s", exc)
        return None
