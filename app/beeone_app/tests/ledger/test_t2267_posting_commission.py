# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ЗКН-1…6 (звіт комісіонера), ВЗ-1…13 (початкові залишки) —
posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («продажі › ЗКН», «бухоблік › ВЗ»).
"""

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestCommissionAgentReportPostings(PostingCase):
    def setUp(self):
        super().setUp()
        import frappe

        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_commission_out", 1)
        clear_settings_cache()
        self.agent = self.supplier
        frappe.db.set_value("Counterparty", self.agent, "itn", "123456789012")  # T-2826: an agent with an ITN is a VAT payer
        self.agent_contract = self.contract(self.payer, self.agent, "with_commission_agent")

    def _doc(self, **values):
        data = {
            "counterparty": self.agent,
            "contract": self.agent_contract,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "department": self.department,
            "commission_amount": 120,
            "inventory": [{"item": self.item, "qty": 4, "amount": 2000, "vat_amount": 400, "total": 2400}],
        }
        data.update(values)
        return make_doc("Commission Agent Report", self.payer, **data)

    def _consigned(self):
        return {"Consignment Stock": [{"item": self.item, "counterparty": self.agent, "direction": "expense", "qty": -4, "amount": -800}]}

    def test_zkn_1_revenue_and_zkn_2_vat(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ЗКН-1"], "361", "702", 2400, dr__counterparty=self.agent, dr__contract=self.agent_contract)
        self.assertEqual(result["ЗКН-1"]["subconto_dr"]["settlement_document"], ("Commission Agent Report", "COM-T2267-1"))
        # T-2826: як ВН-3 — ПДВ першої події на 6432 (оплат комітента немає)
        self.assertEntry(result["ЗКН-2"], "702", "6432", 400, cr__counterparty=self.agent)

    def test_zkn_3_cost_of_the_goods_sold_by_the_agent(self):
        entry = by_code(entries(self._doc(), self._consigned()))["ЗКН-3"]
        self.assertEntry(entry, "902", "283", 800, cr__item=self.item, cr__counterparty=self.agent)
        self.assertEqual(entry["qty_cr"], 4)

    def test_zkn_4_commission_expense_and_zkn_5_vat_of_the_commission(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ЗКН-4"], "93", "361", 100, dr__department=self.department, cr__counterparty=self.agent)
        self.assertEntry(result["ЗКН-5"], "644", "361", 20, dr__counterparty=self.agent)
        self.assertEqual(result["ЗКН-5"]["subconto_dr"]["settlement_document"], ("Commission Agent Report", "COM-T2267-1"))

    def test_zkn_4_5_none_without_commission(self):
        self.assertTrue({"ЗКН-4", "ЗКН-5"}.isdisjoint(codes(entries(self._doc(commission_amount=0)))))

    def test_zkn_6_advance_offset(self):
        movement = {
            "settlement_type": "advance",
            "amount": -300,
            "amount_currency": -300,
            "contract": self.agent_contract,
            "counterparty": self.agent,
            "settlement_document_type": "Bank Receipt",
            "settlement_document": "НР-T2267-1",
        }
        # T-2717: аванс комісіонера — на 361, як і борг: залік авансу проводки не дає
        self.assertNotIn("ЗКН-6", by_code(entries(self._doc(inventory=[], commission_amount=0), {"Customer Settlements": [movement]})))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(), self._consigned())


class TestOpeningBalancePostings(PostingCase):
    def _doc(self, kind, **values):
        return make_doc("Opening Balance Entry", self.payer, operation_kind=kind, currency=self.currency, business_unit=self.warehouse, **values)

    def _one(self, kind, code, **table):
        result = entries(self._doc(kind, **table))
        self.assertEqual(codes(result), [code])
        return result[0]

    def test_vz_1_inventory(self):
        entry = self._one("inventory", "ВЗ-1", inventory=[{"item": self.item, "qty": 3, "conversion_factor": 1, "amount": 450}])
        self.assertEntry(entry, "281", "000", 450, dr__item=self.item, dr__warehouse=self.warehouse)
        self.assertEqual(entry["qty_dr"], 3)

    def test_vz_2_cash_and_vz_3_bank(self):
        from beeone_app.tests.factories.company import make_bank_account, make_cash_box

        box, bank = make_cash_box(organization=self.payer).name, make_bank_account(owner=self.payer).name
        cash = self._one("cash", "ВЗ-2", cash=[{"cash_type": "cash", "cash_box": box, "currency": self.currency, "amount": 100, "amount_accounting": 100}])
        self.assertEntry(cash, "301", "000", 100, dr__cash_box=("Cash Box", box))
        account = self._one("cash", "ВЗ-3", cash=[{"cash_type": "bank", "bank_account": bank, "currency": self.currency, "amount": 250, "amount_accounting": 250}])
        self.assertEntry(account, "311", "000", 250, dr__bank_account=bank)

    def test_vz_4_vz_5_customer_settlements(self):
        row = {"counterparty": self.customer, "contract": self.customer_contract, "currency": self.currency}
        debt = self._one("customer_settlements", "ВЗ-4", customer_settlements=[{**row, "settlement_type": "debt", "amount": 700}])
        self.assertEntry(debt, "361", "000", 700, dr__counterparty=self.customer, dr__contract=self.customer_contract)
        advance = self._one("customer_settlements", "ВЗ-5", customer_settlements=[{**row, "settlement_type": "advance", "amount": 90}])
        self.assertEntry(advance, "000", "361", 90,  # T-2717: аванс на 361, як у 1С
            cr__counterparty=self.customer)

    def test_vz_6_vz_7_supplier_settlements(self):
        row = {"counterparty": self.supplier, "contract": self.supplier_contract, "currency": self.currency}
        debt = self._one("supplier_settlements", "ВЗ-6", supplier_settlements=[{**row, "settlement_type": "debt", "amount": 500}])
        self.assertEntry(debt, "000", "631", 500, cr__counterparty=self.supplier, cr__contract=self.supplier_contract)
        advance = self._one("supplier_settlements", "ВЗ-7", supplier_settlements=[{**row, "settlement_type": "advance", "amount": 60}])
        self.assertEntry(advance, "631", "000", 60,  # T-2717
            dr__counterparty=self.supplier)

    def test_vz_8_advance_holders_and_vz_9_payroll(self):
        holder = self._one("advance_holders", "ВЗ-8", advance_holders=[{"employee": "Пр-1", "currency": self.currency, "amount": 75}])
        self.assertEntry(holder, "372", "000", 75, dr__employee="Пр-1")
        payroll = self._one("payroll_settlements", "ВЗ-9", payroll_settlements=[{"employee": "Пр-2", "amount": 320}])
        self.assertEntry(payroll, "000", "661", 320, cr__employee="Пр-2")

    def test_vz_10_vz_11_fixed_assets(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(asset_group="machinery").name
        result = entries(self._doc("fixed_assets", fixed_assets=[{"asset": asset, "initial_cost": 5000, "accumulated_depreciation": 1200}]))
        self.assertEqual(codes(result), ["ВЗ-10", "ВЗ-11"])
        self.assertEntry(result[0], "104", "000", 5000, dr__fixed_asset=asset)
        self.assertEntry(result[1], "000", "131", 1200, cr__fixed_asset=asset)

    def test_vz_12_vz_13_commission_stock(self):
        row = {"item": self.item, "counterparty": self.supplier, "qty": 2, "conversion_factor": 1, "amount": 80}
        out = self._one("commission_out", "ВЗ-12", commission_stock=[row])
        self.assertEntry(out, "283", "000", 80, dr__item=self.item, dr__counterparty=self.supplier)
        self.assertEqual(out["qty_dr"], 2)
        incoming = self._one("commission_in", "ВЗ-13", commission_stock=[row])
        self.assertEntry(incoming, "024", None, 80, dr__item=self.item, dr__counterparty=self.supplier)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("inventory", inventory=[{"item": self.item, "qty": 3, "conversion_factor": 1, "amount": 450}]))
        self.assertSilent(self._doc("payroll_settlements", payroll_settlements=[{"employee": "Пр-2", "amount": 320}]))
