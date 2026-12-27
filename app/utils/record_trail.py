"""Who changed or deleted a medical record, and putting a deletion back
(SECURITY_PLAN أ-٥ (٥)).

Asked as «سجل التعديل والحذف للسجلات الطبية: الحذف تعليم ويرجع بزرار للمدير،
وجدول تدقيق بيتضاف ليه بس، فيه كل خانة قبل/بعد». Held here:

* one hook on the session, so every screen that edits or deletes one of
  ``WATCHED`` is covered — the ones there today and the ones added later —
  without each route remembering to log;
* an edit keeps each changed field before and after (bookkeeping fields such
  as ``updated_at`` left out); a save that changed nothing keeps nothing;
* a deletion keeps every column of every row that went in the same save (a
  prescription and its items), so «رجّعه» puts them back with the same ids
  and all their data, and the screens that showed them show them again;
* the trail is only ever added to (``models/record_trail.py`` refuses an
  update or a delete), and a restore is a row of its own.

The record really leaves its table: the screens, the reports and the
statistics that read those tables stay exactly as they were, which is what
«تعليم» would otherwise have had to change in every one of them.
"""
import base64
import json
import uuid
from datetime import date, datetime, time
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy import inspect

from app.extensions import db

# The medical records, by table. What goes with one of them in the same
# deletion is kept too, whatever its table.
WATCHED = ("patients", "patient_problems", "consents", "visits", "diagnoses",
           "visit_medications", "visit_investigations", "patient_attachments",
           "vital_signs", "growth_records", "prescriptions", "prescription_items",
           "prescription_investigations", "patient_vaccines")
# Bookkeeping, not what the doctor wrote: never an «edit» on its own.
_SKIP = {"updated_at", "qr_token", "family_auto", "share_token", "printed", "remote_key",
         "needs_asked_by", "archive_exempt_by", "linked_by", "dispensed_by", "queried_by"}
_SKIP_BY_TABLE = {"visits": {"status"}}
# A lab or imaging request walks through many hands (sample, received,
# verified…): only what the doctor reads is an «edit» there.
_ONLY_BY_TABLE = {"visit_investigations": {
    "name", "name_en", "request_notes", "laterality", "urgent", "done_outside", "outside_place",
    "result_text", "result_comment", "result_value", "result_unit", "result_low", "result_high"}}
_NOT_KEPT = {"record_trail", "activity_log"}


def _skip(table, key):
    only = _ONLY_BY_TABLE.get(table)
    if only is not None:
        return key not in only
    return key in _SKIP or key.endswith("_at") or key in _SKIP_BY_TABLE.get(table, ())


def _plain(v):
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {"b64": base64.b64encode(bytes(v)).decode()}
    return v


def _back(col, v):
    """A kept value, as its column wants it."""
    if v is None:
        return None
    t = col.type
    if isinstance(t, sa.LargeBinary) and isinstance(v, dict):
        return base64.b64decode(v.get("b64") or "")
    if isinstance(t, sa.DateTime):
        return datetime.fromisoformat(v)
    if isinstance(t, sa.Date):
        return date.fromisoformat(v)
    if isinstance(t, sa.Time):
        return time.fromisoformat(v)
    if isinstance(t, sa.Numeric) and not isinstance(t, sa.Float):
        return Decimal(str(v))
    return v


def _row(obj):
    return {a.key: _plain(getattr(obj, a.key)) for a in inspect(obj).mapper.column_attrs}


def _patient_of(obj):
    table = obj.__table__.name
    if table == "patients":
        return obj.id
    pid = getattr(obj, "patient_id", None)
    if pid:
        return pid
    for rel in ("visit", "prescription"):
        parent = getattr(obj, rel, None) if hasattr(type(obj), rel) else None
        if parent is not None and getattr(parent, "patient_id", None):
            return parent.patient_id
    return None


def _who():
    from flask import has_request_context

    if not has_request_context():
        return None
    try:
        from flask_login import current_user

        return current_user.id if current_user and current_user.is_authenticated else None
    except Exception:  # noqa: BLE001 — no user is a fine answer here
        return None


def _changes(session, obj):
    """{field: [before, after]} for what really changed."""
    state = inspect(obj)
    table = obj.__table__.name
    out, unknown = {}, []
    for attr in state.mapper.column_attrs:
        key = attr.key
        if _skip(table, key):
            continue
        hist = state.attrs[key].history
        if not hist.has_changes():
            continue
        after = hist.added[0] if hist.added else None
        if hist.deleted:
            before = hist.deleted[0]
            if before == after:
                continue
            out[key] = [_plain(before), _plain(after)]
        else:
            unknown.append((attr, after))
    if unknown and state.identity:
        # Changed without having been read first: ask the table what it was.
        mapper = state.mapper
        cols = [a.columns[0] for a, _ in unknown]
        pk = mapper.primary_key[0]
        old = session.execute(sa.select(*cols).where(pk == state.identity[0])).first()
        for i, (attr, after) in enumerate(unknown):
            before = old[i] if old is not None else None
            if before != after:
                out[attr.key] = [_plain(before), _plain(after)]
    return out


def _keep(session):
    from app.models.record_trail import RecordTrail

    who = _who()
    deleted = [o for o in session.deleted if hasattr(o, "__table__")]
    watched = [o for o in deleted if o.__table__.name in WATCHED]
    if watched:
        batch = uuid.uuid4().hex
        # What went with something else in this deletion (a prescription's
        # items) is shown under it, not as a deletion of its own.
        here = {(o.__table__.name, _pk(o)) for o in deleted}
        heads = [o for o in watched if not _under(o, here)] or watched[:1]
        head_ids = {id(o) for o in heads}
        for obj in deleted:
            table = obj.__table__.name
            if table in _NOT_KEPT:
                continue
            session.add(RecordTrail(
                user_id=who, action="delete", entity=table, entity_id=_pk(obj),
                patient_id=_patient_of(obj), batch=batch, head=id(obj) in head_ids,
                data=json.dumps(_row(obj), ensure_ascii=False, default=str)))
    for obj in list(session.dirty):
        if not hasattr(obj, "__table__") or obj.__table__.name not in WATCHED:
            continue
        if obj in session.deleted or not session.is_modified(obj):
            continue
        changes = _changes(session, obj)
        if changes:
            session.add(RecordTrail(
                user_id=who, action="edit", entity=obj.__table__.name, entity_id=_pk(obj),
                patient_id=_patient_of(obj),
                data=json.dumps(changes, ensure_ascii=False, default=str)))


def _under(obj, here):
    for col in obj.__table__.columns:
        for fk in col.foreign_keys:
            v = getattr(obj, inspect(obj).mapper.get_property_by_column(col).key, None)
            if v is not None and (fk.column.table.name, v) in here:
                return True
    return False


def _pk(obj):
    ident = inspect(obj).identity
    return ident[0] if ident else getattr(obj, "id", None)


def install(db_):
    """Arm the trail on the application's session (once)."""
    from sqlalchemy import event

    if getattr(install, "_armed", False):
        return
    install._armed = True

    @event.listens_for(db_.session, "before_flush")
    def _trail(session, flush_context, instances):  # noqa: ARG001
        if not (session.deleted or session.dirty):
            return
        with session.no_autoflush:
            _keep(session)


# --------------------------------------------------------------- restore ---
class RestoreError(Exception):
    """Why a deletion can't come back: ``done``, ``taken`` or ``parent``."""


def _model_for(table):
    for m in db.Model.registry.mappers:
        if getattr(m.class_, "__tablename__", None) == table:
            return m.class_
    return None


def restored(batch):
    from app.models.record_trail import RecordTrail

    return RecordTrail.query.filter_by(batch=batch, action="restore").first()


def restore(batch, user_id):
    """Put every row of a deletion back, ids and all. Returns how many."""
    from sqlalchemy.exc import IntegrityError

    from app.models.record_trail import RecordTrail

    rows = RecordTrail.query.filter_by(batch=batch, action="delete").order_by(RecordTrail.id).all()
    if not rows:
        raise LookupError(batch)
    if restored(batch):
        raise RestoreError("done")
    pending = []
    coming = {(r.entity, r.entity_id) for r in rows}
    for r in rows:
        model = _model_for(r.entity)
        if model is None:
            raise RestoreError("parent")
        if r.entity_id is not None and db.session.get(model, r.entity_id) is not None:
            raise RestoreError("taken")
        kept = json.loads(r.data or "{}")
        values = {}
        for attr in inspect(model).column_attrs:
            if attr.key in kept:
                values[attr.key] = _back(attr.columns[0], kept[attr.key])
        pending.append((model, values))
    # What each row points at must be there, or come back with it — SQLite
    # wouldn't say, and a diagnosis with no visit is worse than none.
    with db.session.no_autoflush:
        for model, values in pending:
            mapper = inspect(model)
            for col in model.__table__.columns:
                for fk in col.foreign_keys:
                    v = values.get(mapper.get_property_by_column(col).key)
                    if v is None or (fk.column.table.name, v) in coming:
                        continue
                    there = db.session.execute(sa.select(fk.column).where(fk.column == v)).first()
                    if there is None:
                        raise RestoreError("parent")
    objs = [model(**values) for model, values in pending]
    head = next((r for r in rows if r.head), rows[0])
    try:
        with db.session.no_autoflush:
            for o in objs:
                db.session.add(o)
        db.session.flush()
    except IntegrityError as err:
        db.session.rollback()
        raise RestoreError("parent") from err
    db.session.add(RecordTrail(user_id=user_id, action="restore", entity=head.entity,
                               entity_id=head.entity_id, patient_id=head.patient_id,
                               batch=batch, data=json.dumps({"rows": len(objs)})))
    return len(objs)


# ---------------------------------------------------------------- screen ---
def label_of(entity, data):
    """A short line naming the record, from what was kept."""
    for key in ("full_name", "title", "name", "drug_name", "description", "diagnosis",
                "chief_complaint", "investigation_name", "file_name", "original_name"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()[:90]
    return ""
