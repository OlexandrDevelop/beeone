# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

from types import SimpleNamespace
from unittest import mock

from frappe.tests import IntegrationTestCase

from beeone_app.sales.print_format.invoice_for_payment.qr_nbu import build_nbu_qr as order_qr
from beeone_app.sales.print_format.nbu_qr import build_payment_qr
from beeone_app.sales.print_format.sales_invoice_for_payment_form.qr_invoice import build_nbu_qr as invoice_qr

ORG = {"full_name": "ТОВ Ромашка", "title": "Romashka", "edrpou": "12345678", "rnokpp": ""}


def _doc(**kw):
    data = dict(bank_account="BA-1", organization="ORG-1", currency="UAH", document_amount=10.5, posting_date="2026-12-14", name="DOC-1")
    data.update(kw)

    class Doc(SimpleNamespace):
        def get(self, key, default=None):
            return getattr(self, key, default)

    return Doc(**data)


def _lines(builder, doc):
    def get_value(doctype, name, fields, as_dict=False):
        return ORG if doctype == "Organization" else "UA213223130000026007233566001"

    with mock.patch("frappe.db.get_value", side_effect=get_value):
        return builder(doc).split("\n")


class TestT2880NbuQr(IntegrationTestCase):
    def test_layout_is_nbu_002_with_empty_bic(self):
        lines = _lines(build_payment_qr_for("Оплата за рахунком"), _doc())
        self.assertEqual(len(lines), 12)
        self.assertEqual(lines[:5], ["BCD", "002", "1", "UCT", ""])
        self.assertEqual(lines[5:11], ["ТОВ Ромашка", "UA213223130000026007233566001", "UAH10.50", "12345678", "", ""])
        self.assertTrue(lines[11].startswith("Оплата за рахунком DOC-1"))

    def test_order_and_invoice_share_the_layout(self):
        doc = _doc()
        order = _lines(order_qr, doc)
        invoice = _lines(invoice_qr, doc)
        self.assertEqual(len(order), len(invoice))
        self.assertEqual(order[:11], invoice[:11])
        self.assertEqual(order[4], "")
        self.assertTrue(order[11].startswith("Оплата за замовленням DOC-1"))

    def test_empty_without_bank_account(self):
        self.assertEqual(build_payment_qr(_doc(bank_account=None), "x"), "")


def build_payment_qr_for(label):
    return lambda doc: build_payment_qr(doc, label)
