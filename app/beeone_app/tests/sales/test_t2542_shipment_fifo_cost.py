# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2542: the shipment writes the cost of sales at posting — FIFO of the receipt layers with the delivery allocated to the
batch, as 1С did (docs/продажі/регістр-продажі.md, видаткова-накладна.md «Рухи по регістрах»); the month closing writes only
the correction (docs/фінанси/закриття-місяця.md).

Scenario: FIFO accounting policy; receipts of 10 pieces for 400 (1 June) and 10 pieces for 600 (2 June) in one warehouse.
"""

from datetime import date, datetime, timedelta

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.finance.month_closing import account
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.closing import _enable_accounting, ensure_closing_data, make_month_closing_doc


def _receipt(organization, warehouse, item, day, qty, amount, key):
    from beeone_app.tests.factories.inventory import put_record

    moment = Moment(date(2026, 6, day), timedelta(0), datetime(2026, 6, day), key)
    dims = {"organization": organization, "warehouse": warehouse, "item": item, "qty": qty}
    put_record("Stock In Warehouses", "receipt", moment=moment, bin="", **dims)
    return put_record("Stock", "receipt", moment=moment, amount=amount, **dims)


class TestShipmentFifoCost(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ensure_closing_data()
        frappe.db.commit()

    def setUp(self):
        from beeone_app.tests.factories.company import make_accounting_policy, make_business_unit, make_organization
        from beeone_app.tests.factories.products import make_item, make_vat_rate

        self.organization = make_organization().name
        _enable_accounting(self.organization)
        make_accounting_policy(organization=self.organization, cost_method="fifo")
        self.warehouse = make_business_unit(unit_type="warehouse").name
        self.no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        self.item = make_item(vat_rate=self.no_vat).name
        self.first = _receipt(self.organization, self.warehouse, self.item, 1, 10, 400, "AAA")
        self.second = _receipt(self.organization, self.warehouse, self.item, 2, 10, 600, "AAB")

    def _ship(self, qty, submit=True, **values):
        from beeone_app.tests.factories.sales import make_sales_shipment

        row = {
            "item": self.item, "stock_owner": "own", "qty": qty, "uom_doctype": "UOM",
            "uom": frappe.db.get_value("Item", self.item, "stock_uom"), "conversion_factor": 1, "price": 100,
            "amount": 100 * qty, "vat_rate": self.no_vat, "vat_amount": 0, "total": 100 * qty,
        }
        values.setdefault("posting_date", "2026-06-15")
        return make_sales_shipment(rows=[row], organization=self.organization, warehouse=self.warehouse, submit=submit, **values)

    def _posted_cost(self, shipment):
        cost_item = frappe.db.get_value("Income Expense Item", {"predefined_id": "cost_of_goods"})
        sales = sum(r.cost for r in frappe.get_all(
            "Sales Register", {"registrar_type": "Sales Shipment", "registrar": shipment.name}, ["cost"]))
        expense = sum(r.expense for r in frappe.get_all(
            "Income Expense", {"registrar_type": "Sales Shipment", "registrar": shipment.name, "income_expense_item": cost_item},
            ["expense"]))
        stock = -sum(r.amount for r in frappe.get_all(
            "Stock", {"registrar_type": "Sales Shipment", "registrar": shipment.name}, ["amount"]))
        return sales, expense, stock

    def test_the_cost_takes_the_oldest_layers_first(self):
        shipment = self._ship(15)
        # 10 pieces of the first receipt for 400 and 5 of the second for 300
        self.assertEqual(self._posted_cost(shipment), (700, 700, 700))

    def test_a_repost_reads_the_stock_as_it_was_at_the_moment_of_the_shipment(self):
        # T-2562: a later shipment takes the first layer; the repost of the earlier one still takes it (400 for 10)
        early = self._ship(10, posting_date="2026-06-10")
        self._ship(10, posting_date="2026-06-20")
        early.reload()
        early.repost()
        self.assertEqual(self._posted_cost(early), (400, 400, 400))

    def test_the_management_entry_moves_the_cost_from_stock_to_the_cost_of_sales(self):
        shipment = self._ship(4)
        entries = frappe.get_all(
            "Management Entry", {"registrar_type": "Sales Shipment", "registrar": shipment.name},
            ["debit_account", "credit_account", "amount"],
        )
        moved = [(r.debit_account, r.credit_account, r.amount) for r in entries]
        self.assertIn((account("70"), account("20.1"), 160), moved)

    def test_a_second_shipment_continues_from_the_rest_of_the_layer(self):
        self._ship(8)
        shipment = self._ship(4, posting_date="2026-06-16")
        # 2 pieces left of the first layer (80) + 2 of the second (120)
        self.assertEqual(self._posted_cost(shipment)[0], 200)

    def test_a_shortage_is_costed_at_the_average_of_what_is_on_hand(self):
        shipment = self._ship(25, submit=False)
        from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import line_costs

        # the layers cover 20 pieces for 1000: the 25 pieces go at their average 50
        self.assertEqual(float(sum(line_costs(shipment).values())), 1250)

    def test_the_delivery_allocated_to_the_receipt_goes_into_the_cost_of_its_layer(self):
        # the second layer becomes a purchase receipt with a posted landed cost of 200 allocated to it (20 a piece)
        receipt = "PR-T2542-" + frappe.generate_hash(length=6)
        frappe.db.sql(
            "update `tabStock` set registrar_type = 'Purchase Receipt', registrar = %s where registrar = %s",
            (receipt, self.second.name),
        )
        landed = "LC-T2542-" + frappe.generate_hash(length=6)
        frappe.db.sql(
            "insert into `tabLanded Cost` (name, docstatus, organization, creation, modified) values (%s, 1, %s, now(), now())",
            (landed, self.organization),
        )
        frappe.db.sql(
            """insert into `tabLanded Cost Receipt` (name, parent, parenttype, parentfield, idx, docstatus, receipt, item, qty,
            allocated_amount, creation, modified) values (%s, %s, 'Landed Cost', 'allocation', 1, 1, %s, %s, 10, 200, now(), now())""",
            (landed + "-1", landed, receipt, self.item),
        )
        shipment = self._ship(12)
        # 10 × 40 + 2 × (60 + 20)
        self.assertEqual(self._posted_cost(shipment)[0], 560)

    def test_the_month_closing_writes_only_the_correction(self):
        shipment = self._ship(15)
        closing = make_month_closing_doc(self.organization)
        closing.submit()
        cost_item = frappe.db.get_value("Income Expense Item", {"predefined_id": "cost_of_goods"})
        correction = sum(r.expense for r in frappe.get_all(
            "Income Expense", {"registrar_type": "Month Closing", "registrar": closing.name, "income_expense_item": cost_item},
            ["expense"]))
        self.assertEqual(correction, 0)
        self.assertEqual(self._posted_cost(shipment)[:2], (700, 700))

    def test_the_cancel_removes_the_cost(self):
        shipment = self._ship(5)
        shipment.cancel()
        self.assertEqual(self._posted_cost(shipment), (0, 0, 0))
