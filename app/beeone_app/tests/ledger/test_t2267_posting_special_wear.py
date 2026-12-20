# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2267 AC3: СО-1…6 (спецодяг) — posting → Дт / Кт, amounts, quantities, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («майно»), docs/майно/передача-спецодягу-в-експлуатацію.md,
docs/майно/списання-вартості-спецодягу.md, docs/майно/повернення-спецодягу.md, docs/майно/списання-спецодягу.md.
The special wear is an item kept on 22 (a row of «Рахунки обліку»); the expense item goes on 92 (the default of an expense).
"""

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class SpecialWearCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.finance import make_income_expense_item
        from beeone_app.tests.factories.ledger import make_ledger_account_mapping

        make_ledger_account_mapping(account_purpose="stock", organization=self.payer, object_type="Item", object=self.item, account="221")  # 22 is a group with 221 as in 1C (T-2557)
        self.expense_item = make_income_expense_item().name

    def allocation(self, cost, unexpensed, **values):
        row = {
            "issue_line": "СПО-1:1",
            "item": self.item,
            "quantity": 2,
            "cost": cost,
            "unexpensed": unexpensed,
            "writeoff_method": "even",
            "income_expense_item": self.expense_item,
            "department": self.department,
        }
        row.update(values)
        return row


class TestSpecialWearIssuePostings(SpecialWearCase):
    def _doc(self, method, expensed):
        return make_doc(
            "Special Wear Issue",
            self.payer,
            warehouse=self.warehouse,
            department=self.department,
            writeoff_method=method,
            income_expense_item=self.expense_item,
            items=[{"item": self.item, "quantity": 2, "cost": 1000, "expensed": expensed}],
        )

    def test_so_1_at_once_whole_cost_to_the_expense(self):
        result = entries(self._doc("at_once", 1000))
        self.assertEqual(codes(result), ["СО-1"])
        self.assertEntry(
            result[0], "92", "221", 1000,
            dr__income_expense_item=self.expense_item, dr__department=self.department, cr__item=self.item, cr__warehouse=self.warehouse,
        )
        self.assertEqual(result[0]["qty_cr"], 2, "СО-1 quantity")

    def test_so_1_and_so_2_half_and_half(self):
        result = by_code(entries(self._doc("half", 500)))
        self.assertEntry(result["СО-1"], "92", "221", 500, cr__item=self.item)
        self.assertEqual(result["СО-1"]["qty_cr"], 2, "СО-1 quantity")
        self.assertEntry(result["СО-2"], "39", "221", 500, dr__income_expense_item=self.expense_item, cr__item=self.item, cr__warehouse=self.warehouse)
        # «так (Кт) — лише для „Рівномірно“»
        self.assertFalse(result["СО-2"].get("qty_cr"), "СО-2: no quantity for «50 % + 50 %»")

    def test_so_2_even_whole_cost_to_39_with_the_quantity(self):
        result = entries(self._doc("even", 0))
        self.assertEqual(codes(result), ["СО-2"])
        self.assertEntry(result[0], "39", "221", 1000, dr__income_expense_item=self.expense_item, cr__item=self.item)
        self.assertEqual(result[0]["qty_cr"], 2, "СО-2 quantity for «Рівномірно»")

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("half", 500))


class TestSpecialWearMonthlyWriteoffPostings(SpecialWearCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.assets import make_special_wear_issue
        from beeone_app.tests.factories.company import make_business_unit

        self.lot_department = make_business_unit(unit_type="department").name
        # a lot of a document of an earlier time: «Рівномірно» is refused for new documents (T-3042), the lot goes through 39
        frappe.flags.in_migration_utp = True
        self.addCleanup(setattr, frappe.flags, "in_migration_utp", False)
        self.issue = make_special_wear_issue(
            organization=self.payer,
            posting_date="2026-09-01",
            warehouse=self.warehouse,
            recipient_type="department",
            department=self.lot_department,
            writeoff_method="even",
            useful_life_months=10,
            income_expense_item=self.expense_item,
            items=[{"item": self.item, "quantity": 2, "cost": 1000, "expensed": 0}],
        )

    def _doc(self):
        line = f"{self.issue.name}:{self.issue.items[0].name}"
        return make_doc("Special Wear Monthly Writeoff", self.payer, lines=[{"issue_line": line, "item": self.item, "quantity": 2, "amount": 100}])

    def test_so_3_month_share_from_39_to_the_expense_of_the_lot(self):
        result = entries(self._doc())
        self.assertEqual(codes(result), ["СО-3"])
        self.assertEntry(
            result[0], "92", "39", 100,
            dr__income_expense_item=self.expense_item, dr__department=self.lot_department, cr__income_expense_item=self.expense_item,
        )

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestSpecialWearReturnPostings(SpecialWearCase):
    def _doc(self, *allocations):
        return make_doc("Special Wear Return", self.payer, warehouse=self.warehouse, department=self.department, allocations=list(allocations))

    def test_so_4_restored_expense_and_so_5_unexpensed_value(self):
        result = by_code(entries(self._doc(self.allocation(1000, 600))))
        self.assertEntry(
            result["СО-4"], "221", "92", 400,
            dr__item=self.item, dr__warehouse=self.warehouse, cr__income_expense_item=self.expense_item, cr__department=self.department,
        )
        self.assertEqual(result["СО-4"]["qty_dr"], 2, "СО-4 quantity")
        self.assertEntry(result["СО-5"], "221", "39", 600, dr__item=self.item, cr__income_expense_item=self.expense_item)
        # «так (Дт), якщо СО-4 рядка = 0»
        self.assertFalse(result["СО-5"].get("qty_dr"), "СО-5: the quantity is in СО-4")

    def test_so_5_alone_carries_the_quantity(self):
        result = entries(self._doc(self.allocation(1000, 1000)))
        self.assertEqual(codes(result), ["СО-5"])
        self.assertEntry(result[0], "221", "39", 1000)
        self.assertEqual(result[0]["qty_dr"], 2, "СО-5 quantity when СО-4 = 0")

    def test_so_4_alone_when_fully_expensed(self):
        self.assertEqual(codes(entries(self._doc(self.allocation(1000, 0, writeoff_method="at_once")))), ["СО-4"])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(self.allocation(1000, 600)))


class TestSpecialWearWriteoffPostings(SpecialWearCase):
    def _doc(self, *allocations):
        return make_doc("Special Wear Writeoff", self.payer, department=self.department, allocations=list(allocations))

    def test_so_6_unexpensed_value_to_the_expense(self):
        result = entries(self._doc(self.allocation(1000, 300)))
        self.assertEqual(codes(result), ["СО-6"])
        self.assertEntry(
            result[0], "92", "39", 300,
            dr__income_expense_item=self.expense_item, dr__department=self.department, cr__income_expense_item=self.expense_item,
        )

    def test_so_6_none_when_fully_expensed(self):
        self.assertEqual(entries(self._doc(self.allocation(1000, 0))), [])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(self.allocation(1000, 300)))
