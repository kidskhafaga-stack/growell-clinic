"""User management (admin only) — create, edit, enable/disable and delete."""
from flask import abort, flash, g, redirect, render_template, request, url_for
from flask_login import current_user

import re

from app.data_home import upload_dir
from app.blueprints.users import users_bp
from app.extensions import db
from app.i18n import t
from app.models import ActivityLog, Role, User
from app.models.permissions import GRANTABLE_MODULES, MODULES
from app.utils import owner_lock
from app.utils.decorators import admin_required, client_ip
from app.utils.access_audit import line as audit_line, role_snapshot, user_snapshot
from app.utils.paging import paginate
from app.utils.clock import local_today


def _titles():
    from app.blueprints.main.routes import PROFESSIONAL_TITLES

    return PROFESSIONAL_TITLES


def _roles():
    """Editable roles for dropdowns (ordered: system first, then custom)."""
    return Role.query.order_by(Role.is_system.desc(), Role.name).all()


def _owner_count(exclude=None):
    """How many institution owners exist (optionally excluding one user)."""
    q = User.query.filter_by(is_super_admin=True)
    if exclude is not None:
        q = q.filter(User.id != exclude)
    return q.count()


def _admin_role(role_name):
    """Whether a role name gives the administrator's powers."""
    rec = Role.query.filter_by(name=role_name).first()
    if rec is not None:
        return bool(rec.is_admin)
    return role_name == "admin"


def _active_admins(exclude=None):
    """Active administrators, developers' accounts left out."""
    names = {r.name for r in Role.query.filter_by(is_admin=True).all()} | {"admin"}
    q = User.query.filter(User.role.in_(names), User.is_active.is_(True),
                          User.is_vendor.is_(False))
    if exclude is not None:
        q = q.filter(User.id != exclude)
    return q.count()


def _owner_only():
    """SECURITY_PLAN أ-٣: refused on the server, whatever the screen shows."""
    if not current_user.is_owner:
        abort(403, description=t("owner.only_owner"))


def _has_records(user_id):
    """Whether anything in the clinic points at this person.

    Read from the database's own links to ``users``, so a table added next
    year is asked too. Somebody who wrote anything — a visit, a payment, a
    line in the activity log — is disabled rather than deleted: deleting
    them would leave those records pointing at nobody.
    """
    from sqlalchemy import select

    for table in db.metadata.sorted_tables:
        for col in table.columns:
            if not any(fk.column.table.name == "users" and fk.column.name == "id"
                       for fk in col.foreign_keys):
                continue
            try:
                hit = db.session.execute(
                    select(1).select_from(table).where(col == user_id).limit(1)
                ).first()
            except Exception:  # noqa: BLE001 - a table this database lacks
                db.session.rollback()
                continue
            if hit is not None:
                return True
    return False


def _last_login_ip_map(user_ids):
    """{user_id: last login IP} from the audit log (one query, no N+1)."""
    if not user_ids:
        return {}
    rows = (db.session.query(
                ActivityLog.user_id, ActivityLog.ip_address, ActivityLog.agent,
                db.func.max(ActivityLog.created_at))
            .filter(ActivityLog.action == "login",
                    ActivityLog.user_id.in_(user_ids))
            .group_by(ActivityLog.user_id).all())
    return {uid: (ip, agent) for uid, ip, agent, _ in rows}


@users_bp.route("/")
@admin_required
def index():
    users = User.query.order_by(User.created_at.desc()).all()
    last_ip = _last_login_ip_map([u.id for u in users])
    from app.utils.user_sessions import device

    return render_template("users/list.html", users=users, roles=_roles(),
                           last_ip=last_ip, seats=_seats(users), device=device,
                           security=_security_marks(users))


def _security_marks(users):
    """{user id: {"code": "on"/"missing"/None, "temporary": bool}} — the
    🔐 / ⚠️ / 🔑 beside each name (أ-٤), in one query."""
    from app.models import UserSecurity
    from app.utils import two_factor

    rows = {r.user_id: r for r in UserSecurity.query.filter(
        UserSecurity.user_id.in_([u.id for u in users] or [0]))}
    marks = {}
    for u in users:
        r = rows.get(u.id)
        on = bool(r and r.totp_secret and r.totp_enabled_at)
        marks[u.id] = {
            "code": "on" if on else ("missing" if two_factor.required_for(u) else None),
            "temporary": bool(r and r.password_temporary)}
    return marks


def _seats(users):
    """What the licence pays for against what is in use, or ``None``.

    Shown because the limit was otherwise invisible until somebody filled in
    a whole form and had it refused. A rule you only meet by breaking it is a
    rule the person experiences as a fault in the program.

    Empty when nothing is limited — an unlicensed build, or a licence sold
    without caps. A row reading "4 of unlimited" is noise on every screen it
    appears on, and an empty map is already falsy where the template asks.
    """
    from app.utils.licensing import limit

    active = [u for u in users if u.is_active]
    out = {}
    for key, used in (("users", len(active)),
                      ("doctors", sum(1 for u in active
                                      if User.sees_patients(u.role,
                                                            u.is_practitioner)))):
        allowed = limit(key)
        if allowed:
            out[key] = {"used": used, "allowed": allowed,
                        "full": used >= allowed}
    return out


# ----------------------------------------------------------- audit ---------
@users_bp.before_request
def _developer_account_is_the_owners():
    """The developer's account is the owner's to manage, in person — on
    every screen here that names one user.

    A plain administrator who could change its password could sign in as the
    developer inside a window the owner opened for somebody else, and the
    log would put their actions under the developer's name. So it is
    managed from the owner's own screen (settings → developer access) and
    refused here, for reading its form as much as for saving it.
    """
    target = (request.view_args or {}).get("user_id")
    if target is None or not current_user.is_authenticated:
        return None
    user = db.session.get(User, target)
    if user is not None and user.is_vendor and not current_user.is_owner_in_person:
        abort(403, description=t("support.owner_in_person"))
    return None


# Security-relevant actions worth surfacing as their own filter in the log.
AUDIT_ACTIONS = ["login", "login_failed", "login_disabled", "logout",
                 # The rest of the sign-in page (SECURITY_PLAN أ-٥ (٣)): a
                 # name locked out, the code right and wrong, a device
                 # signed out by somebody.
                 "login_locked", "login_2fa", "login_2fa_failed", "session.end",
                 # Too many wrong passwords from one device (SECURITY_PLAN
                 # أ-٢): a try refused while that desk waits its time out.
                 "login_device_locked", "settings.security",
                 # The developer's door (settings.support): the right
                 # password with the door shut, the sign-out when it closed,
                 # and the owner's own openings and closings.
                 "login_support_closed", "support_signed_out",
                 "support.open", "support.close", "support.account",
                 "support.password",
                 # A journal entry that could not be posted after the bill
                 # was saved — and the owner putting the ledger right.
                 "ledger.failed", "ledger.repair",
                 "user.create", "user.update", "user.delete",
                 # A password an administrator set for somebody, and one a
                 # person changed on their own profile — never the value.
                 "user.password", "profile.password",
                 "role.create", "role.update", "role.delete",
                 "user.capability_grant", "user.capability_revoke",
                 "patient.archive", "patient.restore", "patient.delete",
                 # A child's whole record leaving the building as a file.
                 "patient.fhir_export",
                 "appointment.booking_toggle",
                 "retention.rule", "retention.destroyed"]


@users_bp.route("/access")
@admin_required
def record_access():
    """`IMT.05` دليل ٣ و٥ — مين يقدر يقرا ملف الطفل، ووقّع إقرار السرّية.

    **محسوبة من نفس أسئلة الطرق** (`utils/record_access`)، مش مكتوبة —
    فما تقدرش تقول غير اللي البرنامج بيعمله فعلاً. وبتتطبع: المراجِع
    بيطلب الورقة.
    """
    from app.utils import record_access as access
    from app.utils.clock import local_now

    return render_template("users/access.html", rows=access.rows(),
                           areas=[key for key, _m, _c in access.AREAS],
                           unsigned=access.unsigned(),
                           now_text=local_now().strftime("%Y-%m-%d %H:%M"))


@users_bp.route("/<int:user_id>/confidentiality", methods=["POST"])
@admin_required
def confidentiality_signed(user_id):
    """الإقرار اتوقّع — **بتاريخ الورقة**، على نفس السطر اللي بيقول إنه ناقص."""
    from app.utils import record_access as access
    from app.utils.export import parse_date

    user = db.get_or_404(User, user_id)
    try:
        access.record_signature(user, on=parse_date(request.form.get("on")),
                                recorder=current_user)
    except ValueError:
        flash(t("access.future_date"), "error")
        return redirect(url_for("users.record_access"))
    db.session.commit()
    flash(t("access.signed_saved"), "success")
    return redirect(url_for("users.record_access"))


@users_bp.route("/retention")
@admin_required
def retention():
    """`IMT.07` — مدة الحفظ لكل نوع مستند، وإيه اللي عدّاها، ودفتر الإتلاف.

    **البرنامج ما بيمسحش حاجة من هنا.** الشاشة بتعدّ، والإتلاف بيتسجّل
    بإيد اللي عمله. وبتتطبع — المراجِع بيطلب «قايمة مدد الحفظ» ويشوف الدفتر.
    """
    from app.utils import retention as keep
    from app.utils.clock import local_now

    return render_template(
        "users/retention.html", rows=keep.overview(), unset=keep.unset(),
        log=keep.destructions(), guard=keep.safeguards(),
        kinds=keep.DOC_TYPES, other=keep.OTHER,
        years_min=keep.YEARS_MIN, years_max=keep.YEARS_MAX,
        now_text=local_now().strftime("%Y-%m-%d %H:%M"))


@users_bp.route("/retention/rule/<doc_type>", methods=["POST"])
@admin_required
def retention_rule(doc_type):
    from app.utils import retention as keep

    try:
        keep.set_rule(doc_type, (request.form.get("years") or "").strip(),
                      basis=request.form.get("basis"), user=current_user)
    except ValueError:
        flash(t("retention.bad_years", lo=keep.YEARS_MIN, hi=keep.YEARS_MAX),
              "error")
        return redirect(url_for("users.retention"))
    ActivityLog.record("retention.rule", user_id=current_user.id,
                       entity="retention", detail=doc_type,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("retention.saved"), "success")
    return redirect(url_for("users.retention"))


@users_bp.route("/retention/destroyed", methods=["POST"])
@admin_required
def retention_destroyed():
    """سطر في دفتر الإتلاف — **بيتضاف بس**. ما فيش طريق يمسح سطر."""
    from app.utils import retention as keep
    from app.utils.export import parse_date

    try:
        keep.record_destruction(
            parse_date(request.form.get("done_on")),
            request.form.get("doc_type"), request.form.get("what"),
            request.form.get("method"), witness=request.form.get("witness"),
            user=current_user)
    except ValueError as err:
        flash(t("retention.future" if str(err) == "future"
                else "retention.missing"), "error")
        return redirect(url_for("users.retention") + "#destroyed")
    ActivityLog.record("retention.destroyed", user_id=current_user.id,
                       entity="retention", detail=request.form.get("doc_type"),
                       ip_address=client_ip())
    db.session.commit()
    flash(t("retention.logged"), "success")
    return redirect(url_for("users.retention") + "#destroyed")


@users_bp.route("/audit")
@admin_required
def audit():
    """Security & activity audit trail: who did what, when and from where.
    Filterable by user and action; failed sign-ins are highlighted."""
    from datetime import datetime as _dt, time as _time, timedelta as _td

    from app.models.activity_log import LOGIN_ACTIONS, LOGIN_FLAGS
    from app.utils.clock import to_utc
    from app.utils.export import parse_date
    from app.utils.user_sessions import device

    action = (request.args.get("action") or "").strip()
    user_id = request.args.get("user_id", type=int)
    # The login log (SECURITY_PLAN أ-٥ (٣)) is this screen narrowed to the
    # sign-in page, with a flag and a date range on top.
    kind = "login" if request.args.get("kind") == "login" else ""
    flag = request.args.get("flag") or ""
    flag = flag if flag in LOGIN_FLAGS + ("failed",) else ""
    start, end = parse_date(request.args.get("start")), parse_date(request.args.get("end"))
    q = ActivityLog.query
    if action:
        q = q.filter(ActivityLog.action == action)
    if kind or flag:
        q = q.filter(ActivityLog.action.in_(LOGIN_ACTIONS))
    if flag == "failed":
        q = q.filter(ActivityLog.action.in_(("login_failed", "login_2fa_failed",
                                             "login_locked", "login_device_locked")))
    elif flag:
        q = q.filter(ActivityLog.action == "login", ActivityLog.detail.contains(flag))
    if user_id:
        q = q.filter(ActivityLog.user_id == user_id)
    # Dates are the clinic's days, the column is UTC.
    if start:
        q = q.filter(ActivityLog.created_at >= to_utc(_dt.combine(start, _time.min)))
    if end:
        q = q.filter(ActivityLog.created_at < to_utc(_dt.combine(end + _td(days=1), _time.min)))
    pagination = paginate(q.order_by(ActivityLog.created_at.desc()), default=50)
    # Failed sign-ins in the last 24h — a quick brute-force signal.
    from datetime import datetime, timedelta
    since = datetime.utcnow() - timedelta(hours=24)
    failed_24h = (ActivityLog.query
                  .filter(ActivityLog.action == "login_failed",
                          ActivityLog.created_at >= since).count())
    return render_template(
        "users/audit.html", entries=pagination.items, pagination=pagination,
        users=User.query.order_by(User.full_name).all(),
        actions=AUDIT_ACTIONS, action=action, user_id=user_id,
        failed_24h=failed_24h, kind=kind, flag=flag, flags=LOGIN_FLAGS,
        login_actions=LOGIN_ACTIONS,
        start=request.args.get("start") if start else "",
        end=request.args.get("end") if end else "", device=device)


# ---------------------------- edits and deletions of medical records ----
@users_bp.route("/record-trail")
@admin_required
def record_trail():
    """SECURITY_PLAN أ-٥ (٥): who edited or deleted a medical record, each
    field before and after, and «رجّعه» on a deletion."""
    import json

    from app.models import Patient, RecordTrail
    from app.utils import record_trail as rt

    kind = request.args.get("kind") or ""
    kind = kind if kind in ("edit", "delete", "restore") else ""
    patient_id = request.args.get("patient_id", type=int)
    q = RecordTrail.query.filter(RecordTrail.head.is_(True))
    if kind:
        q = q.filter(RecordTrail.action == kind)
    if patient_id:
        q = q.filter(RecordTrail.patient_id == patient_id)
    pagination = paginate(q.order_by(RecordTrail.id.desc()), default=50)
    rows = pagination.items
    pids = {r.patient_id for r in rows if r.patient_id}
    names = {p.id: p.display_name(getattr(g, "lang", "ar")) for p in Patient.query.filter(Patient.id.in_(pids)).all()} if pids else {}
    batches = [r.batch for r in rows if r.action == "delete" and r.batch]
    back = {}
    if batches:
        for b in RecordTrail.query.filter(RecordTrail.batch.in_(batches),
                                          RecordTrail.action == "restore").all():
            back[b.batch] = b
    went_with = {}
    if batches:
        for b, n in (db.session.query(RecordTrail.batch, db.func.count(RecordTrail.id))
                     .filter(RecordTrail.batch.in_(batches), RecordTrail.action == "delete",
                             RecordTrail.head.is_(False))
                     .group_by(RecordTrail.batch).all()):
            went_with[b] = n
    def _field(k):
        key = "mtrail.f." + k
        lbl = t(key)
        return k if lbl == key else lbl

    items = []
    for r in rows:
        data = json.loads(r.data or "{}")
        fields = ([(k, _field(k), pair[0], pair[1]) for k, pair in data.items()
                   if isinstance(pair, list) and len(pair) == 2] if r.action == "edit" else [])
        items.append({"row": r, "data": data, "fields": fields,
                      "label": rt.label_of(r.entity, data) if r.action == "delete" else "",
                      "patient": names.get(r.patient_id) if r.patient_id else None,
                      "back": back.get(r.batch), "with": went_with.get(r.batch, 0)})
    patient = db.session.get(Patient, patient_id) if patient_id else None
    return render_template("users/record_trail.html", items=items, pagination=pagination,
                           kind=kind, patient=patient)


@users_bp.route("/record-trail/<batch>/restore", methods=["POST"])
@admin_required
def record_trail_restore(batch):
    from app.utils import record_trail as rt

    # Back to the same view, built here — never a URL the browser sent.
    kind = request.form.get("kind")
    back = url_for("users.record_trail",
                   kind=kind if kind in ("edit", "delete", "restore") else None,
                   patient_id=request.form.get("patient_id", type=int) or None)
    try:
        n = rt.restore(batch, current_user.id)
    except LookupError:
        abort(404)
    except rt.RestoreError as err:
        flash(t(f"mtrail.cant_{err.args[0]}"), "error")
        return redirect(back)
    ActivityLog.record("record.restore", user_id=current_user.id, entity="record_trail",
                       detail=batch, ip_address=client_ip())
    db.session.commit()
    flash(t("mtrail.restored", n=n), "success")
    return redirect(back)


# ------------------------------------------- the devices in now (أ-٥) ----
def _may_end(row):
    """Anybody's devices an administrator may sign out, and their own other
    devices — but another administrator's are the owner's alone."""
    if row.user_id == current_user.id:
        return row.token != getattr(current_user, "_sid", None)
    return current_user.is_owner or not row.user.is_admin


@users_bp.route("/sessions")
@admin_required
def sessions():
    """«الأجهزة الداخلة دلوقتي» (SECURITY_PLAN أ-٥): every device signed in,
    with its person, browser, address and last activity, and «اطرده» beside
    each one the viewer may end."""
    from app.utils import user_sessions

    rows = user_sessions.live()
    people = {}
    for r in rows:
        people.setdefault(r.user_id, {"user": r.user, "rows": []})["rows"].append(r)
    return render_template("users/sessions.html", people=list(people.values()),
                           may_end=_may_end, device=user_sessions.device,
                           mine=getattr(current_user, "_sid", None),
                           idle=user_sessions.idle_minutes(), single=user_sessions.single_login())


def _ended(n, who):
    ActivityLog.record("session.end", user_id=current_user.id, entity="user",
                       detail=f"{who} — {n} device(s) signed out", ip_address=client_ip())
    db.session.commit()
    flash(t("sessions.ended", n=n), "success" if n else "info")
    return redirect(url_for("users.sessions"))


@users_bp.route("/sessions/<int:row_id>/end", methods=["POST"])
@admin_required
def session_end(row_id):
    from app.models import UserSession
    from app.utils import user_sessions

    row = db.get_or_404(UserSession, row_id)
    if row.ended_at is not None:
        return _ended(0, row.user.username)
    if not _may_end(row):
        abort(403, description=t("owner.only_owner"))
    return _ended(user_sessions.end(row, "kicked", by=current_user.id), row.user.username)


@users_bp.route("/sessions/user/<int:user_id>/end", methods=["POST"])
@admin_required
def session_end_user(user_id):
    """Every device of one person — and any login from before devices were kept."""
    from app.utils import user_sessions

    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        abort(403, description=t("sessions.not_yourself"))
    if user.is_admin:
        _owner_only()
    return _ended(user_sessions.end_all(user, "kicked_all", by=current_user.id), user.username)


@users_bp.route("/sessions/end-all", methods=["POST"])
@admin_required
def session_end_everyone():
    """«اطرد الكل»: every device the viewer may end, all but the one they are on."""
    from app.utils import user_sessions

    n = 0
    for row in user_sessions.live():
        if _may_end(row):
            n += user_sessions.end(row, "kicked_all", by=current_user.id)
    return _ended(n, "*")


# ----------------------------------------------------------- roles ---------
@users_bp.route("/roles")
@admin_required
def roles():
    # Only what a role can actually be given; `users` and `settings`
    # are admin-only at every route behind them.
    from app.models.permissions import CAPABILITIES
    return render_template("users/roles.html", roles=_roles(),
                           modules=GRANTABLE_MODULES,
                           capabilities=CAPABILITIES)


@users_bp.route("/permissions")
@admin_required
def permissions():
    """Every role against every module and sensitive capability, on one screen.

    It was read-only, and told the reader to go to role management to change
    anything — a screen showing somebody exactly what they want to change and
    sending them somewhere else to change it. The module grid is editable here
    now; role management keeps what only it can do (creating, naming and
    deleting roles), so "who reaches what" still has exactly one editor.
    """
    from app.models.permissions import (
        CAPABILITIES, MODULE_ICONS, role_capabilities,
    )

    roles = _roles()
    access = {m: {r.id: (m in r.module_list) for r in roles} for m in MODULES}
    caps = {c: {r.id: (r.is_admin or c in role_capabilities(r.name)) for r in roles}
            for c in CAPABILITIES}
    counts = dict(db.session.query(User.role, db.func.count())
                  .group_by(User.role).all())
    return render_template(
        "users/permissions.html", roles=roles, modules=MODULES,
        module_icons=MODULE_ICONS, access=access,
        capabilities=CAPABILITIES, caps=caps, user_counts=counts)


@users_bp.route("/permissions", methods=["POST"])
@admin_required
def permissions_save():
    """Save the whole matrix in one press.

    Read as "every box that is ticked", not as a diff: a checkbox that is off
    sends nothing at all, so anything absent from the form is absent from the
    role. That is only safe because the form draws every module for every
    role — which it does, and the test below holds it, since a partially
    rendered form would silently strip access nobody chose to remove.

    Admin roles are skipped rather than read. Their boxes are not rendered, so
    reading them would strip every module from the one role that must keep
    them, on the first save.
    """
    changed = 0
    for role in _roles():
        if role.is_admin:
            continue
        # Only roles this form actually drew. An unchecked box sends nothing,
        # so without the marker a POST that omitted a role would read as
        # "this role now reaches nothing" and empty it — found by a test that
        # posted one role's boxes and watched another role lose everything.
        if not request.form.get(f"role_present_{role.id}"):
            continue
        wanted = [m for m in MODULES if request.form.get(f"mod_{role.id}_{m}")]
        if sorted(wanted) != sorted(role.module_list):
            before = role_snapshot(role)
            role.set_modules(wanted)
            changed += 1
            ActivityLog.record("role.update", user_id=current_user.id,
                               entity="role", entity_id=role.id,
                               detail=audit_line(role.name, before,
                                                 role_snapshot(role)),
                               ip_address=client_ip())
    db.session.commit()
    flash(t("perms.saved", n=changed) if changed else t("perms.no_change"),
          "success" if changed else "info")
    return redirect(url_for("users.permissions"))


@users_bp.route("/<int:user_id>/capabilities", methods=["POST"])
@admin_required
def capability_grant(user_id):
    """Allow one person one thing their role is not.

    Admin only. A capability that can be handed out by anybody who already has
    it spreads until the matrix on the permissions screen stops describing the
    clinic.
    """
    from app.models import UserCapability
    from app.models.permissions import CAPABILITIES

    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        # Nobody widens their own access (SECURITY_PLAN أ-٣).
        abort(403, description=t("owner.not_yourself"))
    capability = (request.form.get("capability") or "").strip()
    if capability not in CAPABILITIES:
        flash(t("perms.unknown_capability"), "danger")
        return redirect(url_for("users.edit", user_id=user.id) + "#caps")

    existing = UserCapability.query.filter_by(
        user_id=user.id, capability=capability).first()
    if existing is None:
        db.session.add(UserCapability(
            user_id=user.id, capability=capability,
            reason=(request.form.get("reason") or "").strip() or None,
            granted_by=current_user.id))
        ActivityLog.record("user.capability_grant", user_id=current_user.id,
                           entity="user", entity_id=user.id,
                           detail=f"{user.username} — capabilities: +{capability}",
                           ip_address=client_ip())
        db.session.commit()
        flash(t("perms.granted"), "success")
    return redirect(url_for("users.edit", user_id=user.id) + "#caps")


@users_bp.route("/capabilities/<int:grant_id>/revoke", methods=["POST"])
@admin_required
def capability_revoke(grant_id):
    """Take the exception back. The role underneath is untouched."""
    from app.models import UserCapability

    row = db.get_or_404(UserCapability, grant_id)
    user_id, capability = row.user_id, row.capability
    holder = db.session.get(User, user_id)
    db.session.delete(row)
    ActivityLog.record("user.capability_revoke", user_id=current_user.id,
                       entity="user", entity_id=user_id,
                       detail=(f"{holder.username if holder else user_id}"
                               f" — capabilities: −{capability}"),
                       ip_address=client_ip())
    db.session.commit()
    flash(t("perms.revoked"), "info")
    return redirect(url_for("users.edit", user_id=user_id) + "#caps")


@users_bp.route("/roles/new", methods=["POST"])
@admin_required
def role_new():
    name = re.sub(r"[^a-z0-9_]", "", (request.form.get("name") or "").strip().lower())
    if not name:
        flash(t("roles_mgmt.bad_name"), "danger")
        return redirect(url_for("users.roles"))
    if Role.query.filter_by(name=name).first():
        flash(t("roles_mgmt.exists"), "warning")
        return redirect(url_for("users.roles"))
    role = Role(
        name=name,
        label_ar=(request.form.get("label_ar") or name).strip(),
        label_en=(request.form.get("label_en") or "").strip() or None,
        is_system=False, is_admin=False,
    )
    role.set_modules(request.form.getlist("modules"))
    role.set_capabilities(request.form.getlist("capabilities"))
    db.session.add(role)
    db.session.flush()
    ActivityLog.record("role.create", user_id=current_user.id, entity="role",
                       entity_id=role.id,
                       detail=audit_line(name, {}, role_snapshot(role)),
                       ip_address=client_ip())
    db.session.commit()
    flash(t("roles_mgmt.created"), "success")
    return redirect(url_for("users.roles"))


@users_bp.route("/roles/<int:role_id>/edit", methods=["POST"])
@admin_required
def role_edit(role_id):
    role = db.get_or_404(Role, role_id)
    before = role_snapshot(role)
    role.label_ar = (request.form.get("label_ar") or role.label_ar).strip()
    role.label_en = (request.form.get("label_en") or "").strip() or None
    # The admin role keeps full access; everyone else is editable.
    if not role.is_admin:
        role.set_modules(request.form.getlist("modules"))
        role.set_capabilities(request.form.getlist("capabilities"))
    # This screen changed what a role reaches and wrote nothing down at all.
    after = role_snapshot(role)
    if after != before:
        ActivityLog.record("role.update", user_id=current_user.id,
                           entity="role", entity_id=role.id,
                           detail=audit_line(role.name, before, after),
                           ip_address=client_ip())
    db.session.commit()
    flash(t("roles_mgmt.updated"), "success")
    return redirect(url_for("users.roles"))


@users_bp.route("/roles/<int:role_id>/delete", methods=["POST"])
@admin_required
def role_delete(role_id):
    role = db.get_or_404(Role, role_id)
    if role.is_system:
        flash(t("roles_mgmt.system_locked"), "warning")
        return redirect(url_for("users.roles"))
    if User.query.filter_by(role=role.name).count():
        flash(t("roles_mgmt.in_use"), "warning")
        return redirect(url_for("users.roles"))
    ActivityLog.record("role.delete", user_id=current_user.id, entity="role",
                       entity_id=role.id,
                       detail=audit_line(role.name, role_snapshot(role), {}),
                       ip_address=client_ip())
    db.session.delete(role)
    db.session.commit()
    flash(t("roles_mgmt.deleted"), "info")
    return redirect(url_for("users.roles"))


def _save_user_photo():
    """Persist an uploaded avatar (already circle-cropped client-side) into
    static/uploads/users; returns the stored filename or None."""
    import os
    import uuid

    from flask import current_app
    from werkzeug.utils import secure_filename

    file = request.files.get("photo")
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in {"png", "jpg", "jpeg", "webp"}:
        return None
    path = upload_dir("users")
    os.makedirs(path, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(path, secure_filename(name)))
    return name


@users_bp.route("/new", methods=["GET", "POST"])
@admin_required
def create():
    if request.method == "POST":
        form = _read_form()
        error = _validate(form, existing=None)
        if error:
            flash(error, "danger")
            return render_template("users/form.html", roles=_roles(),
                                   user=None, form=form, titles=_titles())

        # Making an administrator is the owner's alone (أ-٣).
        if _admin_role(form["role"]):
            _owner_only()
        user = User(
            username=form["username"],
            full_name=form["full_name"],
            full_name_en=form["full_name_en"],
            role=form["role"],
            email=form["email"],
            phone=form["phone"],
            is_active=form["is_active"],
            is_practitioner=form["is_practitioner"],
            # Only an existing owner may mint another owner (super-admin).
            # With an `owner.lock`, ownership is the file's and no screen
            # mints it.
            is_super_admin=(form["is_super_admin"] and current_user.is_owner
                            and not owner_lock.active()),
            # Doctors default to an English UI; others follow the program default.
            # No language forced on anybody. A doctor used to be created as
            # "en" whatever the clinic runs in, so they signed in to an
            # English interface wrapped around Arabic names, Arabic
            # complaints and Arabic drug notes — "عربي على إنجليزي". The
            # field is still theirs to set, here or from their own profile.
            language=form["language"] or None,
        )
        user.set_password(form["password"])
        _apply_profile(user, form)
        photo = _save_user_photo()
        if photo:
            user.photo = photo
        db.session.add(user)
        db.session.flush()
        # A password somebody else chose is changed at its first use (أ-٤).
        from app.utils import two_factor
        two_factor.mark_temporary(user, True)
        ActivityLog.record(
            "user.create", user_id=current_user.id, entity="user",
            entity_id=user.id,
            detail=audit_line(user.username, {}, user_snapshot(user)),
            ip_address=client_ip(),
        )
        db.session.commit()
        flash(t("users.created"), "success")
        return redirect(url_for("users.index"))

    return render_template("users/form.html", roles=_roles(), user=None,
                           form={}, titles=_titles())


@users_bp.route("/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(user_id):
    user = db.get_or_404(User, user_id)
    # Another administrator is the owner's to edit (أ-٣).
    if user.id != current_user.id and user.is_admin:
        _owner_only()

    if request.method == "POST":
        form = _read_form()
        refused = _edit_refused(user, form)
        if refused:
            abort(403, description=refused)
        error = _validate(form, existing=user)
        if error:
            flash(error, "danger")
            return render_template("users/form.html", roles=_roles(),
                                   user=user, form=form, titles=_titles())

        before = user_snapshot(user)
        old_username = user.username
        was = (user.role, bool(user.is_active))
        user.username = form["username"]
        user.full_name = form["full_name"]
        user.full_name_en = form["full_name_en"]
        user.role = form["role"]
        user.email = form["email"]
        user.phone = form["phone"]
        user.is_active = form["is_active"]
        user.is_practitioner = form["is_practitioner"]
        user.language = form["language"] or None
        # Only owners may change owner status, and never remove the last owner.
        # With an `owner.lock` the box means nothing: the file decides.
        if current_user.is_owner and not owner_lock.active():
            new_owner = form["is_super_admin"]
            if user.is_super_admin and not new_owner and _owner_count(exclude=user.id) == 0:
                flash(t("owner.last_owner"), "warning")
            else:
                user.is_super_admin = new_owner
        if form["password"]:
            user.set_password(form["password"])
            # Set by somebody else → temporary; one's own → not (أ-٤).
            from app.utils import two_factor
            two_factor.mark_temporary(user, user.id != current_user.id)
        _apply_profile(user, form)
        photo = _save_user_photo()
        if photo:
            user.photo = photo

        owner_lock.follow_rename(user, old_username)
        # A new password, another role, switched off: every device of the
        # person out (أ-٥). One's own new password keeps this screen.
        from app.utils import user_sessions

        why = ("disabled" if was[1] and not user.is_active else
               "role" if was[0] != user.role else
               "password" if form["password"] else None)
        if why:
            user_sessions.end_all(user, why, by=current_user.id, keep_current=True)
        ActivityLog.record(
            "user.update", user_id=current_user.id, entity="user",
            entity_id=user.id,
            detail=audit_line(user.username, before, user_snapshot(user)),
            ip_address=client_ip(),
        )
        if form["password"]:
            # Its own line, so «who set this password» is one filter away
            # on the audit screen. Never the password itself.
            ActivityLog.record(
                "user.password", user_id=current_user.id, entity="user",
                entity_id=user.id,
                detail=audit_line(user.username, {}, {}, password_changed=True),
                ip_address=client_ip())
        db.session.commit()
        flash(t("users.updated"), "success")
        return redirect(url_for("users.index"))

    form = {
        "username": user.username,
        "full_name": user.full_name,
        "full_name_en": user.full_name_en or "",
        "role": user.role,
        "email": user.email or "",
        "phone": user.phone or "",
        "is_active": user.is_active,
        "is_practitioner": user.is_practitioner,
        "is_super_admin": user.is_super_admin,
        "language": user.language or "",
        "password": "",
    }
    for field in PROFILE_FIELDS + PRACTITIONER_FIELDS:
        form[field] = getattr(user, field, None) or ""
    from app.models import UserCapability
    from app.models.permissions import CAPABILITIES, role_capabilities

    grants = UserCapability.query.filter_by(user_id=user.id).all()
    # Only capabilities the role does not already carry are offered. Granting
    # somebody something they already have would read as a decision on the
    # screen forever, and mean nothing.
    from_role = set(role_capabilities(user.role))
    return render_template("users/form.html", roles=_roles(), user=user,
                           form=form, titles=_titles(),
                           grants=grants, role_capabilities=from_role,
                           grantable=[c for c in CAPABILITIES
                                      if c not in from_role
                                      and c not in {g.capability for g in grants}])


@users_bp.route("/<int:user_id>/delete", methods=["POST"])
@admin_required
def delete(user_id):
    user = db.get_or_404(User, user_id)
    # Deleting is the owner's alone (أ-٣).
    _owner_only()
    if user.id == current_user.id:
        flash(t("users.cannot_delete_self"), "warning")
        return redirect(url_for("users.index"))
    if owner_lock.active() and user.is_owner:
        abort(403, description=t("owner.locked"))
    if (user.is_admin and user.is_active
            and _active_admins(exclude=user.id) == 0):
        abort(403, description=t("owner.last_admin"))
    # Owners are protected: only another owner may remove one, and never the
    # last one standing.
    if user.is_super_admin:
        if not current_user.is_owner:
            flash(t("owner.only_owner_removes"), "warning")
            return redirect(url_for("users.index"))
        if _owner_count(exclude=user.id) == 0:
            flash(t("owner.last_owner"), "warning")
            return redirect(url_for("users.index"))

    if _has_records(user.id):
        # Somebody who wrote anything stays, switched off, so what they
        # wrote still says who wrote it.
        before = user_snapshot(user)
        user.is_active = False
        from app.utils import user_sessions

        user_sessions.end_all(user, "disabled", by=current_user.id)
        ActivityLog.record(
            "user.update", user_id=current_user.id, entity="user",
            entity_id=user.id,
            detail=audit_line(user.username, before, user_snapshot(user)),
            ip_address=client_ip())
        db.session.commit()
        flash(t("owner.disabled_not_deleted"), "warning")
        return redirect(url_for("users.index"))

    username = user.username
    gone = audit_line(username, user_snapshot(user), {})
    db.session.delete(user)
    ActivityLog.record(
        "user.delete", user_id=current_user.id, entity="user",
        entity_id=user_id, detail=gone, ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("users.deleted"), "info")
    return redirect(url_for("users.index"))


@users_bp.route("/<int:user_id>/two-factor/reset", methods=["POST"])
@admin_required
def two_factor_reset(user_id):
    """The owner clears somebody's authenticator and emergency codes — the
    phone was lost. The person sets the app up again at their next
    sign-in. The owner's alone (أ-٤)."""
    from app.utils import two_factor

    user = db.get_or_404(User, user_id)
    _owner_only()
    if user.id == current_user.id:
        # The owner's own phone: moved from their security screen with a
        # code, or — lost with the codes — the file on the server.
        abort(403, description=t("owner.not_yourself"))
    two_factor.clear(user)
    ActivityLog.record("2fa.reset", user_id=current_user.id, entity="user",
                       entity_id=user.id,
                       detail=f"{user.username} — two-step code cleared",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("twofa.reset_done"), "info")
    return redirect(url_for("users.index"))


# --- doctors management ----------------------------------------------------
# One place per doctor: professional identity (titles / specialty / licence)
# plus their per-service pricing & commission — the doctor-centric inverse of
# the finance "per-service, all doctors" screen.
@users_bp.route("/doctors")
@admin_required
def doctors():
    from datetime import date, timedelta

    from app.utils.feedback import doctor_ratings
    from app.utils.waiting import clinic_start, doctor_timings

    docs = User.query.filter_by(role="doctor").order_by(User.full_name).all()
    # A month, because a week of a paediatric clinic is mostly whichever virus
    # was going round — and the numbers below are medians, which need enough
    # consultations under them to mean anything.
    until = local_today()
    since = until - timedelta(days=30)
    return render_template("users/doctors.html", doctors=docs,
                           ratings=doctor_ratings(),
                           timings=doctor_timings(since, until),
                           starts=clinic_start(since, until),
                           since=since, until=until)


@users_bp.route("/doctors/<int:user_id>")
@admin_required
def doctor_manage(user_id):
    from app.blueprints.main.routes import PROFESSIONAL_TITLES
    from app.models import COMMISSION_TYPES, DoctorServiceCommission, Service

    from app.models import RxPrintTemplate

    from app.utils import panels as _panels
    from app.utils.facility import module_enabled

    doc = db.get_or_404(User, user_id)
    services = Service.query.filter_by(is_active=True).order_by(Service.name).all()
    overrides = {oc.service_id: oc
                 for oc in DoctorServiceCommission.query.filter_by(doctor_id=doc.id).all()}
    # Which specialty panels this doctor works. Gone entirely when the clinic
    # has not switched the module on: a setting for a module nobody uses is a
    # question with no consequences, and a screen full of those is how a
    # clinic learns to skip the screen.
    panel_on = module_enabled("panels")
    return render_template("users/doctor_manage.html", doc=doc, services=services,
                           overrides=overrides, titles=PROFESSIONAL_TITLES,
                           commission_types=COMMISSION_TYPES,
                           panel_on=panel_on,
                           panel_list=(_panels.choices(getattr(g, "lang", "ar"))
                                       if panel_on else []),
                           panel_mine=_panels.for_doctor(doc) if panel_on else [],
                           panel_default=(_panels.default_for_doctor(doc)
                                          if panel_on else ""),
                           rx_templates=(RxPrintTemplate.query
                                         .order_by(RxPrintTemplate.name).all()))


@users_bp.route("/doctors/<int:user_id>/rx", methods=["POST"])
@admin_required
def doctor_rx(user_id):
    """The paper this doctor's prescriptions come out on.

    It was already a per-doctor setting in the database and already had a
    picker — on the doctor's *own* profile page, which only the doctor can
    reach. So the person who sets the clinic up could enter a doctor's name,
    licence and stamp and then not say which layout to print them with; that
    last step needed the doctor's password. The layouts themselves are drawn
    on the templates screen, which stays one screen for the whole clinic
    because a layout is a piece of paper and clinics buy one kind.
    """
    from app.models import RxPrintTemplate

    doc = db.get_or_404(User, user_id)
    chosen = request.form.get("rx_template_id", type=int)
    # A template id from a stale form (someone deleted the layout meanwhile)
    # must not become a dangling reference that prints nothing.
    doc.rx_template_id = (chosen if chosen
                          and db.session.get(RxPrintTemplate, chosen) else None)
    from app.blueprints.main.routes import _save_image
    from app.models.user import clamp_print_scale
    for field in RX_IMAGE_FIELDS:
        saved = _save_image(field)
        if saved:
            setattr(doc, field, saved)
    # Set here as well as on the doctor's own profile, for the same reason the
    # uploads are: the person setting a doctor up has the stamp in their hand
    # on the first day and the doctor does not have a password yet.
    for key in ("signature_scale", "stamp_scale"):
        if key in request.form:
            setattr(doc, key, clamp_print_scale(request.form.get(key),
                                                getattr(doc, key) or 100))
    ActivityLog.record("doctor.rx_setup", user_id=current_user.id, entity="user",
                       entity_id=doc.id, detail=doc.username, ip_address=client_ip())
    db.session.commit()
    flash(t("doctors.saved"), "success")
    return redirect(url_for("users.doctor_manage", user_id=doc.id))


@users_bp.route("/doctors/<int:user_id>/professional", methods=["POST"])
@admin_required
def doctor_professional(user_id):
    from app.blueprints.main.routes import PROFESSIONAL_TITLES

    doc = db.get_or_404(User, user_id)
    f = request.form
    doc.rx_display_name = (f.get("rx_display_name") or "").strip() or None
    doc.rx_display_name_en = (f.get("rx_display_name_en") or "").strip() or None
    title = (f.get("professional_title") or "").strip()
    doc.professional_title = title if title in PROFESSIONAL_TITLES else None
    doc.specialty = (f.get("specialty") or "").strip() or None
    doc.sub_specialties = (f.get("sub_specialties") or "").strip() or None
    doc.license_no = (f.get("license_no") or "").strip() or None
    doc.print_title_ar = (f.get("print_title_ar") or "").strip() or None
    doc.print_title_en = (f.get("print_title_en") or "").strip() or None
    ActivityLog.record("doctor.professional", user_id=current_user.id, entity="user",
                       entity_id=doc.id, detail=doc.username, ip_address=client_ip())
    db.session.commit()
    flash(t("doctors.saved"), "success")
    return redirect(url_for("users.doctor_manage", user_id=doc.id))


@users_bp.route("/doctors/<int:user_id>/panels", methods=["POST"])
@admin_required
def doctor_panels(user_id):
    """Which specialty panels this doctor's visit screen carries.

    A list and not a choice, because a doctor works more than one: general
    paediatrics with a gastroenterology interest follows the same children,
    and asking them to pick one would mean picking again on the next visit.
    Asked for in those words — *"ممكن يشتغل اكثر من تخصص خلى بالك"*.

    Ticking nothing is a real answer and the common one: a general paediatric
    practice has no panel section on the visit screen at all. Nothing is
    hidden by that. The complaint, the examination, the vitals, the diagnosis
    and the plan are the screen itself; a panel only adds measurements on top
    of it.

    Unticking a panel never deletes what was recorded under it. The readings
    stay on their visits and those visits keep showing them — a setting about
    what to ask next is not a licence to edit the file backwards.
    """
    from app.utils import panels as _panels

    doc = db.get_or_404(User, user_id)
    known = _panels.all_panels()
    # Catalogue order rather than form order: the form's order is whatever the
    # browser sent, and the first ticked panel is the one the screen opens on
    # when nothing else says otherwise.
    picked = [key for key in known if request.form.get(f"panel_{key}")]
    doc.specialty_panels = ",".join(picked) or None

    # Which of them opens first, **and "none" is one of the answers.**
    #
    # It used to fall back to the first ticked panel whenever the box was
    # cleared, which made clearing it impossible: a doctor who works newborn
    # care and does not want every visit to open on it unticked the box, saved,
    # and the tick came straight back. Reported in those words — *"كل ما اشيل
    # العلامة بعد الحفظ يرجعها تاني"*.
    #
    # Working a panel and opening on it are two different statements. The
    # first says what this doctor does; the second says what their screen
    # should assume about the child in front of them, and for a general
    # paediatrician with a neonatology interest the honest answer is nothing.
    #
    # `getlist(...)[-1]`, not `get(...)`: the control is a clearable checkbox
    # rather than a radio, so a browser running no script can post more than
    # one. Taking the last is arbitrary but defined, and the check below means
    # the worst case is a doctor opening on a panel they do work.
    sent = [v.strip() for v in request.form.getlist("panel_default") if v.strip()]
    opens = sent[-1] if sent else ""
    doc.specialty_panel = opens if opens in picked else None

    ActivityLog.record("doctor.panels", user_id=current_user.id, entity="user",
                       entity_id=doc.id, detail=doc.specialty_panels or "—",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("doctors.saved"), "success")
    return redirect(url_for("users.doctor_manage", user_id=doc.id))


@users_bp.route("/doctors/<int:user_id>/pricing", methods=["POST"])
@admin_required
def doctor_pricing(user_id):
    from app.models import COMMISSION_TYPES, DoctorServiceCommission, Service

    doc = db.get_or_404(User, user_id)
    existing = {oc.service_id: oc
                for oc in DoctorServiceCommission.query.filter_by(doctor_id=doc.id).all()}
    for svc in Service.query.filter_by(is_active=True).all():
        ctype = (request.form.get(f"type_{svc.id}") or "none").strip()
        if ctype not in COMMISSION_TYPES:
            ctype = "none"
        cval = request.form.get(f"value_{svc.id}", type=float) or 0
        # Blank price = no override (service default); "0" = free for this doctor.
        raw_price = (request.form.get(f"price_{svc.id}") or "").strip()
        price = request.form.get(f"price_{svc.id}", type=float) if raw_price != "" else None

        provides = bool(request.form.get(f"provides_{svc.id}"))

        oc = existing.get(svc.id)
        # The row is deleted only when it would say nothing at all. Ticking
        # "performs this" at the clinic's own price sets no commission and no
        # price override, so the old condition threw the tick away on save and
        # the mark would never have survived the redirect.
        if ctype == "none" and price is None and not provides:
            if oc:
                db.session.delete(oc)
            continue
        if oc is None:
            oc = DoctorServiceCommission(doctor_id=doc.id, service_id=svc.id)
            db.session.add(oc)
        oc.commission_type, oc.commission_value = ctype, cval
        oc.price_override = price
        oc.provides = provides
    ActivityLog.record("doctor.pricing", user_id=current_user.id, entity="user",
                       entity_id=doc.id, detail=doc.username, ip_address=client_ip())
    db.session.commit()
    flash(t("doctors.pricing_saved"), "success")
    return redirect(url_for("users.doctor_manage", user_id=doc.id))


# --- helpers ---------------------------------------------------------------
def _edit_refused(user, form):
    """Why this save may not happen, or None. Asked before anything changes.

    * nobody changes their own role or switches themselves off;
    * the owner's role and status are nobody's to change — the owner's own
      included — while an `owner.lock` names them;
    * making somebody an administrator is the owner's;
    * the last active administrator stays one.
    """
    role_changes = form["role"] != user.role
    goes_off = user.is_active and not form["is_active"]
    if user.id == current_user.id and (role_changes or goes_off):
        return t("owner.not_yourself")
    if user.is_owner and owner_lock.active() and (role_changes or goes_off):
        return t("owner.locked")
    if role_changes and _admin_role(form["role"]) and not user.is_admin \
            and not current_user.is_owner:
        return t("owner.only_owner")
    if goes_off and not user.is_admin and user.is_active:
        return None
    if (user.is_admin and user.is_active
            and (goes_off or (role_changes and not _admin_role(form["role"])))
            and _active_admins(exclude=user.id) == 0):
        return t("owner.last_admin")
    return None


def _read_form():
    return {
        "username": (request.form.get("username") or "").strip(),
        "full_name": (request.form.get("full_name") or "").strip(),
        "full_name_en": (request.form.get("full_name_en") or "").strip(),
        "role": (request.form.get("role") or "").strip(),
        "email": (request.form.get("email") or "").strip(),
        "phone": (request.form.get("phone") or "").strip(),
        "password": request.form.get("password") or "",
        "is_active": bool(request.form.get("is_active")),
        "is_practitioner": bool(request.form.get("is_practitioner")),
        "is_super_admin": bool(request.form.get("is_super_admin")),
        "language": (request.form.get("language") or "").strip(),
        # Profile fields. These used to exist only on the person's own profile
        # page, so an admin could create a doctor and the clinic still knew
        # nothing about them until that doctor logged in and filled it in
        # themselves — which nobody does before their first shift.
        "job_title": (request.form.get("job_title") or "").strip(),
        "branch": (request.form.get("branch") or "").strip(),
        "rx_display_name": (request.form.get("rx_display_name") or "").strip(),
        "rx_display_name_en": (request.form.get("rx_display_name_en") or "").strip(),
        "professional_title": (request.form.get("professional_title") or "").strip(),
        "specialty": (request.form.get("specialty") or "").strip(),
        "sub_specialties": (request.form.get("sub_specialties") or "").strip(),
        "license_no": (request.form.get("license_no") or "").strip(),
    }


# The profile fields an admin can now fill in from the user screen. Doctor
# identity (what gets printed on a prescription) only applies to someone who
# actually sees patients.
PROFILE_FIELDS = ["job_title", "branch"]
PRACTITIONER_FIELDS = ["rx_display_name", "rx_display_name_en",
                       "professional_title", "specialty",
                       "sub_specialties", "license_no"]


# Signature, stamp and personal logo: the pictures a prescription prints. The
# admin has them in hand when the doctor joins — waiting for the doctor to
# upload their own stamp is how a clinic ends up printing without one.
RX_IMAGE_FIELDS = ["signature_file", "stamp_file", "personal_logo"]


def _apply_profile(user, form):
    """Copy the profile part of the form onto the user."""
    from app.blueprints.main.routes import PROFESSIONAL_TITLES, _save_image

    for field in PROFILE_FIELDS:
        setattr(user, field, form.get(field) or None)
    sees_patients = user.role == "doctor" or user.is_practitioner
    for field in PRACTITIONER_FIELDS:
        if not sees_patients:
            continue
        value = form.get(field) or None
        if field == "professional_title" and value not in PROFESSIONAL_TITLES:
            value = None
        setattr(user, field, value)
    if sees_patients:
        for field in RX_IMAGE_FIELDS:
            saved = _save_image(field)
            if saved:
                setattr(user, field, saved)


def _validate(form, existing):
    """Return an error message string, or None when the form is valid."""
    if not form["username"]:
        return t("common.required") + ": " + t("auth.username")
    if not form["full_name"]:
        return t("common.required") + ": " + t("users.full_name")
    if not User.valid_role(form["role"]):
        return t("common.required") + ": " + t("users.role")
    if existing is None and not form["password"]:
        return t("common.required") + ": " + t("auth.password")
    if form["password"]:
        from app.utils.passwords import problem

        short = problem(form["password"])
        if short:
            return short

    query = User.query.filter_by(username=form["username"])
    if existing is not None:
        query = query.filter(User.id != existing.id)
    if query.first() is not None:
        return t("users.username_taken")
    return _licence_room(form, existing)


def _licence_room(form, existing):
    """Whether the licence pays for one more of what this save would add.

    Asked here rather than in the create route because **editing adds people
    too**: switching a disabled account back on is one more user on the
    clinic's payroll as far as a licence is concerned, and ticking
    "practitioner" on an existing receptionist is one more doctor. A check
    that only guarded the new-user form would be walked round by two clicks
    on a screen nobody thought of as adding anybody.

    Only the *transition* counts. Saving an edit to a doctor who is already
    a doctor is not adding one, and a clinic sitting on or over its limit has
    to be able to fix a phone number.
    """
    from app.utils.licensing import room_for_another

    was_active = existing is not None and existing.is_active
    if form["is_active"] and not was_active:
        if not room_for_another("users",
                                User.query.filter_by(is_active=True).count()):
            return t("licence.no_room_users")

    was_doctor = was_active and User.sees_patients(
        existing.role, existing.is_practitioner)
    will_be_doctor = form["is_active"] and User.sees_patients(
        form["role"], form["is_practitioner"])
    if will_be_doctor and not was_doctor:
        doctors = User.query.filter(
            User.is_active.is_(True),
            db.or_(User.role == "doctor",
                   User.is_practitioner.is_(True))).count()
        if not room_for_another("doctors", doctors):
            return t("licence.no_room_doctors")
    return None
