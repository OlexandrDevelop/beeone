# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ПЗ-1…2, ОЗ-1, СЗ-1…3, ВР-1…4, РЗ-1 — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («склад», «виробництво»).
"""

import frappe

from beeone_app.ledger.postings import common as c
from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestStockTransferPostings(PostingCase):
    def _doc(self, kind, **values):
        data = {"operation_kind": kind, "warehouse": self.warehouse, "currency": self.currency, "department": self.department}
        data.update(values)
        return make_doc("Stock Transfer", self.payer, **data)

    def _stock(self, amount=-250):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -5, "amount": amount}]}

    def test_pz_1_between_warehouses(self):
        from beeone_app.tests.factories.company import make_business_unit

        receiver = make_business_unit(unit_type="warehouse").name
        result = by_code(entries(self._doc("between_warehouses", warehouse_to=receiver), self._stock()))
        self.assertEqual(list(result), ["ПЗ-1"])
        self.assertEntry(result["ПЗ-1"], "281", "281", 250, dr__warehouse=receiver, cr__warehouse=self.warehouse, dr__item=self.item, cr__item=self.item)
        self.assertEqual((result["ПЗ-1"]["qty_dr"], result["ПЗ-1"]["qty_cr"]), (5, 5))

    def test_pz_2_to_department_expense_item(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        expense = make_income_expense_item().name
        result = by_code(entries(self._doc("to_department", expense_item=expense), self._stock()))
        self.assertEqual(list(result), ["ПЗ-2"])
        entry = result["ПЗ-2"]
        self.assertEqual((entry["account_cr"], entry["amount"]), ("281", 250))
        self.assertEqual(entry["subconto_dr"].get("income_expense_item"), expense)
        self.assertEqual(entry["subconto_dr"].get("department"), self.department)

    def test_pz_2_without_expense_item_goes_to_production_23(self):
        entry = by_code(entries(self._doc("to_department"), self._stock()))["ПЗ-2"]
        self.assertEqual((entry["account_dr"], entry["account_cr"]), ("23", "281"))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("between_warehouses"), self._stock())
        self.assertSilent(self._doc("to_department"), self._stock())


class TestStockSurplusPostings(PostingCase):
    def _doc(self, **values):
        data = {
            "warehouse": self.warehouse,
            "currency": self.currency,
            "inventory": [{"item": self.item, "qty": 3, "conversion_factor": 1, "amount": 150}],
        }
        data.update(values)
        return make_doc("Stock Surplus", self.payer, **data)

    def test_oz_1_surplus_income(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        income = make_income_expense_item().name
        entry = by_code(entries(self._doc(income_item=income)))["ОЗ-1"]
        self.assertEntry(entry, "281", "719", 150, dr__item=self.item, dr__warehouse=self.warehouse, cr__income_expense_item=income)
        self.assertEqual(entry["qty_dr"], 3)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestStockWriteOffPostings(PostingCase):
    def _doc(self, kind, **values):
        data = {"operation_kind": kind, "warehouse": self.warehouse, "currency": self.currency, "department": self.department}
        data.update(values)
        return make_doc("Stock Write-off", self.payer, **data)

    def _stock(self):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -2, "amount": -80}]}

    def test_sz_1_shortage(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        expense = make_income_expense_item().name
        entry = by_code(entries(self._doc("shortage", expense_item=expense), self._stock()))["СЗ-1"]
        self.assertEntry(entry, "947", "281", 80, cr__item=self.item, cr__warehouse=self.warehouse, dr__income_expense_item=expense)
        self.assertEqual(entry["qty_cr"], 2)

    def test_sz_2_spoilage_and_to_expenses(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        expense = make_income_expense_item().name
        for kind in ("spoilage", "to_expenses"):
            result = by_code(entries(self._doc(kind, expense_item=expense), self._stock()))
            self.assertEqual(list(result), ["СЗ-2"], kind)
            self.assertEqual((result["СЗ-2"]["account_cr"], result["СЗ-2"]["amount"]), ("281", 80), kind)
            self.assertEqual(result["СЗ-2"]["subconto_dr"].get("income_expense_item"), expense)
            self.assertEqual(result["СЗ-2"]["subconto_dr"].get("department"), self.department)
        # T-2720: «Рахунок витрат» документа (1С «Счет Дт» списання) — замість рахунку статті
        result = by_code(entries(self._doc("to_expenses", expense_item=expense, expense_account="903"), self._stock()))
        self.assertEqual((result["СЗ-2"]["account_dr"], result["СЗ-2"]["account_cr"]), ("903", "281"))

    def test_sz_3_compensation_of_the_culprit(self):
        from beeone_app.tests.factories.payroll import make_individual

        individual = make_individual()
        frappe.db.set_value("Individual", individual.name, "counterparty", self.customer)
        counterparty = frappe.db.get_value("Individual", individual.name, "counterparty")
        self.assertTrue(counterparty)
        doc = self._doc("shortage", culprit=individual.name, compensation_amount=30)
        entry = by_code(entries(doc, self._stock()))["СЗ-3"]
        self.assertEntry(entry, "375", "716", 30, dr__counterparty=counterparty, cr__counterparty=counterparty)
        self.assertNotIn("СЗ-3", by_code(entries(self._doc("shortage", culprit=individual.name), self._stock())))
        self.assertNotIn("СЗ-3", by_code(entries(self._doc("spoilage", culprit=individual.name, compensation_amount=30), self._stock())))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("shortage", compensation_amount=1), self._stock())


class TestProductionPostings(PostingCase):
    def _doc(self, kind, **values):
        data = {"operation_kind": kind, "warehouse": self.warehouse, "currency": self.currency, "department": self.department}
        data.update(values)
        return make_doc("Production", self.payer, **data)

    def _movements(self, *rows):
        return {"Stock": [{"warehouse": self.warehouse, **row} for row in rows]}

    def test_vr_1_vr_2_assembly(self):
        materials = c.predefined_item("materials")
        stock = self._movements(
            {"item": self.item, "qty": -3, "amount": -90},
            {"item": self.product, "qty": 1, "amount": 90},
        )
        result = by_code(entries(self._doc("assembly", products=[{"item": self.product}]), stock))
        self.assertEntry(result["ВР-1"], "23", "281", 90, cr__item=self.item, dr__income_expense_item=materials, dr__department=self.department)
        self.assertEqual(result["ВР-1"]["qty_cr"], 3)
        self.assertEntry(result["ВР-2"], "281", "23", 90, dr__item=self.product, cr__income_expense_item=materials, cr__department=self.department)
        self.assertEqual(result["ВР-2"]["qty_dr"], 1)
        self.assertEqual(sorted(result), ["ВР-1", "ВР-2"])

    def test_vr_3_vr_4_disassembly(self):
        materials = c.predefined_item("materials")
        stock = self._movements(
            {"item": self.product, "qty": -1, "amount": -100},
            {"item": self.item, "qty": 2, "amount": 100},
        )
        result = by_code(entries(self._doc("disassembly", products=[{"item": self.item}]), stock))
        self.assertEntry(result["ВР-3"], "23", "281", 100, cr__item=self.product, dr__income_expense_item=materials)
        self.assertEntry(result["ВР-4"], "281", "23", 100, dr__item=self.item, cr__department=self.department)
        self.assertEqual(sorted(result), ["ВР-3", "ВР-4"])

    def test_reflect_off_no_entries(self):
        stock = self._movements({"item": self.item, "qty": -3, "amount": -90})
        self.assertSilent(self._doc("assembly"), stock)
        self.assertSilent(self._doc("disassembly"), stock)

    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.products import make_item

        self.product = make_item(vat_rate=self.vat20).name


class TestMaterialAllocationPostings(PostingCase):
    def _doc(self):
        return make_doc(
            "Material Allocation",
            self.payer,
            currency=self.currency,
            department=self.department,
            costs=[{"amount": 600}, {"amount": 400}],
            products=[{"item": self.item, "share_percent": 25}, {"item": self.item, "share_percent": 75}],
        )

    def test_rz_1_shares_of_the_costs(self):
        materials = c.predefined_item("materials")
        result = entries(self._doc())
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in result], [("23", "23", 250), ("23", "23", 750)])
        self.assertEqual({e["rule_code"] for e in result}, {"РЗ-1"})
        self.assertEqual(result[0]["subconto_dr"].get("income_expense_item"), materials)
        self.assertEqual(result[0]["subconto_cr"].get("department"), self.department)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())
