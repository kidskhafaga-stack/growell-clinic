"""حساب العيلة في شاشة التحصيل — RECEPTION_MONEY_PLAN.md ح-٢.

The collect screen said nothing about money already owed or held: a family
paid today's visit and left with last month's bill still open, and a family
with credit on its account paid cash for a visit the credit could have
covered. The screen says both now. The credit moves only when the cashier
ticks it — it is the family's money — and an old bill is collected on its own
page; nothing is moved onto today's bill by itself.
"""
from datetime import date

import pytest

from tests.test_collect_screen import desk, owing  # noqa: F401 — fixtures


def _bill(clinic, patient_id, amount, paid=0):
    from app.models import Invoice, InvoiceItem, Payment
    from app.utils.finance import generate_invoice_number

    with clinic["app"].app_context():
        db = clinic["db"]
        inv = Invoice(invoice_number=generate_invoice_number(), patient_id=patient_id,
                      invoice_date=date(2026, 11, 1))
        db.session.add(inv)
        db.session.flush()
        db.session.add(InvoiceItem(invoice_id=inv.id, description="كشف", unit_price=amount, quantity=1))
        if paid:
            db.session.add(Payment(invoice_id=inv.id, amount=paid, method="cash"))
        db.session.flush()
        inv.recalc_status()
        db.session.commit()
        return inv.id, inv.invoice_number


def _sibling(clinic):
    from app.models import Family, Patient

    with clinic["app"].app_context():
        db = clinic["db"]
        child = db.session.get(Patient, clinic["ids"]["child"])
        if not child.family_id:
            fam = Family(family_name="عيلة التجربة")
            db.session.add(fam)
            db.session.flush()
            child.family_id = fam.id
        sib = Patient(full_name="أخت الطفل", date_of_birth=date(2022, 5, 5), gender="female",
                      family_id=child.family_id, patient_number="P-SIB")
        db.session.add(sib)
        db.session.commit()
        return sib.id


def _page(desk, clinic):
    res = desk.get(f"/finance/collect/{clinic['ids']['child']}")
    assert res.status_code == 200
    return res.get_data(as_text=True)


# ------------------------------------------------------------------ owed
def test_nothing_is_said_when_nothing_is_owed(owing, desk):  # noqa: F811
    assert "data-family-owed" not in _page(desk, owing)


def test_the_childs_and_the_siblings_open_bills_are_named(owing, desk):  # noqa: F811
    mine, n_mine = _bill(owing, owing["ids"]["child"], 300, paid=100)
    sib = _sibling(owing)
    theirs, n_theirs = _bill(owing, sib, 150)
    _bill(owing, owing["ids"]["child"], 80, paid=80)  # settled — not owed
    page = _page(desk, owing)
    assert "data-family-owed" in page
    assert f'data-owed-bill="{mine}"' in page and f'data-owed-bill="{theirs}"' in page
    assert n_mine in page and n_theirs in page and "أخت الطفل" in page
    owed = page[page.index("data-family-owed"):page.index("<!-- Services / charges -->")]
    assert "350" in owed  # 200 left on mine + 150 on theirs
    # Each opens its own page; today's form is not given the old bill.
    assert f"/finance/invoices/{mine}" in owed


def test_another_familys_bill_is_not_shown(owing, desk):  # noqa: F811
    from app.models import Patient

    with owing["app"].app_context():
        db = owing["db"]
        other = Patient(full_name="طفل تاني", date_of_birth=date(2021, 1, 1), gender="male",
                        patient_number="P-OTHER")
        db.session.add(other)
        db.session.commit()
        other_id = other.id
    _bill(owing, other_id, 500)
    assert "data-family-owed" not in _page(desk, owing)


def test_todays_bills_are_not_old_bills(owing, desk):  # noqa: F811
    """Today's invoice is the visit itself or on the cashier's own list; the
    card is for money left over from before."""
    from app.models import Invoice
    from app.utils.clock import local_today

    inv_id, number = _bill(owing, owing["ids"]["child"], 120)
    with owing["app"].app_context():
        owing["db"].session.get(Invoice, inv_id).invoice_date = local_today()
        owing["db"].session.commit()
    assert "data-family-owed" not in _page(desk, owing)


# ---------------------------------------------------------------- credit
def _credit(clinic, amount):
    from app.models import Patient, Setting
    from app.utils import patient_credit

    with clinic["app"].app_context():
        db = clinic["db"]
        Setting.set(patient_credit.MODE_KEY, "on")
        patient_credit.take(db.session.get(Patient, clinic["ids"]["child"]), amount, "instapay")
        db.session.commit()


def _collect(desk, clinic, **extra):
    data = {
        "line_desc": "جلسة تنفس", "line_service_id": str(clinic["ids"]["nebul"]),
        "line_price": "150", "line_qty": "1", "line_no_commission": "0",
        "line_brand_id": "", "line_dose_id": "", "line_vs_id": "",
        "line_dose_number": "", "discount_id": "none",
        "amount": "0", "method": "cash",
    }
    data.update(extra)
    return desk.post(f"/finance/collect/{clinic['ids']['child']}", data=data, follow_redirects=True)


def _last(clinic):
    from app.models import Invoice

    with clinic["app"].app_context():
        inv = (Invoice.query.filter_by(patient_id=clinic["ids"]["child"])
               .order_by(Invoice.id.desc()).first())
        return inv.total, inv.paid, sorted(p.method for p in inv.payments)


def test_the_credit_is_offered_when_the_family_holds_some(owing, desk):  # noqa: F811
    assert 'name="use_credit"' not in _page(desk, owing)
    _credit(owing, 100)
    page = _page(desk, owing)
    assert 'name="use_credit"' in page and 'data-credit-held="100.00"' in page


def test_the_credit_moves_only_when_ticked(owing, desk):  # noqa: F811
    _credit(owing, 100)
    _collect(desk, owing)
    total, paid, methods = _last(owing)
    assert paid == 0 and methods == []
    from app.utils import patient_credit
    with owing["app"].app_context():
        assert patient_credit.balance(owing["ids"]["child"]) == 100


def test_ticked_it_pays_what_it_can_and_the_rest_is_still_owed(owing, desk):  # noqa: F811
    from app.models import CREDIT_METHOD
    from app.utils import patient_credit

    _credit(owing, 100)
    _collect(desk, owing, use_credit="1")
    total, paid, methods = _last(owing)
    assert total == 150 and paid == 100 and methods == [CREDIT_METHOD]
    with owing["app"].app_context():
        assert patient_credit.balance(owing["ids"]["child"]) == 0


def test_credit_bigger_than_the_bill_pays_the_bill_and_keeps_the_rest(owing, desk):  # noqa: F811
    from app.utils import patient_credit

    _credit(owing, 400)
    _collect(desk, owing, use_credit="1")
    total, paid, _ = _last(owing)
    assert paid == total == 150
    with owing["app"].app_context():
        assert patient_credit.balance(owing["ids"]["child"]) == 250


@pytest.mark.parametrize("key", ["owed_title", "owed_collect", "owed_hint", "use_credit"])
def test_the_words_are_in_both_languages(key):
    from app.i18n import _load_translations, _lookup
    tr = _load_translations()
    assert _lookup(tr, "ar", f"checkout.{key}") and _lookup(tr, "en", f"checkout.{key}")
