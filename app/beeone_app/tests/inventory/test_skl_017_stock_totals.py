# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for SKL-017: totals, indexes and reading functions of the «Stock» register.

Source of truth: docs/склад/регістр-запаси.md («Підсумки та продуктивність», «Типові запити»). The structure of the
register is SKL-006, its negative-balance control SKL-012: not tested here.
"""

import time
from datetime import date

import frappe
from frappe.beeone import db
from frappe.beeone.registers import totals

from beeone_app.tests.base import HiveFirmTestCase

TOTALS_MODE = "Monthly turnovers + current balance"
INDEXES = [
    ["organization", "warehouse", "item", "item_variant", "batch"],
    ["customer_order"],
    ["item", "posting_date"],
]


def _put_at(movement, on, **values):
    """`put_record` of the factories into «Stock», the movement carrying the moment of its registrar on date `on`.

    The registrar is stamped with the same date and time, so the register check (check «Момент») sees a correct document.
    """
    from frappe.beeone.registers.posting import document_moment
    from frappe.beeone.registers.record_set import RecordSet, register_write
    from frappe.utils import now_datetime

    from beeone_app.tests.factories.inventory import _ensure_register_fixture

    reg = frappe.get_doc("Register", "Stock")
    _ensure_register_fixture()
    registrar = frappe.get_doc(
        {"doctype": "Register Fixture", "register": "Stock", "posting_date": on, "posting_time": now_datetime().time()}
    ).insert(ignore_permissions=True)
    registrar.submit()
    sign = 1 if movement == "receipt" else -1
    row = dict(values)
    for field in reg.fields:
        if field.role == "Resource" and row.get(field.fieldname) is not None:
            row[field.fieldname] = sign * abs(row[field.fieldname])
    row[reg.direction_field] = movement
    with register_write():
        RecordSet("Stock", "Register Fixture", registrar.name, moment=document_moment(registrar)).append([row])
    return registrar


def _order(dims):
    from beeone_app.tests.factories.sales import make_customer_order

    return make_customer_order(organization=dims["organization"]).name


class TestSkl017StockTotals(HiveFirmTestCase):
    # ------------------------------------------------------------------ metadata

    def test_totals_mode_configured(self):
        self.assertTrue(frappe.db.exists("Register", "Stock"))
        self.assertEqual(frappe.get_doc("Register", "Stock").totals, TOTALS_MODE)

    def test_indexes_present(self):
        for columns in INDEXES:
            with self.subTest(columns=columns):
                self.assertTrue(db.index_on("tabStock", columns), f"index {columns} of 'Stock' is missing")

    # ------------------------------------------------------------------ reading functions

    def test_stock_balance_free_and_reserved(self):
        from beeone_app.inventory.stock_queries import stock_balance
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        order = _order(dims)
        put_stock(**dims, qty=10, amount=250)
        put_stock(**dims, qty=4, amount=80, customer_order=order)
        result = stock_balance(dims["organization"], dims["warehouse"], dims["item"])
        self.assertEqual(
            {k: float(result[k]) for k in ("free_qty", "free_amount", "reserved_qty", "reserved_amount")},
            {"free_qty": 10, "free_amount": 250, "reserved_qty": 4, "reserved_amount": 80},
        )

    def test_free_balance_pair(self):
        from beeone_app.inventory.stock_queries import free_balance
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        put_stock(**dims, qty=10, amount=250)
        put_stock(**dims, qty=3, amount=75, movement="expense")
        put_stock(**dims, qty=4, amount=80, customer_order=_order(dims))
        qty, amount = free_balance(dims["organization"], dims["warehouse"], dims["item"])
        self.assertEqual((float(qty), float(amount)), (7, 175))

    def test_stock_balance_variant_and_batch_filter(self):
        from beeone_app.inventory.stock_queries import free_balance
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock
        from beeone_app.tests.factories.products import make_item_batch

        from beeone_app.tests.factories.products import make_item

        dims = {**make_stock_dims(), "item": make_item(use_batches=1).name}
        batch = make_item_batch(item=dims["item"]).name
        put_stock(**dims, qty=5, amount=50)
        put_stock(**dims, qty=2, amount=30, batch=batch)
        self.assertEqual(float(free_balance(dims["organization"], dims["warehouse"], dims["item"])[0]), 5)
        self.assertEqual(float(free_balance(dims["organization"], dims["warehouse"], dims["item"], batch=batch)[0]), 2)

    def test_stock_balance_on_date(self):
        from beeone_app.inventory.stock_queries import stock_balance
        from beeone_app.tests.factories.inventory import make_stock_dims

        dims = make_stock_dims()
        _put_at("receipt", date(2026, 3, 10), **dims, qty=5, amount=50)
        _put_at("receipt", date(2026, 4, 10), **dims, qty=3, amount=30)
        args = (dims["organization"], dims["warehouse"], dims["item"])
        self.assertEqual(float(stock_balance(*args, date=date(2026, 3, 31))["free_qty"]), 5)
        self.assertEqual(float(stock_balance(*args, date="2026-04-30")["free_qty"]), 8)
        self.assertEqual(float(stock_balance(*args, date=date(2026, 2, 28))["free_qty"]), 0)

    def test_reserved_by_order_list(self):
        from beeone_app.inventory.stock_queries import reserved_by_order
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        order_1, order_2 = _order(dims), _order(dims)
        put_stock(**dims, qty=1, amount=20, customer_order=order_2)
        put_stock(**dims, qty=4, amount=80, customer_order=order_1)
        put_stock(**dims, qty=9, amount=90)
        put_stock(**dims, qty=1, amount=20, customer_order=_order(dims), movement="receipt")
        put_stock(**dims, qty=1, amount=20, customer_order=order_2, movement="expense")
        rows = [(order, float(qty)) for order, qty in reserved_by_order(dims["warehouse"], dims["item"])]
        self.assertNotIn(order_2, [order for order, _qty in rows], "a fully released reserve is not listed")
        self.assertIn((order_1, 4.0), rows)
        self.assertEqual([order for order, _qty in rows], sorted(order for order, _qty in rows))

    def test_reserved_by_order_sorted_two_orders(self):
        from beeone_app.inventory.stock_queries import reserved_by_order
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        order_1, order_2 = _order(dims), _order(dims)
        put_stock(**dims, qty=1, amount=20, customer_order=order_2)
        put_stock(**dims, qty=4, amount=80, customer_order=order_1)
        rows = [(order, float(qty)) for order, qty in reserved_by_order(dims["warehouse"], dims["item"])]
        self.assertEqual(rows, sorted([(order_1, 4.0), (order_2, 1.0)]))

    def test_average_cost(self):
        from beeone_app.inventory.stock_queries import average_cost
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        args = (dims["organization"], dims["warehouse"], dims["item"])
        self.assertEqual(average_cost(*args), 0)
        put_stock(**dims, qty=10, amount=250)
        self.assertEqual(float(average_cost(*args)), 25)
        put_stock(**dims, qty=10, amount=250, movement="expense")
        self.assertEqual(average_cost(*args), 0, "an empty balance has no cost, and no division by zero")

    def test_average_cost_ignores_reserve(self):
        from beeone_app.inventory.stock_queries import average_cost
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        put_stock(**dims, qty=10, amount=250)
        put_stock(**dims, qty=4, amount=400, customer_order=_order(dims))
        self.assertEqual(float(average_cost(dims["organization"], dims["warehouse"], dims["item"])), 25)

    # ------------------------------------------------------------------ totals

    def test_current_balance_matches_movements(self):
        from beeone_app.inventory.stock_queries import stock_balance
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        # the test registrar has no cancel handler: five reversals are posted as expense movements
        for _i in range(20):
            put_stock(**dims, qty=1, amount=10)
        for _i in range(5):
            put_stock(**dims, qty=1, amount=10, movement="expense")
        result = stock_balance(dims["organization"], dims["warehouse"], dims["item"])
        self.assertEqual((float(result["free_qty"]), float(result["free_amount"])), (15, 150))
        rows = frappe.get_all(
            "Stock",
            filters={"item": dims["item"], "warehouse": dims["warehouse"]},
            fields=["qty", "amount"],
            limit=0,
        )
        self.assertEqual((sum(r.qty for r in rows), sum(r.amount for r in rows)), (15, 150))

    def test_check_registers_clean(self):
        from frappe.beeone.registers.check import check_registers

        from beeone_app.tests.factories.inventory import make_stock_dims

        self.assertTrue(totals.has_current(frappe.get_doc("Register", "Stock")), "'Stock' has no current balance")
        known = check_registers("Stock")["issues"]

        def new_issues(**options):
            return [i for i in check_registers("Stock", **options)["issues"] if i not in known]

        dims = make_stock_dims()
        today = date.today()
        _put_at("receipt", today, **dims, qty=8, amount=80)
        _put_at("expense", today, **dims, qty=3, amount=30)
        _put_at("receipt", today, **dims, qty=2, amount=20, customer_order=_order(dims))
        self.assertEqual(check_registers("Stock")["checked"], ["Stock"])
        self.assertEqual(new_issues(), [])

        table = totals.current_table("Stock")
        frappe.db.sql(
            f"UPDATE {db.quote(table)} SET {db.quote('qty')} = {db.quote('qty')} + 7 WHERE {db.quote('item')} = %s",
            dims["item"],
        )
        self.assertTrue(new_issues(), "the damaged total is not found")
        self.assertEqual(new_issues(fix=True), [])
        self.assertEqual(new_issues(), [])

    # ------------------------------------------------------------------ performance

    def test_1000_rows_performance(self):
        from frappe.beeone.registers.posting import document_moment
        from frappe.beeone.registers.record_set import RecordSet, register_write
        from frappe.utils import now_datetime

        from beeone_app.inventory.stock_queries import stock_balance
        from beeone_app.tests.factories.inventory import _ensure_register_fixture, make_stock_dims

        dims = make_stock_dims()
        _ensure_register_fixture()
        now = now_datetime()
        registrar = frappe.get_doc(
            {"doctype": "Register Fixture", "register": "Stock", "posting_date": now.date(), "posting_time": now.time()}
        ).insert(ignore_permissions=True)
        registrar.submit()
        rows = [{**dims, "qty": 1, "amount": 2, "direction": "receipt"} for _ in range(1000)]
        started = time.monotonic()
        with register_write():
            RecordSet("Stock", "Register Fixture", registrar.name, moment=document_moment(registrar)).append(rows)
        result = stock_balance(dims["organization"], dims["warehouse"], dims["item"])
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual((float(result["free_qty"]), float(result["free_amount"])), (1000, 2000))
