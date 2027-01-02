"""«مين اللي بعت، ومنين» — a message said in a few words.

The owner (28 ديسمبر): the notice at the bottom should say which channel a
message came on — the clinic has WhatsApp, Facebook and Instagram — and who
it is, the way the clinic already knows them: «ده أكونت الأم، الأب، العم،
ولي الأمر». And the child's file should show what is linked to each of them.

* **The channel** is the message's own (``MessageLog.channel_key``).
* **Who**: an account on Messenger / Instagram / Telegram carries the
  relation a person gave it when linking it to the child
  (``Contact.relation``, and ``Contact.parent_id`` when that parent is on the
  file). A WhatsApp number is matched to the parents' phones on the file. A
  number or account nobody has linked shows its own name, or the number with
  all but its first three digits hidden.
"""
from app.i18n import t

#: Who in the family an account may be — the parents' three, and the rest of
#: the family that writes to a paediatric clinic.
RELATIONS = ("mother", "father", "guardian", "grandmother", "grandfather",
             "aunt_m", "aunt_p", "uncle_m", "uncle_p", "sibling", "other")
#: The ones a parent on the file can be (``models/parent.PARENT_RELATIONS``).
PARENT_KINDS = ("father", "mother", "guardian")

#: Which channel an account is on, from the identity the platform gave it.
_KIND_CHANNEL = {"messenger_psid": "messenger", "facebook_user": "messenger",
                 "messenger": "messenger", "instagram_igsid": "instagram",
                 "instagram": "instagram", "telegram_id": "telegram",
                 "telegram": "telegram", "tiktok_uid": "tiktok",
                 "tiktok": "tiktok", "email": "email", "phone": "whatsapp"}


def masked(phone):
    """The first three digits, the rest hidden."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    if not digits:
        return ""
    return digits[:3] + "•" * max(0, len(digits) - 3)


def channel_label(key):
    from app.utils.channels import CHANNELS

    key = key or "whatsapp"
    return t(f"channels.ch_{key}"), (CHANNELS.get(key) or {}).get("icon", "bi-chat-dots")


def relation_label(relation):
    return t(f"relations.{relation}") if relation else ""


def contact_channel(contact):
    for row in contact.identities:
        if row.kind in _KIND_CHANNEL and row.kind != "phone":
            return _KIND_CHANNEL[row.kind]
    return "whatsapp" if contact.identity("phone") else "messenger"


def parent_by_phone(patient, phone):
    """The parent on the child's file whose phone this is, or None."""
    from app.utils.inbox import phone_variants

    if patient is None or not phone or not patient.family:
        return None
    mine = set(phone_variants(phone))
    for parent in patient.family.parents:
        for number in (parent.phone, parent.phone_alt):
            if number and mine & set(phone_variants(number)):
                return parent
    return None


def relation_of(msg):
    """The relation of whoever wrote this message, or ``""``."""
    contact = msg.contact
    if contact is not None:
        if contact.parent is not None:
            return contact.parent.relation
        return contact.relation or ""
    parent = parent_by_phone(msg.patient, msg.to_phone)
    return parent.relation if parent is not None else ""


def describe(msg, lang="ar"):
    """``{"ch", "icon", "who"}`` — «واتساب», and «الأم · سارة أحمد»."""
    ch, icon = channel_label(msg.channel_key)
    relation = relation_label(relation_of(msg))
    if msg.patient is not None:
        child = msg.patient.display_name(lang)
        who = f"{relation} · {child}" if relation else child
    elif msg.contact is not None:
        who = msg.contact.name
    else:
        who = masked(msg.to_phone)
    return {"ch": ch, "icon": icon, "who": who}


def latest_unread(lang="ar"):
    """The newest message nobody opened, said in a few words — or None."""
    from app.models import MessageLog

    row = (MessageLog.query
           .filter(MessageLog.direction == "in", MessageLog.status != "read")
           .order_by(MessageLog.created_at.desc()).first())
    return describe(row, lang) if row is not None else None


def accounts_for(patient):
    """What is linked to each person in the child's family, for the file:
    ``{"by_parent": {parent_id: [account…]}, "others": [account…]}``, each
    account ``{"ch", "label", "icon", "name", "relation", "key"}`` — ``key``
    the conversation it opens."""
    from app.models import Contact

    out = {"by_parent": {}, "others": []}
    if patient is None:
        return out
    for contact in (Contact.query.filter_by(patient_id=patient.id)
                    .order_by(Contact.id).all()):
        ch = contact_channel(contact)
        label, icon = channel_label(ch)
        acc = {"ch": ch, "label": label, "icon": icon, "name": contact.name,
               "relation": relation_label(contact.relation)
               if contact.parent_id is None else "",
               "key": f"p{patient.id}", "contact_id": contact.id}
        if contact.parent_id:
            out["by_parent"].setdefault(contact.parent_id, []).append(acc)
        else:
            out["others"].append(acc)
    return out


def set_relation(contact, relation, patient=None):
    """A person said whose account this is. Ties it to that parent on the
    file when there is one; an unknown relation clears it."""
    relation = relation if relation in RELATIONS else None
    contact.relation = relation
    contact.parent_id = None
    patient = patient or contact.patient
    if relation in PARENT_KINDS and patient is not None and patient.family:
        for parent in patient.family.parents:
            if parent.relation == relation:
                contact.parent_id = parent.id
                break
    return contact
