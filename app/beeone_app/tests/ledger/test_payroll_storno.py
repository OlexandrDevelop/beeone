# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2815: the negative (storno) rows of Payroll Accrual are posted by red storno.

Source of truth: docs/бухоблік/проводки-документів.md (ЗП-1…ЗП-5, РЕЗ-6), docs/зарплата/нарахування-зарплати.md (А5: the PIT
row «може бути від'ємним — сторно»), docs/зарплата/регістр-нарахування-і-утримання.md («сторно (від'ємні рядки) — від'ємні
суми»).

- AC1 a negative accrual / PIT / military levy / other withholding / ЄСВ row gives the entry of the positive row with a minus;
- AC2 after a recalculation of the month down the turnovers of 661, 6411, 642, 651 equal the totals of the register
  «Нарахування і утримання» (real documents on PostgreSQL);
- AC3 the storno of vacation pay covered by the vacation reserve gives back the use of 471 (Дт 471 Кт 661 / 651 with a minus).
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()
ACCRUAL = "Payroll Accrual"


class TestStornoRowsPostings(PostingCase):
    """AC1 on the engine: the same Дт / Кт and subconto as the positive row, the amount with a minus."""

    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        tax = lambda code: frappe.db.get_value("Tax Kind", {"code": code})
        self.pit, self.levy, self.ssc = tax("pit"), tax("military_levy"), tax("ssc")
        self.salary = make_earning_deduction_kind()
        self.pit_kind = make_earning_deduction_kind(earning_class="deduction", is_taxable=0, in_ssc_base=0, calc_method="pit", tax=self.pit, rates=[{"valid_from": "2026-01-01", "rate_percent": 18}])
        self.levy_kind = make_earning_deduction_kind(earning_class="deduction", is_taxable=0, in_ssc_base=0, calc_method="military_levy", tax=self.levy, rates=[{"valid_from": "2026-01-01", "rate_percent": 5}])
        self.alimony = make_earning_deduction_kind(earning_class="deduction", is_taxable=0, in_ssc_base=0, payee=self.supplier)
        self.ssc_kind = make_earning_deduction_kind(earning_class="employer_contribution", is_taxable=0, in_ssc_base=0, calc_method="ssc", tax=self.ssc, rates=[{"valid_from": "2026-01-01", "rate_percent": 22}])

    def _doc(self, sign):
        employee = "Пр-5"
        return make_doc(
            ACCRUAL,
            self.payer,
            currency=self.currency,
            department=self.department,
            accruals=[{"idx": 1, "employee": employee, "earning_kind": self.salary.name, "income_expense_item": self.salary.income_expense_item, "amount": sign * 10000}],
            deductions=[
                {"idx": 1, "employee": employee, "earning_kind": self.pit_kind.name, "amount": sign * 1800},
                {"idx": 2, "employee": employee, "earning_kind": self.levy_kind.name, "amount": sign * 500},
                {"idx": 3, "employee": employee, "earning_kind": self.alimony.name, "amount": sign * 300},
            ],
            contributions=[{"idx": 1, "employee": employee, "earning_kind": self.ssc_kind.name, "amount": sign * 2200}],
        )

    def test_every_negative_row_is_red_storno_of_the_positive_entry(self):
        positive, negative = entries(self._doc(1)), entries(self._doc(-1))
        self.assertEqual(codes(negative), ["ЗП-1", "ЗП-2", "ЗП-3", "ЗП-4", "ЗП-5"])
        self.assertEqual(codes(negative), codes(positive))
        for plus, minus in zip(positive, negative):
            code = plus["rule_code"]
            for key in ("account_dr", "account_cr", "subconto_dr", "subconto_cr"):
                self.assertEqual(minus[key], plus[key], f"{code} {key}")
            self.assertEqual(Decimal(str(minus["amount"])), -Decimal(str(plus["amount"])), code)
            self.assertLess(Decimal(str(minus["amount"])), 0, code)

    def test_storno_accounts(self):
        result = by_code(entries(self._doc(-1)))
        self.assertEqual((result["ЗП-1"]["account_cr"], result["ЗП-1"]["amount"]), ("661", -10000))
        self.assertEntry(result["ЗП-2"], "661", "6411", -1800, dr__employee="Пр-5", cr__tax_kind=self.pit)
        self.assertEntry(result["ЗП-3"], "661", "642", -500, dr__employee="Пр-5", cr__tax_kind=self.levy)
        self.assertEntry(result["ЗП-4"], "661", "685", -300, dr__employee="Пр-5", cr__counterparty=self.supplier)
        self.assertEqual((result["ЗП-5"]["account_cr"], result["ЗП-5"]["amount"]), ("651", -2200))


class PayrollLedgerCase(BeeOneTestCase):
    """Real posted Payroll Accrual documents of one employee with «Відображати в бухобліку»."""

    def setUp(self):
        super().setUp()
        from beeone_app.ledger.resolver import clear_account_cache
        from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds
        from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.ledger import make_ledger_policy
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind, make_employee, make_employee_history

        clear_account_cache()
        ensure_predefined_kinds()
        self.addCleanup(clear_settings_cache)
        self.currency = make_currency("UAH").name
        self.org = make_organization().name
        make_ledger_policy(organization=self.org, period="2026-01-01")
        for key, value in {
            "accounting_start_date": "2026-01-01",
            "use_payroll": 1,
            "accounting_currency": self.currency,
            "default_organization": self.org,
            "default_business_line": make_business_line().name,
        }.items():
            frappe.db.set_single_value("BeeOne Settings", key, value)
        clear_settings_cache()
        self.employee = make_employee(organization=self.org, hire_date="2026-01-01").name
        self.department = make_business_unit(unit_type="department").name
        make_employee_history(employee=self.employee, period="2026-01-01", is_working=1, employment_type="main",
                              department=self.department)
        self.item = make_income_expense_item().name
        self.salary = make_earning_deduction_kind(calc_method="manual").name
        # a recalculation is posted with net pay ≥ 0 (docs/зарплата/нарахування-зарплати.md, «Перевірки»): the storno comes with
        # an accrual outside the bases of PIT and ЄСВ
        self.free = make_earning_deduction_kind(calc_method="manual", is_taxable=0, in_ssc_base=0).name

    def accrual(self, amount, kind=None, posting_date="2026-03-31", free=0):
        from beeone_app.payroll.accrual_calc import recalc_deductions

        analytics = {"expense_account": "92", "department": self.department, "income_expense_item": self.item,
                     "business_line": frappe.db.get_single_value("BeeOne Settings", "default_business_line")}
        rows = [{"employee": self.employee, "earning_kind": kind or self.salary, "amount": amount, **analytics}]
        if free:
            # its own expense account: the engine joins the entries of the same accounts and subconto
            rows.append({"employee": self.employee, "earning_kind": self.free, "amount": free, **analytics, "expense_account": "93"})
        doc = frappe.get_doc({
            "doctype": ACCRUAL,
            "organization": self.org,
            "reflect_in_ledger": 1,
            "pay_period": "2026-03-01",
            "posting_date": posting_date,
            "accruals": rows,
        })
        recalc_deductions(doc)
        # T-2830 (F-403): the PIT / military levy rows of a storno document keep the negative base of the document (А5)
        doc.insert(ignore_permissions=True)
        doc.submit()
        return doc

    def ledger(self, names, rule=None):
        filters = {"registrar_type": ACCRUAL, "registrar": ["in", names]}
        if rule:
            filters["rule_code"] = rule
        return frappe.get_all("Ledger Entry", filters=filters, fields=["account_dr", "account_cr", "amount", "rule_code"])

    def turnover(self, names, account, side):
        return sum((Decimal(str(e.amount)) for e in self.ledger(names) if e[f"account_{side}"] == account), Decimal(0))

    def register(self, names, record_kind, kind=None):
        filters = {"registrar_type": ACCRUAL, "registrar": ["in", names], "record_kind": record_kind}
        if kind:
            filters["earning_kind"] = kind
        return sum((Decimal(str(r.amount)) for r in frappe.get_all("Payroll Register", filters=filters, fields=["amount"])), Decimal(0))


class TestRecalculationDownReconciles(PayrollLedgerCase):
    """AC2: a month recalculated down — the ledger equals the register «Нарахування і утримання»."""

    def test_turnovers_equal_the_register_after_the_recalculation_down(self):
        first = self.accrual(20000)
        storno = self.accrual(-5000, posting_date="2026-04-05", free=6000)
        pit = frappe.db.get_value("Earning Deduction Kind", {"code": "pit"})
        levy = frappe.db.get_value("Earning Deduction Kind", {"code": "military_levy"})
        # the recalculation gives negative PIT, military levy and ЄСВ rows (the storno of the month)
        self.assertTrue(storno.deductions and storno.contributions)
        for row in list(storno.deductions) + list(storno.contributions):
            self.assertLess(row.amount, 0, row.earning_kind)
        # F-403: the PIT and military levy rows are posted with the negative base of the document (-5000)
        bases = {r.earning_kind: Decimal(str(r.base_amount)) for r in storno.deductions}
        self.assertEqual((bases[pit], bases[levy]), (Decimal("-5000"), Decimal("-5000")))
        self.assertIn("ЗП-1", [e.rule_code for e in self.ledger([storno.name])])

        names = [first.name, storno.name]
        self.assertEqual(self.turnover(names, "661", "cr"), self.register(names, "accrued"))
        self.assertEqual(self.turnover(names, "661", "dr"), self.register(names, "withheld"))
        self.assertEqual(self.turnover(names, "6411", "cr"), self.register(names, "withheld", pit))
        self.assertEqual(self.turnover(names, "642", "cr"), self.register(names, "withheld", levy))
        self.assertEqual(self.turnover(names, "651", "cr"), self.register(names, "employer_contribution"))
        self.assertEqual(self.register(names, "accrued"), Decimal("21000"))


class TestVacationStornoGivesBackTheReserve(PayrollLedgerCase):
    """AC3: the storno of vacation pay covered by 471 reduces the use of 471 (the amounts are over the minimum base of ЄСВ)."""

    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.ledger import make_provision_settings

        make_provision_settings(organization=self.org, vacation_reserve=1, planned_vacation_pay_year=120000,
                                planned_wage_fund_year=1200000, ssc_rate=22, vacation_expense_item=self.item)

    def reserve(self, amount):
        from beeone_app.tests.ledger.t2267_harness import put_entry

        put_entry(self.org, "2026-02-28", dr="92", cr="471", amount=amount, dr_subconto=[("income_expense_item", self.item)])

    def rows(self, doc, rule):
        return sorted((e.account_cr, Decimal(str(e.amount))) for e in self.ledger([doc.name], rule))

    def reconciles(self, names):
        self.assertEqual(self.turnover(names, "661", "cr"), self.register(names, "accrued"))
        self.assertEqual(self.turnover(names, "661", "dr"), self.register(names, "withheld"))
        self.assertEqual(self.turnover(names, "651", "cr"), self.register(names, "employer_contribution"))

    def test_storno_of_the_part_over_the_reserve_keeps_471(self):
        self.reserve(20000)
        first = self.accrual(30000, kind="vacation_pay")
        self.assertEqual(self.rows(first, "РЕЗ-6"), [("661", Decimal("20000"))])
        # 30000 − 10000 = 20000 is still covered by 471: the storno reverses the part over the reserve (ЗП-1) only
        storno = self.accrual(-10000, kind="vacation_pay", posting_date="2026-04-05", free=8000)
        self.assertEqual(self.rows(storno, "РЕЗ-6"), [])
        self.assertIn(("661", Decimal("-10000")), self.rows(storno, "ЗП-1"))
        self.reconciles([first.name, storno.name])

    def test_storno_of_the_covered_part_reduces_the_use_of_471(self):
        self.reserve(25000)
        first = self.accrual(30000, kind="vacation_pay")
        self.assertEqual(self.rows(first, "РЕЗ-6"), [("661", Decimal("25000"))])
        # 30000 − 10000 = 20000 left: 471 gives back 5000, the 5000 over the reserve go by ЗП-1
        storno = self.accrual(-10000, kind="vacation_pay", posting_date="2026-04-05", free=8000)
        self.assertEqual(self.rows(storno, "РЕЗ-6"), [("661", Decimal("-5000"))])
        self.assertIn(("661", Decimal("-5000")), self.rows(storno, "ЗП-1"))
        self.assertEqual(self.turnover([first.name, storno.name], "471", "dr"), Decimal("20000"))
        self.reconciles([first.name, storno.name])

    def test_storno_gives_back_the_ssc_written_off_against_471(self):
        self.reserve(100000)
        first = self.accrual(30000, kind="vacation_pay")
        ssc = sum(Decimal(str(r.amount)) for r in first.contributions)
        self.assertEqual(self.rows(first, "РЕЗ-6"), sorted([("661", Decimal("30000")), ("651", ssc)]))
        storno = self.accrual(-10000, kind="vacation_pay", posting_date="2026-04-05", free=8000)
        ssc_storno = sum(Decimal(str(r.amount)) for r in storno.contributions)
        self.assertLess(ssc_storno, 0)
        # all of the storno was covered: Дт 471 with a minus for the vacation pay and its ЄСВ, no ЗП-1 / ЗП-5 for them
        self.assertEqual(self.rows(storno, "РЕЗ-6"), sorted([("661", Decimal("-10000")), ("651", ssc_storno)]))
        self.assertNotIn("ЗП-5", [e.rule_code for e in self.ledger([storno.name])])
        names = [first.name, storno.name]
        self.assertEqual(self.turnover(names, "471", "dr"), Decimal("20000") + ssc + ssc_storno)
        self.reconciles(names)

    def test_full_storno_gives_back_all_the_use(self):
        self.reserve(20000)
        first = self.accrual(30000, kind="vacation_pay")
        storno = self.accrual(-30000, kind="vacation_pay", posting_date="2026-04-05", free=24000)
        names = [first.name, storno.name]
        self.assertEqual(self.turnover(names, "471", "dr"), Decimal(0))
        self.reconciles(names)
