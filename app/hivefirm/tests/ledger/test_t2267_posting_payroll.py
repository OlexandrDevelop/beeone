# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ЗП-1…5 — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («зарплата»).
"""

import frappe

from hivefirm.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestPayrollAccrualPostings(PostingCase):
    def setUp(self):
        super().setUp()
        from hivefirm.tests.factories.payroll import make_earning_deduction_kind

        tax = lambda code: frappe.db.get_value("Tax Kind", {"code": code})
        self.pit, self.levy, self.ssc = tax("pit"), tax("military_levy"), tax("ssc")
        self.salary = make_earning_deduction_kind()
        self.pit_kind = make_earning_deduction_kind(earning_class="deduction", is_taxable=0, in_ssc_base=0, calc_method="pit", tax=self.pit, rates=[{"valid_from": "2026-01-01", "rate_percent": 18}])
        self.levy_kind = make_earning_deduction_kind(earning_class="deduction", is_taxable=0, in_ssc_base=0, calc_method="military_levy", tax=self.levy, rates=[{"valid_from": "2026-01-01", "rate_percent": 1.5}])
        self.alimony = make_earning_deduction_kind(earning_class="deduction", is_taxable=0, in_ssc_base=0, payee=self.supplier)
        self.ssc_kind = make_earning_deduction_kind(earning_class="employer_contribution", is_taxable=0, in_ssc_base=0, calc_method="ssc", tax=self.ssc, rates=[{"valid_from": "2026-01-01", "rate_percent": 22}])

    def _doc(self):
        employee = "Пр-5"
        return make_doc(
            "Payroll Accrual",
            self.payer,
            currency=self.currency,
            department=self.department,
            accruals=[{"employee": employee, "earning_kind": self.salary.name, "income_expense_item": self.salary.income_expense_item, "amount": 10000}],
            deductions=[
                {"employee": employee, "earning_kind": self.pit_kind.name, "amount": 1800},
                {"employee": employee, "earning_kind": self.levy_kind.name, "amount": 150},
                {"employee": employee, "earning_kind": self.alimony.name, "amount": 500},
            ],
            contributions=[{"employee": employee, "earning_kind": self.ssc_kind.name, "amount": 2200}],
        )

    def test_zp_1_accrual_to_the_expense_of_labour(self):
        entry = by_code(entries(self._doc()))["ЗП-1"]
        self.assertEqual((entry["account_cr"], entry["amount"]), ("661", 10000))
        self.assertEqual(entry["subconto_cr"]["employee"], "Пр-5")
        self.assertEqual(entry["subconto_dr"].get("income_expense_item"), self.salary.income_expense_item)
        self.assertEqual(entry["subconto_dr"].get("department"), self.department)

    def test_zp_2_pit_and_zp_3_military_levy(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ЗП-2"], "661", "6411", 1800, dr__employee="Пр-5", cr__tax_kind=self.pit)
        self.assertEntry(result["ЗП-3"], "661", "642", 150, dr__employee="Пр-5", cr__tax_kind=self.levy)

    def test_zp_4_other_withholdings_to_the_payee(self):
        self.assertEntry(by_code(entries(self._doc()))["ЗП-4"], "661", "685", 500, dr__employee="Пр-5", cr__counterparty=self.supplier)

    def test_zp_5_employer_contribution(self):
        entry = by_code(entries(self._doc()))["ЗП-5"]
        self.assertEqual((entry["account_cr"], entry["amount"]), ("651", 2200))
        self.assertEqual(entry["subconto_cr"]["tax_kind"], self.ssc)

    def test_one_entry_per_row(self):
        self.assertEqual(codes(entries(self._doc())), ["ЗП-1", "ЗП-2", "ЗП-3", "ЗП-4", "ЗП-5"])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())
