# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ПЕР-1…4 (звіт переробника), ДЗ-1…3 (звіт давальцю), МДІ-1…2 (митна декларація (імпорт)) — posting → Дт / Кт,
amounts, quantities, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («виробництво», «закупівлі»), docs/виробництво/звіт-переробника.md,
docs/виробництво/звіт-давальцю.md, docs/закупівлі/митна-декларація-імпорт.md.
"""

import unittest

import frappe

from hivefirm.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TollingCase(PostingCase):
    def setUp(self):
        super().setUp()
        from hivefirm.tests.factories.company import make_business_unit
        from hivefirm.tests.factories.products import make_item, make_item_category

        self.category = make_item_category().name
        self.raw = make_item(vat_rate=self.vat20).name
        self.product = make_item(vat_rate=self.vat20, category=self.category).name
        self.processor_warehouse = make_business_unit(unit_type="warehouse").name
        self.toll_item = frappe.db.get_value("Income Expense Item", {"predefined_id": "toll_processing"})


class TestProcessorReportPostings(TollingCase):
    def _doc(self, organization=None, contract=None, fee=400, vat=80):
        return make_doc(
            "Processor Report",
            organization or self.payer,
            counterparty=self.supplier,
            contract=contract or self.supplier_contract,
            processor_warehouse=self.processor_warehouse,
            warehouse=self.warehouse,
            processing_fee=fee,
            vat_amount=vat,
            materials_used=[{"item": self.raw, "quantity": 3, "cost": 600}],
            products=[{"item": self.product, "quantity": 2, "cost": 1080}],
        )

    def assertProduction(self, subconto, code):
        """23 (НГ = категорія першої продукції; СДВ = «Давальницька переробка»; П порожній)."""
        self.assertIsNotNone(self.toll_item, "the item «Давальницька переробка»")
        self.assertEqual(subconto, {"item_category": self.category, "income_expense_item": self.toll_item}, code)

    # the materials and the products are checked on a report without the fee: ПЕР-2 / ПЕР-3 fail on their own (below)
    def test_per_1_raw_material_from_206_to_23(self):
        entry = by_code(entries(self._doc(fee=0, vat=0)))["ПЕР-1"]
        self.assertEntry(entry, "23", "206", 600, cr__item=self.raw, cr__warehouse=self.processor_warehouse)
        self.assertProduction(entry["subconto_dr"], "ПЕР-1")
        self.assertEqual(entry["qty_cr"], 3, "ПЕР-1 quantity")

    # docs/бухоблік/проводки-документів.md, ПЕР-2: «23 (те саме) | РО(розрахунки, Д) (К; Д; ДР = цей документ) | `processing_fee`»;
    # ПЕР-3: «644 (К; ДР = цей документ) | РО(розрахунки, Д) (К; Д; ДР) | `vat_amount`».
    # Actual: ValidationError «Document «Processor Report» cannot be the subconto «Документи розрахунків з контрагентами»» —
    # Processor Report is not in SETTLEMENT_DOCTYPES (hivefirm/ledger/data/subconto_kinds.py), a report with a fee is not posted.
    @unittest.expectedFailure
    def test_per_2_fee_and_per_3_vat_of_a_payer(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ПЕР-2"], "23", "631", 400, cr__counterparty=self.supplier, cr__contract=self.supplier_contract)
        self.assertProduction(result["ПЕР-2"]["subconto_dr"], "ПЕР-2")
        self.assertEqual(result["ПЕР-2"]["subconto_cr"]["settlement_document"], ("Processor Report", "PRO-T2267-1"), "ПЕР-2")
        self.assertEntry(result["ПЕР-3"], "644", "631", 80, dr__counterparty=self.supplier, cr__counterparty=self.supplier)
        self.assertEqual(result["ПЕР-3"]["subconto_dr"]["settlement_document"], ("Processor Report", "PRO-T2267-1"), "ПЕР-3")

    @unittest.expectedFailure
    def test_per_2_with_vat_and_no_per_3_for_a_non_payer(self):
        result = by_code(entries(self._doc(self.non_payer, self.contract(self.non_payer, self.supplier))))
        self.assertEntry(result["ПЕР-2"], "23", "631", 480)
        self.assertNotIn("ПЕР-3", result)

    def test_per_4_products_from_23_to_stock(self):
        entry = by_code(entries(self._doc(fee=0, vat=0)))["ПЕР-4"]
        self.assertEntry(entry, "281", "23", 1080, dr__item=self.product, dr__warehouse=self.warehouse)
        self.assertProduction(entry["subconto_cr"], "ПЕР-4")
        self.assertEqual(entry["qty_dr"], 2, "ПЕР-4 quantity")

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestTollerReportPostings(TollingCase):
    def setUp(self):
        super().setUp()
        from hivefirm.tests.factories.products import make_item, make_item_category

        self.service_category = make_item_category().name
        self.service = make_item(item_type="service", vat_rate=self.vat20, category=self.service_category).name

    def _doc(self, organization=None, contract=None, fee=500, vat=100):
        return make_doc(
            "Toller Report",
            organization or self.payer,
            counterparty=self.customer,
            contract=contract or self.customer_contract,
            warehouse=self.warehouse,
            service_item=self.service,
            processing_fee=fee,
            vat_amount=vat,
            materials_used=[{"item": self.raw, "quantity": 4, "amount": 800}],
            products=[{"item": self.product, "quantity": 2}],
        )

    # the materials are checked on a report without the fee: ДЗ-2 / ДЗ-3 fail on their own (below)
    def test_dz_1_one_sided_credit_of_022(self):
        entry = by_code(entries(self._doc(fee=0, vat=0)))["ДЗ-1"]
        self.assertEntry(entry, None, "022", 800, cr__item=self.raw, cr__counterparty=self.customer)
        self.assertEqual(entry["qty_cr"], 4, "ДЗ-1 quantity")

    # docs/бухоблік/проводки-документів.md, ДЗ-2: «РО(розрахунки, Д) (К; Д; ДР = цей документ) | РО(дохід, `service_item`) (НГ) |
    # `processing_fee + vat_amount`»; ДЗ-3: «РО(дохід, `service_item`) (НГ) | 643 (К; ДР = цей документ) | `vat_amount`».
    # Actual: ValidationError «Document «Toller Report» cannot be the subconto «Документи розрахунків з контрагентами»» —
    # Toller Report is not in SETTLEMENT_DOCTYPES, a report with a fee is not posted.
    @unittest.expectedFailure
    def test_dz_2_revenue_with_vat_and_dz_3_vat_of_a_payer(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(
            result["ДЗ-2"], "361", "703", 600,
            dr__counterparty=self.customer, dr__contract=self.customer_contract, cr__item_category=self.service_category,
        )
        self.assertEqual(result["ДЗ-2"]["subconto_dr"]["settlement_document"], ("Toller Report", "TOL-T2267-1"), "ДЗ-2")
        self.assertEntry(result["ДЗ-3"], "703", "643", 100, dr__item_category=self.service_category, cr__counterparty=self.customer)
        self.assertEqual(result["ДЗ-3"]["subconto_cr"]["settlement_document"], ("Toller Report", "TOL-T2267-1"), "ДЗ-3")

    @unittest.expectedFailure
    def test_no_dz_3_for_a_non_payer(self):
        result = by_code(entries(self._doc(self.non_payer, self.contract(self.non_payer, self.customer, "with_customer"))))
        self.assertEntry(result["ДЗ-2"], "361", "703", 600)
        self.assertNotIn("ДЗ-3", result)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestCustomsImportDeclarationPostings(PostingCase):
    def setUp(self):
        super().setUp()
        from hivefirm.tests.factories.counterparties import make_counterparty

        self.customs = make_counterparty().name
        # docs/закупівлі/митна-декларація-імпорт.md: «договори митниці й організації виду „Інше“»
        self.customs_contract = self.contract(self.payer, self.customs, "other")

    def _doc(self):
        return make_doc(
            "Customs Import Declaration",
            self.payer,
            supplier=self.supplier,
            customs=self.customs,
            customs_contract=self.customs_contract,
            duty_total=50,
            vat_total=210,
            goods=[{"item": self.item, "warehouse": self.warehouse, "quantity": 1, "customs_value": 1000, "duty_rate": 5, "duty_amount": 50, "vat_amount": 210}],
        )

    # docs/бухоблік/проводки-документів.md, МДІ-1: «РО(запаси, Н, С) (Н; С) … | 377 (К = митниця; Д) | `duty_amount` рядка»;
    # docs/закупівлі/митна-декларація-імпорт.md: «розрахунки з митницею ведуться на 377».
    # Actual: ValueError «No default account for settlements, contract kind 'other', sign None» — the rule asks
    # РО(розрахунки) of the contract «Інше» without the sign, so the declaration cannot be posted.
    @unittest.expectedFailure
    def test_mdi_1_duty_to_the_cost_of_the_stock(self):
        entry = by_code(entries(self._doc()))["МДІ-1"]
        self.assertEntry(
            entry, "281", "377", 50,
            dr__item=self.item, dr__warehouse=self.warehouse, cr__counterparty=self.customs, cr__contract=self.customs_contract,
        )

    # docs/бухоблік/проводки-документів.md, МДІ-2: «644 (К = митниця; ДР = цей документ) | 377 (К; Д) | `vat_total`».
    # Actual: the same ValueError as МДІ-1.
    @unittest.expectedFailure
    def test_mdi_2_import_vat_to_644(self):
        entry = by_code(entries(self._doc()))["МДІ-2"]
        self.assertEntry(entry, "644", "377", 210, dr__counterparty=self.customs, cr__counterparty=self.customs, cr__contract=self.customs_contract)
        self.assertEqual(entry["subconto_dr"]["settlement_document"], ("Customs Import Declaration", "CUS-T2267-1"), "МДІ-2")

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())
