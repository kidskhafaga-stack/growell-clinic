"""Who changed whose access, and from what to what (SECURITY_PLAN أ-٢ (٢)).

The activity log already said *that* a user or a role was edited — with the
username and nothing else. A role that gained the finance module, a
receptionist made an administrator, an account switched off: each one read
«user.update · sara», the same line as a corrected phone number. The audit
trail is for the day somebody asks «who gave her that», and it could not
answer.

So every change to a person's or a role's access is written with what it was
and what it became. **A password is never written** — not the value, not the
hash: only that it was changed, and by whom.

The snapshots are plain dicts so a route takes one before it touches the row
and one after, and `describe` says the difference in one line the audit
screen shows as it is.
"""

# What of a person decides what they can reach. The rest of the form (phone,
# job title, the stamp on a prescription) is not access and stays out of the
# line, so the line stays readable.
USER_FIELDS = ("username", "role", "is_active", "is_super_admin",
               "is_practitioner")


def user_snapshot(user):
    """The access-deciding fields of ``user`` as they are now."""
    if user is None:
        return {}
    snap = {f: getattr(user, f, None) for f in USER_FIELDS}
    from app.models import UserCapability

    snap["capabilities"] = sorted(
        g.capability for g in UserCapability.query.filter_by(user_id=user.id))
    return snap


def role_snapshot(role):
    """What ``role`` reaches as it is now."""
    if role is None:
        return {}
    return {"label": role.label_ar or role.name,
            "modules": sorted(role.module_list),
            "capabilities": sorted(role.capability_list),
            "is_admin": bool(role.is_admin)}


def _shown(value):
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def describe(before, after, password_changed=False):
    """One line: each field that changed as ``field: old → new``.

    Lists say what was added and what was taken away rather than printing
    both whole lists — «modules: +finance −labs» is the change, two lists of
    twenty modules are a puzzle. ``password_changed`` adds «password:
    changed» and nothing else about it.
    """
    parts = []
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if isinstance(old, list) or isinstance(new, list):
            old_set, new_set = set(old or []), set(new or [])
            added = sorted(new_set - old_set)
            removed = sorted(old_set - new_set)
            bits = [f"+{x}" for x in added] + [f"−{x}" for x in removed]
            if bits:
                parts.append(f"{key}: {' '.join(bits)}")
            continue
        parts.append(f"{key}: {_shown(old)} → {_shown(new)}")
    if password_changed:
        parts.append("password: changed")
    return "; ".join(parts)


def line(name, before, after, password_changed=False):
    """``name — changes`` for the log's detail column, or ``name`` alone
    when nothing that decides access moved (a phone number was corrected).
    Cut to what the column has always been given elsewhere."""
    changes = describe(before, after, password_changed)
    text = f"{name} — {changes}" if changes else name
    return text[:1000]
