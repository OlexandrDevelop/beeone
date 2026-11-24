# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ТР-1…4 (зворотна тара) — posting → Дт / Кт, amounts, quantities, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («продажі», «закупівлі», «взаєморозрахунки»),
docs/взаєморозрахунки/повернення-тари.md. The returnable packaging is an item kept on 204 (a row of «Рахунки обліку»:
«для тари 204 або 284»); the deposit has no VAT.
"""

import unittest

from hivefirm.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class PackagingCase(PostingCase):
    def setUp(self):
        super().setUp()
        from hivefirm.tests.factories.ledger import make_ledger_account_mapping
        from hivefirm.tests.factories.products import make_item

        self.crate = make_item(vat_rate=self.vat20).name
        make_ledger_account_mapping(account_purpose="stock", organization=self.payer, object_type="Item", object=self.crate, account="204")

    def packaging(self):
        return [{"item": self.crate, "quantity": 10, "price": 5, "amount": 50}]

    def assertNoVat(self, result):
        for entry in result:
            self.assertFalse({entry.get("account_dr"), entry.get("account_cr")} & {"641", "643", "644"}, entry["rule_code"])


class TestPurchaseReceiptPackagingPostings(PackagingCase):
    def _doc(self):
        return make_doc(
            "Purchase Receipt", self.payer, operation_kind="from_supplier", counterparty=self.supplier, contract=self.supplier_contract,
            currency=self.currency, warehouse=self.warehouse, department=self.department, inventory=[], packaging=self.packaging(),
        )

    def test_tr_1_packaging_received_from_the_supplier(self):
        result = entries(self._doc())
        self.assertEqual(codes(result), ["ТР-1"])
        self.assertEntry(
            result[0], "204", "631", 50,
            dr__item=self.crate, dr__warehouse=self.warehouse, cr__counterparty=self.supplier, cr__contract=self.supplier_contract,
        )
        self.assertEqual(result[0]["subconto_cr"]["settlement_document"], ("Purchase Receipt", "PUR-T2267-1"), "ТР-1")
        self.assertEqual(result[0]["qty_dr"], 10, "ТР-1 quantity")
        self.assertNoVat(result)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestSalesShipmentPackagingPostings(PackagingCase):
    def _doc(self):
        return make_doc(
            "Sales Shipment", self.payer, operation_kind="sale", counterparty=self.customer, contract=self.customer_contract,
            currency=self.currency, exchange_rate=1, exchange_multiplicity=1, warehouse=self.warehouse, inventory=[], packaging=self.packaging(),
        )

    def test_tr_2_packaging_passed_to_the_customer(self):
        result = entries(self._doc())
        self.assertEqual(codes(result), ["ТР-2"])
        self.assertEntry(
            result[0], "361", "204", 50,
            dr__counterparty=self.customer, dr__contract=self.customer_contract, cr__item=self.crate, cr__warehouse=self.warehouse,
        )
        self.assertEqual(result[0]["subconto_dr"]["settlement_document"], ("Sales Shipment", "SAL-T2267-1"), "ТР-2")
        self.assertEqual(result[0]["qty_cr"], 10, "ТР-2 quantity")
        self.assertNoVat(result)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestPackagingReturnPostings(PackagingCase):
    def _doc(self, kind):
        counterparty, contract = (self.supplier, self.supplier_contract) if kind == "to_supplier" else (self.customer, self.customer_contract)
        return make_doc(
            "Packaging Return", self.payer, operation_kind=kind, counterparty=counterparty, contract=contract,
            warehouse=self.warehouse, packaging=self.packaging(),
        )

    # docs/бухоблік/проводки-документів.md, ТР-3: «РО(розрахунки, Д) (К; Д; ДР) | РО(запаси, Н, С) (Н; С) | `amount` рядка | так (Кт)»;
    # ТР-4: «РО(запаси, Н, С) (Н; С) | РО(розрахунки, Д) (К; Д; ДР) | `amount` рядка | так (Дт)».
    # Actual: ValidationError «Document «Packaging Return» cannot be the subconto «Документи розрахунків з контрагентами»» —
    # Packaging Return is not in SETTLEMENT_DOCTYPES (hivefirm/ledger/data/subconto_kinds.py), the return is not posted.
    @unittest.expectedFailure
    def test_tr_3_returned_to_the_supplier(self):
        result = entries(self._doc("to_supplier"))
        self.assertEqual(codes(result), ["ТР-3"])
        self.assertEntry(
            result[0], "631", "204", 50,
            dr__counterparty=self.supplier, dr__contract=self.supplier_contract, cr__item=self.crate, cr__warehouse=self.warehouse,
        )
        self.assertEqual(result[0]["qty_cr"], 10, "ТР-3 quantity")

    @unittest.expectedFailure
    def test_tr_4_returned_by_the_customer(self):
        result = entries(self._doc("from_customer"))
        self.assertEqual(codes(result), ["ТР-4"])
        self.assertEntry(
            result[0], "204", "361", 50,
            dr__item=self.crate, dr__warehouse=self.warehouse, cr__counterparty=self.customer, cr__contract=self.customer_contract,
        )
        self.assertEqual(result[0]["qty_dr"], 10, "ТР-4 quantity")

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("to_supplier"))
        self.assertSilent(self._doc("from_customer"))
