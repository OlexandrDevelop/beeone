# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: РЕЗ-1…5 (нарахування резервів), РЕЗ-6 (відпускні за рахунок резерву), РЕЗ-7…8 (інвентаризація резерву
відпусток) — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («бухоблік», «зарплата»), docs/бухоблік/нарахування-резервів.md,
docs/зарплата/нарахування-зарплати.md, docs/зарплата/інвентаризація-резерву-відпусток.md.
The balances the rules read (38, 471, 473 before the document) are written as Ledger Entry rows of other registrars.
"""

import unittest

import frappe

from hivefirm.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class, put_entry

PostingCase = posting_case_class()


class ProvisionCase(PostingCase):
    def settings(self, **values):
        from hivefirm.tests.factories.ledger import make_provision_settings

        self.provision_settings = make_provision_settings(organization=self.payer, **values)
        return self.provision_settings


class TestDoubtfulDebtsPostings(ProvisionCase):
    def setUp(self):
        super().setUp()
        from hivefirm.tests.factories.counterparties import make_counterparty

        self.settings()
        self.release_item = self.provision_settings.reserve_release_item
        self.debtor = make_counterparty(is_customer=1).name

    def _doc(self, amount):
        return make_doc("Provision Accrual", self.payer, operation_kind="doubtful_debts", rows=[{"counterparty": self.debtor, "amount": amount}])

    def test_rez_1_new_reserve_to_944(self):
        result = entries(self._doc(500))
        self.assertEqual(codes(result), ["РЕЗ-1"])
        self.assertEntry(result[0], "944", "38", 500, dr__counterparty=self.debtor, cr__counterparty=self.debtor)

    def test_rez_1_only_the_increase_over_the_balance_of_38(self):
        put_entry(self.payer, "2026-10-31", dr="944", cr="38", amount=200, dr_subconto=[("counterparty", self.debtor)], cr_subconto=[("counterparty", self.debtor)])
        self.assertEntry(by_code(entries(self._doc(500)))["РЕЗ-1"], "944", "38", 300, cr__counterparty=self.debtor)

    def test_rez_2_decrease_of_the_reserve_to_719(self):
        put_entry(self.payer, "2026-10-31", dr="944", cr="38", amount=800, dr_subconto=[("counterparty", self.debtor)], cr_subconto=[("counterparty", self.debtor)])
        result = entries(self._doc(300))
        self.assertEqual(codes(result), ["РЕЗ-2"])
        self.assertEntry(result[0], "38", "719", 500, dr__counterparty=self.debtor, cr__income_expense_item=self.release_item)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(500))


class TestVacationProvisionPostings(ProvisionCase):
    def _doc(self):
        from hivefirm.tests.factories.finance import make_income_expense_item

        self.expense_item = make_income_expense_item().name
        row = {"expense_account": "92", "income_expense_item": self.expense_item, "department": self.department, "amount": 700}
        return make_doc("Provision Accrual", self.payer, operation_kind="vacation", rows=[row])

    def test_rez_3_row_to_its_expense_account_against_471(self):
        result = entries(self._doc())
        self.assertEqual(codes(result), ["РЕЗ-3"])
        self.assertEntry(result[0], "92", "471", 700, dr__income_expense_item=self.expense_item, dr__department=self.department)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestWarrantyProvisionPostings(ProvisionCase):
    def setUp(self):
        super().setUp()
        from hivefirm.tests.factories.finance import make_income_expense_item
        from hivefirm.tests.factories.ledger import make_ledger_account_mapping
        from hivefirm.tests.factories.products import make_item_category

        self.category = make_item_category().name
        self.warranty_item = make_income_expense_item().name
        make_ledger_account_mapping(
            account_purpose="income_expense", organization=self.payer, object_type="Income Expense Item", object=self.warranty_item, account="93",
            expense_element="other",
        )
        self.settings(
            warranty_provision=1,
            warranty_expense_item=self.warranty_item,
            warranty_norms=[{"item_category": self.category, "percent": 2, "warranty_months": 12}],
        )
        self.release_item = self.provision_settings.reserve_release_item

    def _doc(self, amount=240):
        return make_doc("Provision Accrual", self.payer, operation_kind="warranty", rows=[{"item_category": self.category, "amount": amount}])

    def test_rez_4_warranty_provision_93_to_473(self):
        result = entries(self._doc())
        self.assertEqual(codes(result), ["РЕЗ-4"])
        self.assertEntry(result[0], "93", "473", 240, dr__income_expense_item=self.warranty_item, cr__item_category=self.category)

    def test_rez_5_storno_of_the_provision_with_an_expired_warranty(self):
        # accrued by a Provision Accrual for the sales of 2025-11 (the month «document date − 12 months»)
        put_entry(self.payer, "2025-11-30", "Provision Accrual", dr="93", cr="473", amount=100, cr_subconto=[("item_category", self.category)])
        result = by_code(entries(self._doc()))
        self.assertEntry(result["РЕЗ-5"], "473", "719", 100, dr__item_category=self.category, cr__income_expense_item=self.release_item)
        self.assertEntry(result["РЕЗ-4"], "93", "473", 240)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class VacationReserveCase(ProvisionCase):
    def setUp(self):
        super().setUp()
        from hivefirm.tests.factories.finance import make_income_expense_item

        self.vacation_item = make_income_expense_item().name
        self.settings(
            vacation_reserve=1, planned_vacation_pay_year=120000, planned_wage_fund_year=1200000, ssc_rate=22,
            vacation_expense_item=self.vacation_item,
        )
        self.release_item = self.provision_settings.reserve_release_item

    def reserve(self, amount):
        put_entry(self.payer, "2026-10-31", dr="92", cr="471", amount=amount, dr_subconto=[("income_expense_item", self.vacation_item)])


class TestVacationPayFromTheReservePostings(VacationReserveCase):
    def _doc(self, ssc=0):
        accruals = [{"idx": 1, "employee": "Пр-5", "earning_kind": "vacation_pay", "income_expense_item": self.vacation_item, "department": self.department, "amount": 3000}]
        contributions = [{"idx": 1, "employee": "Пр-5", "earning_kind": "ssc", "income_expense_item": self.vacation_item, "department": self.department, "amount": ssc}] if ssc else []
        return make_doc("Payroll Accrual", self.payer, currency=self.currency, department=self.department, accruals=accruals, contributions=contributions)

    def test_rez_6_vacation_pay_within_the_balance_of_471(self):
        self.reserve(2000)
        result = by_code(entries(self._doc()))
        self.assertEntry(result["РЕЗ-6"], "471", "661", 2000, cr__employee="Пр-5")
        # «понад залишок — за ЗП-1»
        self.assertEqual((result["ЗП-1"]["account_cr"], result["ЗП-1"]["amount"]), ("661", 1000), "ЗП-1 over the balance")

    def test_rez_6_not_without_a_balance_of_471(self):
        self.assertNotIn("РЕЗ-6", codes(entries(self._doc())))

    # docs/бухоблік/проводки-документів.md, РЕЗ-6: «вид «Відпустка» (і ЄСВ з нього) … 471 | 661 (Пр); для ЄСВ — 651 (ПЗ = `ssc`)»;
    # docs/зарплата/нарахування-зарплати.md: «Відпускні … і ЄСВ з них … Дт 471 Кт 661 / Кт 651 (РЕЗ-6)».
    # Actual: the ЄСВ row of the document has the kind «ssc» (the contribution of the employer), and the rule takes only the
    # rows of the kind «vacation_pay» in «Внески» too, so the ЄСВ of the vacation pay is never covered by 471 (ЗП-5 posts it).
    @unittest.expectedFailure
    def test_rez_6_ssc_of_the_vacation_pay_within_the_balance_of_471(self):
        self.reserve(10000)
        result = [e for e in entries(self._doc(ssc=660)) if e["rule_code"] == "РЕЗ-6"]
        self.assertEqual(len(result), 2, "РЕЗ-6: the vacation pay and its ЄСВ")
        self.assertEntry(result[0], "471", "661", 3000, cr__employee="Пр-5")
        self.assertEntry(result[1], "471", "651", 660, cr__tax_kind=frappe.db.get_value("Tax Kind", {"code": "ssc"}))

    def test_reflect_off_no_entries(self):
        self.reserve(2000)
        self.assertSilent(self._doc())


class TestVacationReserveInventoryPostings(VacationReserveCase):
    def _doc(self, delta):
        return make_doc("Vacation Reserve Inventory", self.payer, required_amount=1000, current_balance=1000 - delta, delta=delta)

    def test_rez_7_additional_reserve(self):
        result = entries(self._doc(400))
        self.assertEqual(codes(result), ["РЕЗ-7"])
        self.assertEntry(result[0], "92", "471", 400, dr__income_expense_item=self.vacation_item)

    def test_rez_8_storno_of_the_surplus(self):
        result = entries(self._doc(-150))
        self.assertEqual(codes(result), ["РЕЗ-8"])
        self.assertEntry(result[0], "471", "719", 150, cr__income_expense_item=self.release_item)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(400))
