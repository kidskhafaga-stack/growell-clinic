"""قواعد الشكل — RECEPTION_MONEY_PLAN.md ش-١.

The owner, 20 Dec 2026: «التنسيق والمحازة مهمة جداً بالنسبالى فى التصميم والشكل
العام علشان راحة المستخدمة». On the cashier screen «400.00» sat on one line
and «ج.م» on the next, six figure cards came out as five and an orphan, and the
open-shift fields stood at different heights because of the hint under one.
The rules, for the whole program, with the cashier screen first:

* a figure and its currency never split — the money filter joins them with a
  no-break space, so no screen can break them;
* figure cards spread evenly — six are one row of six, two of three, three of
  two, never five and one;
* numbers in tables sit on one side, digit under digit;
* buttons in a row are one width.
"""
import os

from tests.test_money_that_went_back import billed  # noqa: F401

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_a_figure_and_its_currency_never_split(clinic):
    from app.utils.money import format_money

    with clinic["app"].test_request_context():
        from flask import g

        g.lang = "ar"
        assert format_money(400) == "400.00\u00a0ج.م"
        g.lang = "en"
        assert "\u00a0" in format_money(400) and " " not in format_money(400)


def test_the_theme_carries_the_rules():
    css = open(os.path.join(ROOT, "app/static/css/theme.css"), encoding="utf-8").read()
    assert "white-space: nowrap; font-variant-numeric: tabular-nums;" in css
    assert ".stat-grid--six { grid-template-columns: repeat(6, minmax(0, 1fr)); }" in css
    assert "td.num, th.num { text-align: end;" in css


def test_the_cashier_screen_follows_them(billed):  # noqa: F811
    page = billed["sign_in"]("boss").get("/finance/cashier").get_data(as_text=True)
    assert "stat-grid stat-grid--six" in page
    assert "400.00\u00a0ج.م" in page or "200.00\u00a0ج.م" in page
    assert 'class="so-form" data-shift-open' in page
    assert '<div class="so-acts">' in page
    assert ".so-acts { grid-column:1 / -1; display:grid; grid-template-columns:repeat(3, minmax(0, 220px));" in page
    assert 'class="cash-pair"' in page
