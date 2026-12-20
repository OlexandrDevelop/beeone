# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3030, audit 2026-12-20: the tax invoice «на себе» of art. 198.5 PKU is line 4.1 of the VAT return, not line 1.1.

Norm: ПКУ ст. 198.5 (compensating liabilities), ст. 201.1; Порядок № 1307, п. 11 (reasons 04, 08, 09, 13); form of наказ МФУ № 21
(line 4.x «нараховано відповідно до п. 198.5»). The shortage of 10 000 + VAT 2 000 with the summary invoice «на себе» (13) is
R41GA = 10 000 / R41GB = 2 000 and nothing in R11GA / R11GB."""

from unittest import mock

import frappe

from beeone_app.tax_reporting.report.vat_return import vat_return
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.tax_reporting.test_vat_return_audit import FILTERS, _credit, _import_invoice, _put, _rate, _vat_payer, _xml_fields
from beeone_app.vat.doctype.tax_invoice import tax_invoice_self as module


def _invoice(reason, base, vat, rate):
    return frappe.get_doc({
        "doctype": "Tax Invoice", "operation_kind": "summary_month", "tax_invoice_kind": "summary", "no_invoice_reason": reason,
        "items": [{"vat_rate": rate, "base": base, "vat_amount": vat}],
    })


def _register(organization, doc):
    """The receipts the invoice writes, put into the register as they are (registered)."""
    for row in doc.liabilities_movements():
        _put("VAT Liabilities", organization, **{k: v for k, v in row.items()
                                                 if k not in ("organization", "tax_period", "movement")})
    return [r["operation_class"] for r in doc.liabilities_movements()]


class TestSelfInvoiceLine4(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = _vat_payer()
        self.filters = {**FILTERS, "organization": self.org}

    def test_the_invoice_of_a_shortage_is_line_4_1_not_1_1(self):
        classes = _register(self.org, _invoice("non_business_use", 10000, 2000, _rate(20)))
        self.assertEqual(classes, ["compensating"])
        lines = vat_return.calculate(self.filters)
        fields = _xml_fields(lines)
        self.assertEqual((fields["R41GA"], fields["R41GB"]), (10000.0, 2000.0))
        self.assertEqual((fields["R11GA"], fields["R11GB"]), (0.0, 0.0))
        self.assertEqual(lines["1"]["base"], 0.0)
        self.assertEqual(lines["6.1"]["vat_amount"], 0.0)
        self.assertEqual(lines["10.1"]["vat_amount"], 2000.0)  # line 9 of the form: the compensating liability is in the total

    def test_every_reason_of_art_198_5_is_compensating_and_a_sale_is_not(self):
        for reason in ("own_nonproduction", "non_business_use", "asset_liquidation", "free_supply", "non_object_operations",
                       "exempt_operations"):
            self.assertEqual(_invoice(reason, 100, 20, _rate(20)).operation_class(frappe._dict(vat_rate=_rate(20))), "compensating")
        sale = _invoice("retail_fiscal", 100, 20, _rate(20))
        self.assertEqual(sale.operation_class(frappe._dict(vat_rate=_rate(20))), "taxable_main")

    def test_the_rate_of_the_invoice_goes_to_its_line(self):
        _register(self.org, _invoice("own_nonproduction", 1000, 70, _rate(7)))
        fields = _xml_fields(vat_return.calculate(self.filters))
        self.assertEqual((fields["R42GA"], fields["R42GB"], fields["R41GA"]), (1000.0, 70.0, 0.0))

    def test_the_credit_none_has_line_4_from_the_invoice_08_09_not_twice(self):
        _credit(self.org, 20, 500, 0, 100, kind="none")  # no invoice «на себе» yet: line 4 from the register of the credit
        fields = _xml_fields(vat_return.calculate(self.filters))
        self.assertEqual((fields["R41GA"], fields["R41GB"]), (500.0, 100.0))
        # the invoice 09 of the incoming invoice is in the register: line 4 is the invoice (once), the credit register is not added
        document = _import_invoice(self.org)
        _credit(self.org, 20, 500, 0, 100, kind="none", document=document, number="9101")
        with mock.patch.object(vat_return, "_covered_by_self_invoice", return_value={document}):
            _register(self.org, _invoice("exempt_operations", 400, 80, _rate(20)))
            lines = vat_return.calculate(self.filters)
        fields = _xml_fields(lines)
        self.assertEqual((fields["R41GA"], fields["R41GB"]), (500.0 + 400.0, 100.0 + 80.0))
        self.assertEqual(lines["10.1"]["vat_amount"], 180.0)


class TestNonCreditSelfInvoice(BeeOneTestCase):
    def _incoming(self, **values):
        data = {"doctype": "Incoming Tax Invoice", "name": "ВПН-T3030-2", "docstatus": 1, "organization": "ORG", "credit_kind": "none",
                "erpn_reg_number": "9100", "erpn_reg_date": "2026-11-10", "posting_date": "2026-11-10", "exchange_rate": 1,
                "non_credit_use": "exempt",
                "items": [{"vat_rate": "R20", "base": 500, "vat_amount": 100, "item_description": "Послуга"}]}
        data.update(values)
        return frappe._dict(data)

    def _make(self, source):
        real = frappe.get_doc

        def get_doc(*args, **kwargs):
            return source if args[:2] == ("Incoming Tax Invoice", source.name) else real(*args, **kwargs)

        with mock.patch.object(frappe, "get_doc", side_effect=get_doc), mock.patch.object(frappe.db, "sql", return_value=[]):
            return module.make_non_credit_self_invoice(source.name)

    def _source(self, **values):
        source = self._incoming(**values)
        source.items = [frappe._dict(r, get=r.get) for r in source.items]
        source.get = lambda key, default=None: source.__getitem__(key) if key in source else default
        return source

    def test_exempt_purchase_is_the_reason_09_and_not_object_is_08(self):
        doc = self._make(self._source())
        self.assertEqual((doc.no_invoice_reason, doc.operation_kind, doc.tax_invoice_kind), ("exempt_operations", "summary_month", "summary"))
        (row,) = doc.items
        self.assertEqual((row.base, row.vat_amount, row.total, row.event_document_type, row.event_document),
                         (500, 100, 600, "Incoming Tax Invoice", "ВПН-T3030-2"))
        (base,) = doc.bases
        self.assertEqual((base.document_amount, base.document_vat), (600, 100))
        self.assertEqual(self._make(self._source(non_credit_use="not_object")).no_invoice_reason, "non_object_operations")

    def test_the_foreign_currency_amounts_are_in_hryvnias(self):
        doc = self._make(self._source(exchange_rate=40, items=[{"vat_rate": "R20", "base": 10, "vat_amount": 2}]))
        (row,) = doc.items
        self.assertEqual((row.base, row.vat_amount), (400, 80))

    def test_no_use_a_credit_other_than_none_or_a_draft_is_refused(self):
        for values in ({"non_credit_use": ""}, {"credit_kind": "full"}, {"docstatus": 0}, {"erpn_reg_number": ""}):
            with self.assertRaises(frappe.ValidationError, msg=str(values)):
                self._make(self._source(**values))

    def test_the_codes_of_the_reasons_for_the_erpn(self):
        from beeone_app.vat.integrations import erpn_body

        self.assertEqual((erpn_body.REASON_CODES["non_object_operations"], erpn_body.REASON_CODES["exempt_operations"]), ("08", "09"))
