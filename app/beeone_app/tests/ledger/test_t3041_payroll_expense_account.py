# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3041 AC1: the pay of a native Payroll Accrual goes to 23 / 91 / 92 / 93 by the unit (Інструкція № 291).

Source of truth: docs/зарплата/нарахування-зарплати.md («Рахунок витрат за підрозділом»), docs/бухоблік/проводки-документів.md.
"""

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestPayrollExpenseByUnit(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        self.salary = make_earning_deduction_kind()
        self.ssc = make_earning_deduction_kind(earning_class="employer_contribution", is_taxable=0, in_ssc_base=0, calc_method="ssc",
                                               tax=frappe.db.get_value("Tax Kind", {"code": "ssc"}),
                                               rates=[{"valid_from": "2026-01-01", "rate_percent": 22}])
        self.make_unit = make_business_unit

    def _doc(self, department, **row):
        return make_doc(
            "Payroll Accrual", self.payer, currency=self.currency, department=department,
            accruals=[{"employee": "Пр-9", "earning_kind": self.salary.name, "income_expense_item": self.salary.income_expense_item,
                       "department": department, "amount": 10000, **row}],
            contributions=[{"employee": "Пр-9", "earning_kind": self.ssc.name, "department": department, "amount": 2200}],
        )

    def _unit(self, account, **values):
        unit = self.make_unit(unit_type="department", **values)
        unit.payroll_expense_account = account
        unit.save(ignore_permissions=True)
        return unit.name

    def test_each_account_of_the_unit(self):
        for account in ("23", "91", "92", "93"):
            with self.subTest(account=account):
                unit = self._unit(account)
                result = by_code(entries(self._doc(unit)))
                self.assertEntry(result["ЗП-1"], account, "661", 10000, dr__department=unit, cr__employee="Пр-9")
                # the ЄСВ follows the pay (Дт того ж рахунку витрат, Кт 651)
                self.assertEntry(result["ЗП-5"], account, "651", 2200)

    def test_unit_without_account_takes_the_group_then_the_item(self):
        group = self.make_unit(is_group=1)
        group.payroll_expense_account = "93"
        group.save(ignore_permissions=True)
        child = self.make_unit(unit_type="department", parent_business_unit=group.name)
        self.assertEntry(by_code(entries(self._doc(child.name)))["ЗП-1"], "93", "661", 10000)
        self.assertEntry(by_code(entries(self._doc(self.department)))["ЗП-1"], "92", "661", 10000)  # default of «Оплата праці»

    def test_account_of_the_row_wins(self):
        unit = self._unit("93")
        self.assertEntry(by_code(entries(self._doc(unit, expense_account="23")))["ЗП-1"], "23", "661", 10000)

    def test_only_23_91_92_93_are_allowed(self):
        unit = self.make_unit(unit_type="department")
        unit.payroll_expense_account = "661"
        with self.assertRaises(frappe.ValidationError):
            unit.save(ignore_permissions=True)
