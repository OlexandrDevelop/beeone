# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ЗП-1…5, ДЕП-1…3 — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («зарплата»).
"""

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestPayrollAccrualPostings(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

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

    def test_zp_6_ledger_only_accrual(self):
        """T-2721: рядок «Нарахування лише в бухобліку» (компенсація відпустки 1С) — лише проводка Дт витрат Кт 661."""
        doc = self._doc()
        doc["ledger_accruals"] = [frappe._dict(employee="Пр-5", earning_kind=self.salary.name, amount=4521.55, expense_account="93",
            income_expense_item=self.salary.income_expense_item)]
        entry = by_code(entries(doc))["ЗП-6"]
        self.assertEntry(entry, "93", "661", 4521.55, cr__employee="Пр-5")

    def test_one_entry_per_row(self):
        self.assertEqual(codes(entries(self._doc())), ["ЗП-1", "ЗП-2", "ЗП-3", "ЗП-4", "ЗП-5"])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestPayrollDepositPostings(PostingCase):
    """ДЕП-1…3 (T-2588, docs/зарплата/платіжна-відомість.md «Депонування»): the deposit Дт 661 Кт 662 by the employee; the payout
    of a statement of the kind «Депонована зарплата» Дт 662 Кт 301 / 311 instead of ВКО-5 / СР-4.

    The statement the payout reads is given by the test (as the movements of the registers): `is_deposit_payment` and the
    spread of the payment over the rows of the statement; the real posting of the chain is covered by test_t2588_deposits.py.
    """

    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_bank_account, make_cash_box
        from beeone_app.tests.factories.money import make_cash_flow_item

        self.box = make_cash_box(organization=self.payer).name
        self.bank = make_bank_account(owner=self.payer).name
        self.flow = make_cash_flow_item(direction="payment").name

    def _payout(self, doctype, amount, **values):
        from unittest import mock

        from beeone_app.tests.ledger.t2267_harness import make_real

        data = dict(operation_kind="payroll", payroll_sheet="ВІД-T2267-1", currency=self.currency, cash_flow_item=self.flow,
                    document_amount=amount, **values)
        doc = make_real(doctype, self.payer, **data) if doctype == "Bank Payment" else make_doc(doctype, self.payer, **data)
        rows = [{"employee": "Пр-6", "amount": amount}]
        with mock.patch("beeone_app.payroll.deposits.is_deposit_payment", return_value=True), \
                mock.patch("beeone_app.payroll.statement_payments.distribute", return_value=rows):
            return entries(doc)

    def test_dep_1_deposit_of_the_unpaid_wages(self):
        doc = make_doc("Payroll Deposit", self.payer, payroll_statement="ВІД-T2267-1", pay_period="2026-11-01",
                       employees=[{"employee": "Пр-6", "amount": 1000}, {"employee": "Пр-7", "amount": 600}])
        result = entries(doc)
        self.assertEqual(codes(result), ["ДЕП-1", "ДЕП-1"])
        self.assertEntry(result[0], "661", "662", 1000, dr__employee="Пр-6", cr__employee="Пр-6")
        self.assertEntry(result[1], "661", "662", 600, dr__employee="Пр-7", cr__employee="Пр-7")

    def test_dep_2_cash_payout_of_the_deposited_wages(self):
        result = self._payout("Cash Payment", 250, cash_box=self.box)
        self.assertEqual(codes(result), ["ДЕП-2"])
        self.assertEntry(result[0], "662", "301", 250, dr__employee="Пр-6", cr__cash_box=("Cash Box", self.box))

    def test_dep_3_bank_payout_of_the_deposited_wages(self):
        result = self._payout("Bank Payment", 1000, bank_account=self.bank, exchange_rate=1, exchange_multiplicity=1)
        self.assertEqual(codes(result), ["ДЕП-3"])
        self.assertEntry(result[0], "662", "311", 1000, dr__employee="Пр-6")

    def test_reflect_off_no_entries(self):
        self.assertSilent(make_doc("Payroll Deposit", self.payer, payroll_statement="ВІД-T2267-1", pay_period="2026-11-01",
                                   employees=[{"employee": "Пр-6", "amount": 1000}]))
