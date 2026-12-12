# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ПДВ-1…5 — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («ПДВ»). A non-payer creates no tax liability and no tax credit.
"""

from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestTaxInvoicePostings(PostingCase):
    def _doc(self, kind, organization=None, **values):
        data = {
            "operation_kind": kind,
            "counterparty": self.customer,
            "currency": self.currency,
            "total_vat": 300,
            "base_document_type": "Sales Shipment",
            "base_document": "ВН-T2267-1",
        }
        data.update(values)
        return make_doc("Tax Invoice", organization or self.payer, **data)

    def test_pdv_1_liability_by_shipment_and_by_the_summary_of_the_month(self):
        for kind in ("shipment", "summary_month"):
            entry = by_code(entries(self._doc(kind)))["ПДВ-1"]
            self.assertEntry(entry, "643", "641", 300, dr__counterparty=self.customer, cr__tax_kind="vat")
            self.assertEqual(entry["subconto_dr"]["settlement_document"], ("Sales Shipment", "ВН-T2267-1"), kind)

    def test_pdv_1a_liability_by_the_invoice_on_oneself(self):
        # T-2836: a summary invoice with the type of the reason «на себе» closes 643 of its base document, not of the summary
        items = [{"event_document_type": "Sales Shipment", "event_document": "ВН-T2267-1", "vat_rate": None, "base": 1500, "vat_amount": 300}]
        doc = self._doc("summary_month", no_invoice_reason="below_purchase_price", items=items)
        result = by_code(entries(doc))
        self.assertEqual(list(result), ["ПДВ-1а"])
        self.assertEntry(result["ПДВ-1а"], "643", "641", 300, cr__tax_kind="vat")
        self.assertEqual(result["ПДВ-1а"]["subconto_dr"]["settlement_document"], ("Sales Shipment", "ВН-T2267-1"))

    def test_pdv_2_liability_by_the_prepayment(self):
        result = by_code(entries(self._doc("prepayment", base_document_type="Bank Receipt", base_document="НР-T2267-1")))
        self.assertEqual(list(result), ["ПДВ-2"])
        self.assertEntry(result["ПДВ-2"], "643", "641", 300, cr__tax_kind="vat")
        self.assertEqual(result["ПДВ-2"]["subconto_dr"]["settlement_document"], ("Bank Receipt", "НР-T2267-1"))

    def test_no_liability_for_a_non_payer_or_without_vat(self):
        self.assertEqual(entries(self._doc("shipment", self.non_payer)), [])
        self.assertEqual(entries(self._doc("shipment", total_vat=0)), [])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("shipment"))
        self.assertSilent(self._doc("prepayment"))


class TestTaxInvoiceAdjustmentPostings(PostingCase):
    def _doc(self, delta, organization=None):
        return make_doc(
            "Tax Invoice Adjustment",
            organization or self.payer,
            counterparty=self.customer,
            currency=self.currency,
            delta_vat=delta,
            base_document_type="Tax Invoice",
            base_document="ПН-T2267-1",
        )

    def test_pdv_3_delta_of_vat(self):
        entry = by_code(entries(self._doc(-120)))["ПДВ-3"]
        # a negative delta is a storno: the amount is carried with its sign
        self.assertEqual((entry["account_dr"], entry["account_cr"], entry["amount"]), ("643", "641", -120))
        self.assertEqual(entry["subconto_dr"]["settlement_document"], ("Tax Invoice", "ПН-T2267-1"))
        self.assertEqual(by_code(entries(self._doc(80)))["ПДВ-3"]["amount"], 80)

    def test_no_entries_for_a_non_payer_or_a_zero_delta(self):
        self.assertEqual(entries(self._doc(80, self.non_payer)), [])
        self.assertEqual(entries(self._doc(0)), [])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(80))


class TestIncomingTaxInvoicePostings(PostingCase):
    def _doc(self, kind, organization=None, **values):
        data = {
            "operation_kind": kind,
            "counterparty": self.supplier,
            "currency": self.currency,
            "total_vat": 200,
            "erpn_reg_number": "9000001",
            "credit_kind": "full",
            "purchase_document_type": "Purchase Receipt",
            "purchase_document": "ПН-T2267-1",
        }
        data.update(values)
        return make_doc("Incoming Tax Invoice", organization or self.payer, **data)

    def test_pdv_4_credit_of_an_invoice_and_of_an_import(self):
        for kind in ("invoice", "import"):
            entry = by_code(entries(self._doc(kind)))["ПДВ-4"]
            self.assertEntry(entry, "641", "644", 200, dr__tax_kind="vat", cr__counterparty=self.supplier)
            self.assertEqual(entry["subconto_cr"]["settlement_document"], ("Purchase Receipt", "ПН-T2267-1"), kind)

    def test_pdv_4_credit_share_and_no_credit(self):
        self.assertEqual(by_code(entries(self._doc("invoice", credit_kind="pro_rata", credit_share=25)))["ПДВ-4"]["amount"], 50)
        # T-2821: no credit — the VAT leaves 644 for the cost (ПДВ-6), there is no ПДВ-4
        self.assertEqual([e["rule_code"] for e in entries(self._doc("invoice", credit_kind="none"))], ["ПДВ-6"])

    def test_pdv_4_needs_the_registration_in_erpn(self):
        self.assertEqual(entries(self._doc("invoice", erpn_reg_number=None)), [])

    def test_pdv_5_received_adjustment(self):
        entry = by_code(entries(self._doc("adjustment", total_vat=-40)))["ПДВ-5"]
        self.assertEntry(entry, "641", "644", -40, cr__counterparty=self.supplier)

    def test_no_credit_for_a_non_payer(self):
        self.assertEqual(entries(self._doc("invoice", self.non_payer)), [])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("invoice"))
        self.assertSilent(self._doc("adjustment"))
