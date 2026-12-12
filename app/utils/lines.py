"""خريطة اللي مركّب في الطفل — `CSS.03`.

**الخريطة قراية مش جدول.** (د) بيطلب *catheter maps as part of handover
communications*، وخريطة متخزّنة كانت هتفرق عن الصفوف أول مرة حد ينسى
يحدّثها — وساعتها التسليم بيتقرا من الحاجة الغلط. فـ:func:`map_for` بتتحسب
من الصفوف كل مرة.

**وأهم قراية هنا مش الخريطة**، دي :func:`unlabelled_high_risk`: قسطرة
شريانية أو فوق الجافية من غير ملصق. النية بتقول العاقبة بالنص —
*"administration of the wrong material via the **wrong route**, resulting in
**grave consequences**"* — والملصق هو اللي بيمنعها.
"""
from datetime import datetime

from app.extensions import db
from app.models.line import (KINDS, Line, OFFERED, OTHER, RISKY, UMBILICAL,
                             UMBILICAL_ARTERIAL, UMBILICAL_VENOUS)

#: The hospital's own dwell limit for a kind of line, in days. Not ours:
#: GAHAR leaves the CLABSI/CAUTI bundles to the hospital's policy (IPC
#: bundles a, b), and a number written here by the program would be a
#: clinical number nobody signed. Empty → no limit, no alert.
POLICY_KEY = "line_policy_days:"


def insert(patient, kind, user=None, site=None, size=None, label=None,
           kind_note=None, admission=None, visit=None, at=None, tip=None):
    """قسطرة أو أنبوبة اتركّبت. المتصل بيعمل commit.

    «سُرّية» من غير وريدي/شرياني ما بقتش بتتقبل لتركيب جديد: هي اللي
    كانت بتخلّي الشريان السُّرّي يعدّي من غير ملصق.
    """
    if patient is None:
        raise ValueError("no patient")
    if kind not in OFFERED:
        raise ValueError("unknown kind")
    row = Line(patient_id=patient.id, kind=kind,
               admission_id=getattr(admission, "id", None),
               visit_id=getattr(visit, "id", None),
               inserted_by_id=getattr(user, "id", None),
               site=(site or "").strip()[:80] or None,
               size=(size or "").strip()[:20] or None,
               label=(label or "").strip()[:80] or None,
               kind_note=(kind_note or "").strip()[:80] or None,
               tip=(tip or "").strip()[:80] or None)
    if at is not None:
        row.inserted_at = at
    db.session.add(row)
    return row


def label(row, text):
    """(ب) الملصق. المتصل بيعمل commit."""
    if row is None:
        raise ValueError("no line")
    row.label = (text or "").strip()[:80] or None
    return row


def set_tip(row, text):
    """مكان الطرف بعد الأشعة. المتصل بيعمل commit."""
    if row is None:
        raise ValueError("no line")
    row.tip = (text or "").strip()[:80] or None
    return row


SIDES = {"venous": UMBILICAL_VENOUS, "arterial": UMBILICAL_ARTERIAL}


def set_side(row, side):
    """«سُرّية» قديمة: الطبيب أو الممرضة بيقولوا وريدي ولا شرياني.

    **البرنامج ما بيخمّنش.** والتحديد بيتعمل مرة واحدة على القديمة بس —
    قسطرة نوعها معروف ما بيتغيّرش نوعها من هنا. المتصل بيعمل commit.
    """
    if row is None or row.kind != UMBILICAL:
        raise ValueError("not an unspecified umbilical line")
    if side not in SIDES:
        raise ValueError("unknown side")
    row.kind = SIDES[side]
    return row


# ----------------------------------------- مدة سياسة المستشفى لكل نوع ----
def policy():
    """``{kind: days}`` — بس الأنواع اللي المستشفى كتبت لها رقم."""
    from app.models import Setting

    out = {}
    for key, value in (Setting.group(POLICY_KEY.rstrip(":")) or {}).items():
        try:
            days = int(value)
        except (TypeError, ValueError):
            continue
        kind = key.split(":", 1)[-1]
        if kind in KINDS and days > 0:
            out[kind] = days
    return out


def set_policy(kind, days):
    """رقم المستشفى لنوع، أو فاضي يشيله. المتصل بيعمل commit."""
    from app.models import Setting

    if kind not in KINDS:
        raise ValueError("unknown kind")
    try:
        days = int(days) if str(days or "").strip() else 0
    except (TypeError, ValueError):
        raise ValueError("not a number")
    if days < 0 or days > 365:
        raise ValueError("out of range")
    Setting.set(POLICY_KEY + kind, str(days) if days else "")


def over_policy(limit=200, rules=None):
    """قسطرة لسه مركّبة ووصلت لمدة سياسة المستشفى لنوعها.

    من غير رقم المستشفى لنوع، النوع ده ساكت — ده سؤال سياسة مش رقم
    عندنا. ``rules`` بتتبعت لو المتصل قراها خلاص.
    """
    rules = policy() if rules is None else rules
    if not rules:
        return []
    rows = (Line.query
            .filter(Line.removed_at.is_(None), Line.kind.in_(list(rules)))
            .order_by(Line.inserted_at)
            .limit(limit).all())
    return [row for row in rows if row.days_in >= rules[row.kind]]


def maps_for(patient_ids):
    """``{patient_id: [line, …]}`` — خريطة كل طفل في استعلام واحد، للوحة
    القسم (د): التسليم بيتقرا من اللوحة، والخريطة لازم تبقى عليها."""
    ids = [i for i in patient_ids if i]
    if not ids:
        return {}
    out = {}
    for row in (Line.query
                .filter(Line.patient_id.in_(ids), Line.removed_at.is_(None))
                .order_by(Line.inserted_at).all()):
        out.setdefault(row.patient_id, []).append(row)
    return out


def remove(row, user=None, reason=None, at=None):
    """اتشالت. **لحظة مش مسح** — مدة بقائها سؤال الملف محتاج إجابته.

    ومرة واحدة: تاني ضغطة بتسيب أول لحظة، لأن الأولى هي اللي حصلت.
    """
    if row is None:
        raise ValueError("no line")
    if row.removed_at is None:
        row.removed_at = at or datetime.utcnow()
        row.removed_by_id = getattr(user, "id", None)
        row.removal_reason = (reason or "").strip()[:120] or None
    return row


def for_patient(patient_id, limit=100):
    """كل اللي اتركّب للطفل ده، أحدث الأول — اللي مركّب واللي اتشال."""
    if not patient_id:
        return []
    return (Line.query
            .filter(Line.patient_id == patient_id)
            .order_by(Line.inserted_at.desc(), Line.id.desc())
            .limit(limit).all())


def map_for(patient_id):
    """**خريطة القساطر** — اللي مركّب دلوقتي بس، أقدم الأول.

    أقدم الأول عن قصد: القسطرة اللي بقالها أطول هي اللي السؤال عليها في
    التسليم، مش آخر واحدة اتركّبت.
    """
    if not patient_id:
        return []
    return (Line.query
            .filter(Line.patient_id == patient_id,
                    Line.removed_at.is_(None))
            .order_by(Line.inserted_at)
            .all())


# **ومفيش `in_place()` تجيب كل اللي مركّب في المكان كله.** كتبتها
# بالتماثل مع باقي الوحدات، والحارس وقفها: `CSS.03` بيطلب **خريطة
# للطفل** (د) مش جرد للمبنى، ومفيش شاشة محتاجة القايمة دي — الممرضة
# بتبصّ على خريطة مريضها، ولوحة المتابعة بتبصّ على **اللي غلط** مش على
# كل حاجة مركّبة. مكتوبة هنا علشان حد ما يرجّعهاش بالتماثل تاني.


def unlabelled_high_risk(limit=200):
    """**قسطرة عالية الخطورة من غير ملصق** — `CSS.03` (ب).

    وده أخطر صف في الملف ده: النية بتقول إن الخطر هو دخول المادة الغلط
    من **الطريق الغلط**، والملصق هو اللي بيمنعه. وقايمة زي دي مكانش
    ينفع تتعمل من غير ما القساطر نفسها تبقى متسجّلة.
    """
    return [row for row in (Line.query
                            .filter(Line.removed_at.is_(None),
                                    Line.kind.in_(RISKY))
                            .order_by(Line.inserted_at)
                            .limit(limit).all())
            if not row.labelled]


def unnamed_other(limit=200):
    """نوع «تاني» ومحدّش كتب هو إيه.

    الخانة دي موجودة علشان العيادة تكتب اللي إحنا ما نعرفوش — وصف
    مكتوب فيه «تاني» وبس مش بيقول حاجة لحد بيقرا خريطة تسليم.
    """
    return [row for row in (Line.query
                            .filter(Line.removed_at.is_(None),
                                    Line.kind == OTHER)
                            .order_by(Line.inserted_at)
                            .limit(limit).all())
            if not (row.kind_note or "").strip()]


def still_in_after_discharge(limit=200):
    """قسطرة لسه مكتوبة «مركّبة» والطفل خرج.

    **وده سؤال مش اتهام.** يا إما حد نسي يسجّل الشيل، يا إما الطفل راح
    البيت وهي فيه فعلاً — والاتنين محتاجين حد يبصّ، والاتنين ما كانش
    ليهم شاشة.
    """
    from app.models import Admission

    rows = (db.session.query(Line, Admission)
            .join(Admission, Line.admission_id == Admission.id)
            .filter(Line.removed_at.is_(None),
                    Admission.discharged_at.isnot(None))
            .order_by(Line.inserted_at)
            .limit(limit).all())
    return [{"line": line, "stay": stay} for line, stay in rows]
