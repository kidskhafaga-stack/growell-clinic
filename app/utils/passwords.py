"""How short a password may be (SECURITY_PLAN أ-٢ (٤)).

Eight characters, from the owner's security spec. The clinic may ask for
more from the security settings, never for less: a setting that could be
turned down to «1» would be the first thing a hurried install did.

Asked wherever a password is *set* by a person — the new-user form, the
admin's edit, a person's own profile, and the command that makes the first
administrator. Not asked at sign-in: an account whose password predates the
rule still signs in, and the rule meets it the next time it is changed.
"""

MIN_LENGTH = 8
SETTING = "password_min_length"


def min_length():
    """The length the clinic asks for: its setting, never below eight."""
    from app.models import Setting

    try:
        asked = int(Setting.get(SETTING, str(MIN_LENGTH)) or MIN_LENGTH)
    except (TypeError, ValueError):
        asked = MIN_LENGTH
    return max(MIN_LENGTH, min(asked, 128))


def too_short(password, length=None):
    """True when ``password`` is shorter than the clinic's minimum."""
    need = min_length() if length is None else length
    return len(password or "") < need


def problem(password):
    """The message to show for ``password``, or ``None`` when it will do."""
    if not too_short(password):
        return None
    from app.i18n import t

    return t("auth.password_too_short").replace("{n}", str(min_length()))
