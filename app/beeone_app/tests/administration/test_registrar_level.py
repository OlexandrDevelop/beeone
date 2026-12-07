# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The grouping «Документ-реєстратор» of the register reports (administration/report/registrar_level) and the
presentation of a document as in 1C (beeone presentation): «<kind> <number> від <date>», the documents in their order,
running balances; the report «Залишки запасів» grouped item → document."""

from datetime import date, datetime, timedelta

import frappe
from frappe.beeone.presentation import document_title, document_titles
from frappe.beeone.registers.posting import Moment

from beeone_app.administration.report import registrar_level
from beeone_app.tests.base import BeeOneTestCase


def _put(organization, warehouse, item, day, movement, qty, amount, key):
    from beeone_app.tests.factories.inventory import put_record

    moment = Moment(date(2026, 6, day), timedelta(0), datetime(2026, 6, day), key)
    return put_record("Stock", movement, moment=moment, organization=organization, warehouse=warehouse, item=item,
                      qty=qty, amount=amount)


class TestRegistrarLevel(BeeOneTestCase):
    def test_presentation_has_the_kind_the_number_and_the_date(self):
        from beeone_app.tests.factories.sales import make_sales_shipment

        shipment = make_sales_shipment(posting_date="2026-06-15")
        title = document_title("Sales Shipment", shipment.name)
        # T-2739: the «Номер» of the document, not its technical name
        self.assertEqual(title, f"{frappe._('Sales Shipment')} {shipment.number} від 15.06.2026")
        self.assertEqual(document_titles([("No Such DocType", "X-1")]), {("No Such DocType", "X-1"): "X-1"})

    def test_running_balances_follow_the_documents(self):
        nodes = [
            {"opening": 10, "receipt": 0, "expense": 0},
            {"opening": 0, "receipt": 5, "expense": 0},
            {"opening": 0, "receipt": 0, "expense": 8},
        ]
        registrar_level.run_balances(nodes, (("opening", "receipt", "expense", "closing"),))
        self.assertEqual([(n["opening"], n["closing"]) for n in nodes], [(10, 10), (10, 15), (15, 7)])

    def test_stock_balance_by_documents(self):
        from beeone_app.inventory.report.stock_balance_report.stock_balance_report import execute
        from beeone_app.tests.factories.company import make_business_unit, make_organization
        from beeone_app.tests.factories.products import make_item

        organization = make_organization().name
        warehouse = make_business_unit(unit_type="warehouse").name
        item = make_item().name
        _put(organization, warehouse, item, 1, "receipt", 10, 400, "AAA")  # before the period: the opening balance
        second = _put(organization, warehouse, item, 12, "receipt", 5, 250, "AAB")
        third = _put(organization, warehouse, item, 10, "expense", 3, 120, "AAC")
        _cols, data, _msg = execute({
            "date_from": "2026-06-05", "date_to": "2026-06-30", "organization": [organization], "warehouse": [warehouse],
            "item": [item], "grouping": ["item", "registrar"],
        })
        docs = [r for r in data if r["indent"] == 1]
        self.assertEqual([r["group"] for r in docs], [
            frappe._(registrar_level.OPENING),
            document_title(third.doctype, third.name),
            document_title(second.doctype, second.name),
        ])
        self.assertEqual([(r["opening_qty"], r["receipt_qty"], r["expense_qty"], r["closing_qty"]) for r in docs],
                         [(10, 0, 0, 10), (10, 0, 3, 7), (7, 5, 0, 12)])
        self.assertEqual(docs[1]["bo_document"], {"doctype": third.doctype, "name": third.name, "title": docs[1]["group"]})
        self.assertEqual((data[0]["opening_qty"], data[0]["closing_qty"]), (10, 12))
