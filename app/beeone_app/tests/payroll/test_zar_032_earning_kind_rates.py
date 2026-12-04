# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Rates and calculation base of Earning Deduction Kind (ZAR-032), docs/зарплата/види-нарахувань-і-утримань.md
(sections «Алгоритми», «Поведінка полів › ТЧ «Ставки»», «ТЧ «База розрахунку»»).

Acceptance criteria:
- AC1: ZAR-032 реалізовано відповідно до docs.
- AC2: Усі тести цього файлу проходять (кожен ≤ 20 с), і повторно на тому ж стеку.

Decisions where the task text leaves room (the team builds on them):
- D1 the default of ``valid_from`` (1 January of the current year) is applied on save, before the mandatory
  check, to a rate row saved without a date; the year comes from ``frappe.utils.nowdate()`` read at call time
  (``self.on_date`` freezes it).
- D2 the checks of «База розрахунку» (self, duplicate, cycle) run BEFORE the calc_order check of ZAR-031, otherwise a
  self-reference or a cycle is always reported as «розраховується раніше».
- D3 ``rate_for_month(kind, year, month)`` takes the kind name (code); the error is a frappe.ValidationError.
- D4 ``min_base``/``max_base`` in a method other than ``ssc`` are hidden (``depends_on``) and then either rejected
  or cleared on save: the test accepts both.
- D5 visibility of the tables is the ``depends_on`` of the parent fields ``rates`` and ``base_kinds``.

Deferred without stubs (the objects do not exist yet): predefined Tax Kind records (`tax` of pit / military_levy /
ssc, ZAR-033) and the settings right «Налаштування зарплати» (the DocType permits roles «Адміністратор» and
«Бухгалтер»); the rate in payroll calculation (ZAR-044…ZAR-049).
"""

from decimal import Decimal

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.finance import make_income_expense_item
from beeone_app.tests.factories.payroll import make_earning_deduction_kind

DOCTYPE = "Earning Deduction Kind"
RATE_METHODS = ("pit", "military_levy", "ssc", "sales_percent", "percent_of_base")
RANGE_ERROR = "Ставка в рядку 1 поза діапазоном 0…100"
NO_RATE_ERROR = "Вкажіть хоча б одну ставку"
MAX_MIN_ERROR = "Максимальна база не більша за мінімальну (рядок 1)"
CYCLE_ERROR = "Цикл у базі розрахунку"


def _rates():
    from beeone_app.payroll import rates

    return rates


def _tag():
    return make_tag().lower()


def _levy(method, **values):
    """A deduction kind with PIT / military levy method, or an employer contribution with SSC."""
    data = {"calc_method": method, "is_taxable": 0, "in_ssc_base": 0, "income_expense_item": None}
    if method == "ssc":
        data.update(earning_class="employer_contribution", calc_order=100, income_expense_item=make_income_expense_item().name)
    else:
        data.update(earning_class="deduction", calc_order=80)
    data.update(values)
    return make_earning_deduction_kind(**data)


def _percent(base_names, **values):
    """An accrual with the method «percent of base»."""
    data = {
        "calc_method": "percent_of_base",
        "calc_order": 50,
        "base_kinds": [{"base_kind": name} for name in base_names],
    }
    data.update(values)
    return make_earning_deduction_kind(**data)


def _row_error(rows, method="pit"):
    return lambda: _levy(method, rates=rows)


class TestZar032EarningKindRates(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)

    def assertRejected(self, fn, text=None):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        if text:
            self.assertIn(text, str(ctx.exception))

    # ------------------------------------------------------------- valid_from
    def test_valid_from_default_jan_first(self):
        with self.on_date("2026-03-15"):
            kind = _levy("pit", rates=[{"rate_percent": 18}])
        self.assertEqual(str(frappe.get_doc(DOCTYPE, kind.name).rates[0].valid_from), "2026-01-01")
        with self.on_date("2027-08-01"):
            kind = _levy("pit", rates=[{"rate_percent": 18}])
        self.assertEqual(str(frappe.get_doc(DOCTYPE, kind.name).rates[0].valid_from), "2027-01-01")

    def test_valid_from_given_is_kept(self):
        with self.on_date("2026-03-15"):
            kind = _levy("pit", rates=[{"valid_from": "2025-07-01", "rate_percent": 18}])
        self.assertEqual(str(frappe.get_doc(DOCTYPE, kind.name).rates[0].valid_from), "2025-07-01")

    def test_valid_from_duplicate(self):
        rows = [
            {"valid_from": "2026-01-01", "rate_percent": 18},
            {"valid_from": "2026-01-01", "rate_percent": 19},
        ]
        self.assertRejected(_row_error(rows), "Дата 01.01.2026 повторюється")
        rows[1]["valid_from"] = "2026-07-01"
        self.assertEqual(len(_row_error(rows)().rates), 2)

    def test_pit_requires_a_rate_row(self):
        for method in ("pit", "military_levy", "ssc"):
            self.assertRejected(lambda m=method: _levy(m), NO_RATE_ERROR)
            self.assertRejected(lambda m=method: _levy(m, rates=[]), NO_RATE_ERROR)
        self.assertTrue(_levy("military_levy", rates=[{"valid_from": "2026-01-01", "rate_percent": 5}]).name)

    def test_rates_not_required_for_other_methods(self):
        self.assertTrue(make_earning_deduction_kind().name)
        self.assertTrue(make_earning_deduction_kind(calc_method="manual").name)

    def test_rate_table_visibility(self):
        depends_on = frappe.get_meta(DOCTYPE).get_field("rates").depends_on or ""
        for method in RATE_METHODS:
            self.assertIn(method, depends_on)
        for method in ("fixed", "salary", "manual", "hourly", "piecework"):
            self.assertNotIn(f'"{method}"', depends_on.replace("'", '"'))
            self.assertNotIn(f"'{method}'", depends_on)

    # ----------------------------------------------------------- rate_percent
    def test_rate_range(self):
        kind = _levy("pit", rates=[{"valid_from": "2026-01-01", "rate_percent": 100}])
        self.assertEqual(float(frappe.get_doc(DOCTYPE, kind.name).rates[0].rate_percent), 100.0)
        self.assertTrue(_levy("pit", rates=[{"valid_from": "2026-01-01", "rate_percent": 0}]).name)
        for value in (100.0001, -1):
            self.assertRejected(_row_error([{"valid_from": "2026-01-01", "rate_percent": value}]), RANGE_ERROR)

    def test_rate_range_error_names_the_row(self):
        rows = [
            {"valid_from": "2026-01-01", "rate_percent": 18},
            {"valid_from": "2026-07-01", "rate_percent": 101},
        ]
        self.assertRejected(_row_error(rows), "Ставка в рядку 2 поза діапазоном 0…100")

    def test_rate_percent_default_zero(self):
        kind = _levy("pit", rates=[{"valid_from": "2026-01-01"}])
        self.assertEqual(float(frappe.get_doc(DOCTYPE, kind.name).rates[0].rate_percent), 0.0)

    # ---------------------------------------------------------- min / max base
    def test_min_max_only_for_ssc(self):
        rows = [{"valid_from": "2026-01-01", "rate_percent": 18, "min_base": 8647}]
        try:
            kind = _levy("pit", rates=rows)
        except frappe.ValidationError:
            pass
        else:
            self.assertFalse(frappe.get_doc(DOCTYPE, kind.name).rates[0].min_base)
        rows = [{"valid_from": "2026-01-01", "rate_percent": 22, "min_base": 8647, "max_base": 129705}]
        saved = frappe.get_doc(DOCTYPE, _levy("ssc", rates=rows).name).rates[0]
        self.assertEqual((float(saved.min_base), float(saved.max_base)), (8647.0, 129705.0))

    def test_max_not_greater_than_min(self):
        for min_base, max_base in ((8647, 8647), (8647, 100)):
            rows = [{"valid_from": "2026-01-01", "rate_percent": 22, "min_base": min_base, "max_base": max_base}]
            self.assertRejected(_row_error(rows, "ssc"), MAX_MIN_ERROR)
        for rows in (
            [{"valid_from": "2026-01-01", "rate_percent": 22, "min_base": 8647}],
            [{"valid_from": "2026-01-01", "rate_percent": 22, "max_base": 100}],
            [{"valid_from": "2026-01-01", "rate_percent": 22, "min_base": 0, "max_base": 0.01}],
        ):
            self.assertTrue(_row_error(rows, "ssc")().name)

    def test_negative_base_rejected(self):
        for field in ("min_base", "max_base"):
            rows = [{"valid_from": "2026-01-01", "rate_percent": 22, field: -1}]
            self.assertRejected(_row_error(rows, "ssc"))

    # --------------------------------------------------------------- base kinds
    def test_base_kind_only_accrual(self):
        deduction = make_earning_deduction_kind(
            earning_class="deduction", calc_method="fixed", calc_order=5, is_taxable=0, in_ssc_base=0,
            income_expense_item=None, payee=make_counterparty().name,
        )
        self.assertRejected(lambda: _percent([deduction.name], calc_order=50))
        accrual = make_earning_deduction_kind(calc_order=10)
        self.assertEqual(len(_percent([accrual.name]).base_kinds), 1)

    def test_base_kind_self_rejected(self):
        base = make_earning_deduction_kind(calc_order=10)
        title = f"Надбавка 10% {make_tag()}"
        kind = _percent([base.name], title=title, calc_order=20)
        kind.append("base_kinds", {"base_kind": kind.name})
        self.assertRejected(lambda: kind.save(ignore_permissions=True), f"Вид „{title}“ не може входити у власну базу")

    def test_base_kind_cycle_rejected(self):
        base = make_earning_deduction_kind(calc_order=10)
        first = _percent([base.name], calc_order=20)
        second = _percent([first.name], calc_order=30)
        first.reload()
        first.append("base_kinds", {"base_kind": second.name})
        self.assertRejected(lambda: first.save(ignore_permissions=True), CYCLE_ERROR)

    def test_base_kind_duplicate_rejected(self):
        base = make_earning_deduction_kind(calc_order=10)
        self.assertRejected(lambda: _percent([base.name, base.name], calc_order=20))
        other = make_earning_deduction_kind(calc_order=10)
        self.assertEqual(len(_percent([base.name, other.name], calc_order=20).base_kinds), 2)

    def test_percent_of_base_requires_base_row(self):
        self.assertRejected(lambda: _percent([]))
        base = make_earning_deduction_kind(calc_order=10)
        self.assertTrue(_percent([base.name]).name)

    def test_base_table_hidden_for_other_methods(self):
        depends_on = frappe.get_meta(DOCTYPE).get_field("base_kinds").depends_on or ""
        self.assertIn("percent_of_base", depends_on)
        for method in ("fixed", "salary", "manual", "pit", "military_levy", "ssc", "sales_percent"):
            self.assertNotIn(f'"{method}"', depends_on.replace("'", '"'))

    # ------------------------------------------------------------ real actions
    def test_accountant_saves_base_but_not_without_row(self):
        base = make_earning_deduction_kind(calc_order=10)
        item = make_income_expense_item().name
        data = {
            "doctype": DOCTYPE,
            "code": f"k_{_tag()}",
            "title": f"Надбавка {make_tag()}",
            "earning_class": "accrual",
            "calc_method": "percent_of_base",
            "calc_order": 20,
            "income_expense_item": item,
        }
        with self.as_user(["Бухгалтер"]):
            self.assertRejected(lambda: frappe.get_doc(data).insert(), None)
            data["base_kinds"] = [{"base_kind": base.name}]
            saved = frappe.get_doc(dict(data, code=f"k_{_tag()}", title=f"Надбавка {make_tag()}")).insert()
            self.assertEqual(len(saved.base_kinds), 1)

    def test_administrator_saves_rates_with_checks(self):
        data = {
            "doctype": DOCTYPE,
            "code": f"k_{_tag()}",
            "title": f"ПДФО {make_tag()}",
            "earning_class": "deduction",
            "calc_method": "pit",
            "calc_order": 80,
            "rates": [{"valid_from": "2026-01-01", "rate_percent": 101}],
        }
        with self.as_user(["Адміністратор"]):
            self.assertRejected(lambda: frappe.get_doc(data).insert(), RANGE_ERROR)
            data["rates"][0]["rate_percent"] = 18
            saved = frappe.get_doc(data).insert()
            self.assertEqual(len(saved.rates), 1)

    def test_accountant_cannot_add_rate_row(self):
        kind = _levy("pit", rates=[{"valid_from": "2026-01-01", "rate_percent": 18}])
        with self.as_user(["Бухгалтер"]):
            doc = frappe.get_doc(DOCTYPE, kind.name)
            doc.append("rates", {"valid_from": "2027-01-01", "rate_percent": 20})
            try:
                doc.save()
            except frappe.PermissionError:
                pass
        self.assertEqual(len(frappe.get_doc(DOCTYPE, kind.name).rates), 1)

    # ------------------------------------------------------------ rate_for_month
    def _pit(self, rows):
        return _levy("pit", title=f"ПДФО {make_tag()}", rates=rows)

    def test_rate_for_month_picks_latest_not_after_month_end(self):
        kind = self._pit([
            {"valid_from": "2026-07-01", "rate_percent": 19},
            {"valid_from": "2026-01-01", "rate_percent": 18},
        ])
        for month, expected, valid_from in ((3, 18, "2026-01-01"), (7, 19, "2026-07-01"), (6, 18, "2026-01-01")):
            result = _rates().rate_for_month(kind.name, 2026, month)
            self.assertEqual(result["rate"], Decimal(expected), month)
            self.assertIsInstance(result["rate"], Decimal)
            self.assertEqual(str(result["valid_from"]), valid_from)
            self.assertIsNone(result["min_base"])
            self.assertIsNone(result["max_base"])

    def test_rate_for_month_valid_from_inside_month(self):
        kind = self._pit([
            {"valid_from": "2026-01-01", "rate_percent": 18},
            {"valid_from": "2026-03-20", "rate_percent": 19},
        ])
        self.assertEqual(_rates().rate_for_month(kind.name, 2026, 3)["rate"], Decimal(19))
        self.assertEqual(_rates().rate_for_month(kind.name, 2026, 2)["rate"], Decimal(18))

    def test_rate_for_month_none(self):
        kind = self._pit([{"valid_from": "2026-01-01", "rate_percent": 18}])
        self.assertRejected(
            lambda: _rates().rate_for_month(kind.name, 2025, 12), f"Для виду „{kind.title}“ немає ставки на 12.2025"
        )

    def test_rate_for_month_returns_bases(self):
        kind = _levy("ssc", rates=[
            {"valid_from": "2026-01-01", "rate_percent": 22, "min_base": 8647, "max_base": 129705},
        ])
        result = _rates().rate_for_month(kind.name, 2026, 5)
        self.assertEqual(result["rate"], Decimal(22))
        self.assertEqual(result["min_base"], Decimal(8647))
        self.assertEqual(result["max_base"], Decimal(129705))

    def test_rate_change_does_not_touch_posted_documents(self):
        kind = self._pit([{"valid_from": "2026-01-01", "rate_percent": 18}])
        before = _rates().rate_for_month(kind.name, 2026, 3)
        kind.reload()
        kind.append("rates", {"valid_from": "2026-02-01", "rate_percent": 20})
        kind.save(ignore_permissions=True)
        self.assertEqual(_rates().rate_for_month(kind.name, 2026, 1)["rate"], before["rate"])
        self.assertEqual(_rates().rate_for_month(kind.name, 2026, 3)["rate"], Decimal(20))
