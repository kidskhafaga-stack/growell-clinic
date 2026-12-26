"""The money next to «اتطعّم» on the parents' follow-up screen.

The owner (٢٦ ديسمبر): «خلي الاثنين متاحين ليه فى المستشفيات ممكن يعمل كذا
خدمة وانا اختار ايه الي يظهر الزيارة كلها بالخدمات ولا التطعيم بس».

Held here: the dose alone is its own line on its bill; the whole visit is the
bill less what went back; a bill counts once; a dose with no bill is counted
apart and never priced from the list; a bill refunded whole is nothing; the
choice is kept, and the Excel file follows it.
"""
from datetime import datetime

from tests.test_parents_ask_about_a_vaccine import _rota
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401


def _seed(clinic, billed=True):
    from app.extensions import db
    from app.models import Invoice, InvoiceItem, ParentRequest, PatientVaccine, VaccineBrand
    from app.utils.clock import local_today

    _family(clinic)
    vid, _ = _rota(clinic)
    kid = clinic["ids"]["child"]
    with clinic["app"].app_context():
        brand = VaccineBrand.query.filter_by(vaccine_id=vid).first()
        inv = None
        if billed:
            inv = Invoice(invoice_number="INV-VAX-1", patient_id=kid, status="paid")
            db.session.add(inv)
            db.session.flush()
            db.session.add_all([
                InvoiceItem(invoice_id=inv.id, description="روتاريكس", unit_price=700, quantity=1,
                            vaccine_brand_id=brand.id),
                InvoiceItem(invoice_id=inv.id, description="كشف", unit_price=300, quantity=1)])
        now = datetime.utcnow()
        # two questions about the same vaccine — one dose, one bill
        db.session.add_all([ParentRequest(patient_id=kid, kind="vax", status="new", asked_at=now, vaccine_id=vid)
                            for _ in range(2)])
        db.session.add(PatientVaccine(patient_id=kid, vaccine_id=vid, brand_id=brand.id, dose_number=1,
                                      given_date=local_today(), invoice_id=inv.id if inv else None))
        db.session.commit()
        return inv.id if inv else None


def _vax(clinic):
    from app.utils import parents_stats as ps
    from app.utils.clock import local_today

    with clinic["app"].app_context():
        today = local_today()
        return {a["key"]: a for a in ps.report(today, today)["actions"]}["vax"]


def test_the_dose_alone_and_the_whole_visit_each_counted_once(clinic):
    _seed(clinic)
    vax = _vax(clinic)
    assert vax["came"]["vaccinated"] == 2
    assert vax["money"] == {"dose": 700.0, "visit": 1000.0, "unbilled": 0, "mode": "dose"}


def test_the_choice_is_kept_and_the_screen_and_excel_follow_it(clinic):
    import io

    from openpyxl import load_workbook

    _seed(clinic)
    boss = clinic["sign_in"]("boss")
    page = boss.get("/reports/parents-online").get_data(as_text=True)
    assert 'data-ps-vax-money="dose"' in page and 'data-ps-money-mode="visit"' in page
    assert "<b>700.00\xa0ج.م</b>" in page

    back = boss.post("/reports/parents-online/vax-money", data={"mode": "visit"})
    assert back.status_code == 302 and "vax-money" in back.headers["Location"]
    page = boss.get("/reports/parents-online").get_data(as_text=True)
    assert 'data-ps-vax-money="visit"' in page and "<b>1,000.00\xa0ج.م</b>" in page
    assert _vax(clinic)["money"]["mode"] == "visit"

    boss.post("/reports/parents-online/vax-money", data={"mode": "anything"})   # ignored
    assert _vax(clinic)["money"]["mode"] == "visit"

    book = load_workbook(io.BytesIO(boss.get("/reports/parents-online/export.xlsx").data))
    cells = [str(c.value) for row in book.worksheets[7].iter_rows() for c in row]
    assert any("1000.00" in c for c in cells)

    desk = clinic["sign_in"]("desk")
    assert desk.post("/reports/parents-online/vax-money", data={"mode": "dose"}).status_code in (302, 403)
    assert _vax(clinic)["money"]["mode"] == "visit"


def test_a_dose_with_no_bill_is_counted_apart(clinic):
    _seed(clinic, billed=False)
    money = _vax(clinic)["money"]
    assert money["dose"] == 0 and money["visit"] == 0 and money["unbilled"] == 1
    page = clinic["sign_in"]("boss").get("/reports/parents-online").get_data(as_text=True)
    assert "data-ps-unbilled" in page


def test_a_bill_refunded_whole_brings_nothing(clinic):
    from app.extensions import db
    from app.models import Invoice

    inv_id = _seed(clinic)
    with clinic["app"].app_context():
        db.session.get(Invoice, inv_id).status = "refunded"
        db.session.commit()
    money = _vax(clinic)["money"]
    assert money["dose"] == 0 and money["visit"] == 0
