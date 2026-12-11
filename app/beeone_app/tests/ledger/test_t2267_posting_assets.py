# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ПОМ-1…3, СМ-1…3, НА-1 — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («майно»).
"""

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class AssetCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.assets import make_fixed_asset

        self.machine = make_fixed_asset(asset_group="machinery").name
        self.licence = make_fixed_asset(asset_group="intangible").name


class TestAssetAcquisitionPostings(AssetCase):
    def _doc(self, kind, **values):
        data = {"operation_kind": kind, "currency": self.currency, "warehouse": self.warehouse}
        data.update(values)
        return make_doc("Asset Acquisition", self.payer, **data)

    def test_pom_1_from_inventory(self):
        stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -900}]}
        doc = self._doc("from_inventory", assets=[{"asset": self.machine, "item": self.item}])
        entry = by_code(entries(doc, stock))["ПОМ-1"]
        self.assertEntry(entry, "104", "281", 900, dr__fixed_asset=self.machine, cr__item=self.item)
        self.assertEqual(entry["qty_cr"], 1)

    def test_pom_2_from_capital_investments(self):
        doc = self._doc("from_investments", assets=[{"asset": self.machine, "cost": 5000}, {"asset": self.licence, "cost": 700}])
        first, second = entries(doc)
        self.assertEntry(first, "104", "152", 5000, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)
        self.assertEntry(second, "127", "154", 700, dr__fixed_asset=self.licence, cr__fixed_asset=self.licence)
        self.assertEqual((first["rule_code"], second["rule_code"]), ("ПОМ-2", "ПОМ-2"))

    def test_pom_3_surplus(self):
        entry = by_code(entries(self._doc("surplus", assets=[{"asset": self.machine, "cost": 1200}])))["ПОМ-3"]
        self.assertEntry(entry, "104", "719", 1200, dr__fixed_asset=self.machine)

    def test_pom_4_once_100_wear_at_commissioning(self):
        """T-2722: «100 % при введенні» — знос документом введення, як 1С: Дт рахунку витрат Кт зносу (132 → 1321)."""
        from beeone_app.tests.factories.assets import make_fixed_asset

        tool = make_fixed_asset(asset_group="low_value", depreciation_method="once_100").name
        doc = self._doc("from_investments", assets=[{"asset": tool, "cost": 3500, "depreciation_method": "once_100", "expense_account": "93"}])
        entry = by_code(entries(doc))["ПОМ-4"]
        self.assertEqual((entry["account_dr"], entry["amount"]), ("93", 3500))
        self.assertTrue(entry["account_cr"].startswith("132"))
        self.assertEqual(entry["subconto_cr"]["fixed_asset"], tool)
        self.assertNotIn("ПОМ-4", by_code(entries(self._doc("from_investments", assets=[{"asset": self.machine, "cost": 5000}]))))

    def test_kinds_do_not_cross(self):
        self.assertEqual(codes(entries(self._doc("surplus", assets=[{"asset": self.machine, "cost": 1}]))), ["ПОМ-3"])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("surplus", assets=[{"asset": self.machine, "cost": 1200}]))
        self.assertSilent(self._doc("from_investments", assets=[{"asset": self.machine, "cost": 1200}]))


class TestAssetDisposalPostings(AssetCase):
    def _doc(self, kind):
        return make_doc(
            "Asset Disposal",
            self.payer,
            operation_kind=kind,
            currency=self.currency,
            assets=[{"asset": self.machine, "cost": 1000, "depreciation_before": 300, "final_depreciation": 100, "residual_value": 600}],
        )

    def test_sm_1_wear_and_sm_2_residual_to_976(self):
        result = by_code(entries(self._doc("write_off")))
        self.assertEntry(result["СМ-1"], "131", "104", 400, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)
        self.assertEntry(result["СМ-2"], "976", "104", 600, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)
        self.assertNotIn("СМ-3", result)

    def test_sm_3_sale_through_286_to_943(self):
        """T-2816 (П(С)БО 27): Дт 286 Кт 104 — залишкова вартість, Дт 943 Кт 286 — собівартість реалізації; не 972."""
        result = [e for e in entries(self._doc("sale")) if e["rule_code"] == "СМ-3"]
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in result], [("286", "104", 600), ("943", "286", 600)])
        self.assertEqual(result[0]["subconto_dr"]["fixed_asset"], self.machine)
        self.assertEqual(result[1]["subconto_cr"]["fixed_asset"], self.machine)
        result = by_code(entries(self._doc("sale")))
        self.assertNotIn("СМ-2", result)
        self.assertEntry(result["СМ-1"], "131", "104", 400)

    def test_sm_2_shortage_to_947(self):
        """T-2816: нестача ОЗ — Дт 947, не 976; без винної особи немає СМ-7."""
        result = by_code(entries(self._doc("shortage")))
        self.assertEntry(result["СМ-2"], "947", "104", 600)
        self.assertNotIn("СМ-7", result)
        self.assertEntry(by_code(entries(self._doc("free_transfer")))["СМ-2"], "976", "104", 600)

    def test_sm_7_shortage_compensated_by_culprit(self):
        """T-2816: відшкодування нестачі ОЗ винною особою — Дт 375 Кт 716 (К = контрагент фізичної особи), як СЗ-3."""
        from beeone_app.tests.factories.payroll import make_individual

        individual = make_individual()
        frappe.db.set_value("Individual", individual.name, "counterparty", self.customer)
        doc = self._doc("shortage")
        doc.update(culprit=individual.name, compensation_amount=750)
        self.assertEntry(by_code(entries(doc))["СМ-7"], "375", "716", 750, dr__counterparty=self.customer, cr__counterparty=self.customer)
        doc.operation_kind = "write_off"
        self.assertNotIn("СМ-7", by_code(entries(doc)))

    def test_sm_6_final_depreciation_to_the_expense_account(self):
        """T-2816: «Дознос при вибутті» — Дт рахунок витрат статті амортизації Кт 131, не 976; СМ-1 списує весь знос."""
        result = by_code(entries(self._doc("write_off")))
        entry = result["СМ-6"]
        self.assertEqual((entry["account_cr"], entry["amount"]), ("131", 100))
        self.assertFalse(entry["account_dr"].startswith("97"), entry["account_dr"])
        self.assertEqual(entry["subconto_cr"]["fixed_asset"], self.machine)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("write_off"))
        self.assertSilent(self._doc("sale"))


class TestDepreciationPostings(AssetCase):
    def _doc(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        self.cost_item = make_income_expense_item().name
        return make_doc(
            "Depreciation",
            self.payer,
            assets=[
                {"asset": self.machine, "income_expense_item": self.cost_item, "department": self.department, "amount": 80},
                {"asset": self.licence, "income_expense_item": self.cost_item, "department": self.department, "amount": 20},
            ],
        )

    def test_na_1_expense_and_accumulated_depreciation(self):
        first, second = entries(self._doc())
        self.assertEqual((first["rule_code"], first["account_cr"], first["amount"]), ("НА-1", "131", 80))
        self.assertEqual((second["account_cr"], second["amount"]), ("133", 20))
        self.assertEqual(first["subconto_cr"]["fixed_asset"], self.machine)
        self.assertEqual(first["subconto_dr"].get("income_expense_item"), self.cost_item)
        self.assertEqual(first["subconto_dr"].get("department"), self.department)

    def test_na_1_skips_once_100(self):
        """T-2722: знос «100 % при введенні» у бухобліку вже записав документ введення (ПОМ-4) — НА-1 його не повторює."""
        from beeone_app.tests.factories.assets import make_fixed_asset

        tool = make_fixed_asset(asset_group="low_value", depreciation_method="once_100").name
        doc = self._doc()
        doc["assets"].append(frappe._dict(asset=tool, income_expense_item=self.cost_item, department=self.department, amount=50))
        self.assertEqual([e["subconto_cr"]["fixed_asset"] for e in entries(doc)], [self.machine, self.licence])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())
