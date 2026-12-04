# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for SKL-012: control of negative balances of the register «Stock».

Source of truth: docs/склад/регістр-запаси.md («Контроль»). A helper submittable registrar writes «Stock» and its
`check_balances` calls `beeone_app.inventory.balances.check_stock(doc, movements)`, as the posting task of a real
document does through STOCK_CHECKS. Real actions run under real roles: the user posts, the register is read back.
"""

from unittest.mock import patch

import frappe
from frappe.utils import flt

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

REGISTRAR = "HF Test Stock Out"
ROW = "HF Test Stock Out Row"
POSTER = "Negative Stock Poster"
# a user who reads and posts the helper documents, without the right of posting with a negative balance
PLAIN_ROLES = ["System Manager", "Комірник"]
POSTER_ROLES = [*PLAIN_ROLES, POSTER]

ROW_FIELDS = [
    "direction",
    "warehouse",
    "item",
    "item_variant",
    "batch",
    "customer_order",
    "production_order",
    "qty",
    "amount",
]


def _ensure_registrar():
    """Create the helper registrar DocType and bind it to the register «Stock» (idempotent)."""
    if not frappe.db.exists("DocType", ROW):
        frappe.get_doc(
            {
                "doctype": "DocType",
                "name": ROW,
                "module": "Core",
                "custom": 1,
                "istable": 1,
                "fields": [
                    {"fieldname": name, "label": name, "fieldtype": "Float" if name in ("qty", "amount") else "Data"}
                    for name in ROW_FIELDS
                ],
            }
        ).insert(ignore_permissions=True)
    if not frappe.db.exists("DocType", REGISTRAR):
        frappe.get_doc(
            {
                "doctype": "DocType",
                "name": REGISTRAR,
                "module": "Core",
                "custom": 1,
                "is_submittable": 1,
                "fields": [
                    {"fieldname": "posting_date", "label": "Posting Date", "fieldtype": "Date"},
                    {"fieldname": "posting_time", "label": "Posting Time", "fieldtype": "Time"},
                    {"fieldname": "deletion_mark", "label": "Deletion Mark", "fieldtype": "Check"},
                    {"fieldname": "organization", "label": "Organization", "fieldtype": "Data"},
                    {"fieldname": "rows", "label": "Rows", "fieldtype": "Table", "options": ROW},
                ],
                "permissions": [
                    {"role": role, "read": 1, "write": 1, "create": 1, "submit": 1, "cancel": 1}
                    for role in ("System Manager", "Комірник")
                ],
            }
        ).insert(ignore_permissions=True)
    if not frappe.db.exists("Document Movements", REGISTRAR):
        frappe.get_doc(
            {
                "doctype": "Document Movements",
                "document_type": REGISTRAR,
                "registers": [{"doctype": "Document Movements Register", "register": "Stock"}],
            }
        ).insert(ignore_permissions=True)
    frappe.db.commit()
    from frappe.beeone.registers import meta as reg_meta

    reg_meta.clear_cache()


def _bind_controller():
    from beeone_app.core.document import HiveFirmDocument

    class _StockOut(HiveFirmDocument):
        def make_movements(self):
            rows = []
            for row in self.rows:
                sign = -1 if row.direction == "expense" else 1
                rows.append(
                    {
                        "organization": self.organization,
                        "warehouse": row.warehouse,
                        "item": row.item,
                        "item_variant": row.item_variant or None,
                        "batch": row.batch or None,
                        "customer_order": row.customer_order or None,
                        "production_order": row.production_order or None,
                        "qty": sign * abs(flt(row.qty)),
                        "amount": flt(row.amount) if row.direction == "adjust" else sign * abs(flt(row.amount)),
                        "direction": "expense" if sign < 0 else "receipt",
                    }
                )
            return {"Stock": rows}

        def check_balances(self):
            from beeone_app.inventory.balances import check_stock

            check_stock(self, self._collect_movements())

    frappe.controllers.setdefault(frappe.local.site, {})[REGISTRAR] = _StockOut


def _row(direction, warehouse, item, qty, amount=0, **dims):
    return {"direction": direction, "warehouse": warehouse, "item": item, "qty": qty, "amount": amount, **dims}


def _post(organization, rows):
    """Insert and submit a helper document with `rows`; returns the submitted document."""
    doc = frappe.get_doc(
        {
            "doctype": REGISTRAR,
            "posting_date": frappe.utils.nowdate(),
            "posting_time": frappe.utils.nowtime(),
            "organization": organization,
            "rows": rows,
        }
    ).insert()
    doc.submit()
    return doc


def _qty(**dims):
    from beeone_app.tests.factories.inventory import balance

    return balance("Stock", **dims)["qty"]


def _set_constant(value):
    from beeone_app.tests.factories.company import make_currency, make_beeone_settings

    # the constants are saved as a whole: the mandatory ones must be filled
    settings = frappe.get_doc("BeeOne Settings")
    values = {"allow_negative_stock": value}
    if not settings.accounting_currency:
        values["accounting_currency"] = make_currency().name
    if not settings.accounting_start_date:
        values["accounting_start_date"] = "2026-01-01"
    make_beeone_settings(**values)


class TestSkl012StockNegativeControl(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _ensure_registrar()

    def setUp(self):
        super().setUp()
        _bind_controller()
        _set_constant(0)
        from beeone_app.tests.factories.inventory import make_stock_dims

        self.dims = make_stock_dims()
        self.org = self.dims["organization"]
        self.wh = self.dims["warehouse"]
        self.item = self.dims["item"]
        self.item_title = frappe.db.get_value("Item", self.item, "item_name")
        self.wh_title = frappe.db.get_value("Business Unit", self.wh, "title")

    def _stock(self, qty, **dims):
        from beeone_app.tests.factories.inventory import put_stock

        return put_stock(self.org, self.wh, self.item, qty, **dims)

    def _expense(self, qty, rows=None, **dims):
        rows = rows or [_row("expense", self.wh, self.item, qty, **dims)]
        return _post(self.org, rows)

    def _free_message(self, need, have, item_title=None):
        return (
            f"Недостатньо залишку „{item_title or self.item_title}“ на складі „{self.wh_title}“: "
            f"потрібно {need}, вільно {have}"
        )

    def _assert_rejected(self, message, action):
        with self.assertRaises(frappe.ValidationError) as ctx:
            action()
        self.assertIn(message, frappe.utils.strip_html_tags(str(ctx.exception)))

    # ------------------------------------------------------------------ free balance

    def test_posting_within_balance_ok(self):
        self._stock(10)
        doc = self._expense(10)
        self.assertEqual(doc.docstatus, 1)
        self.assertEqual(_qty(item=self.item, warehouse=self.wh), 0)

    def test_free_shortage_message(self):
        self._stock(10)
        self._assert_rejected(self._free_message(12, 10), lambda: self._expense(12))
        self.assertEqual(frappe.db.count("Stock", {"registrar_type": REGISTRAR, "item": self.item}), 0)
        self.assertEqual(_qty(item=self.item, warehouse=self.wh), 10)

    def test_fractional_numbers_without_extra_zeros(self):
        self._stock(1)
        self._assert_rejected(self._free_message("2,5", 1), lambda: self._expense(2.5))

    def test_reserve_shortage_message(self):
        from beeone_app.tests.factories.sales import make_customer_order

        order = make_customer_order(organization=self.org).name
        self._stock(5, customer_order=order)
        message = (
            f"Недостатньо залишку „{self.item_title}“ на складі „{self.wh_title}“, резерв під „{order}“: "
            "потрібно 7, зарезервовано 5"
        )
        self._assert_rejected(message, lambda: self._expense(7, customer_order=order))
        self.assertEqual(_qty(item=self.item, customer_order=order), 5)

    def test_free_and_reserve_independent(self):
        from beeone_app.tests.factories.sales import make_customer_order

        order = make_customer_order(organization=self.org).name
        self._stock(10)
        self._stock(5, customer_order=order)
        self._assert_rejected(self._free_message(12, 10), lambda: self._expense(12))
        # the reserve does not cover the free balance, and the free balance does not cover the reserve
        with self.assertRaises(frappe.ValidationError):
            self._expense(6, customer_order=order)
        self.assertEqual(self._expense(5, customer_order=order).docstatus, 1)

    def test_production_order_reserve_separate(self):
        from beeone_app.tests.factories.manufacturing import make_production_order

        production = make_production_order(organization=self.org).name
        self._stock(4, production_order=production)
        self._stock(20)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._expense(6, production_order=production)
        text = frappe.utils.strip_html_tags(str(ctx.exception))
        self.assertIn(f"резерв під „{production}“: потрібно 6, зарезервовано 4", text)
        self.assertEqual(self._expense(3, production_order=production).docstatus, 1)
        self.assertEqual(_qty(item=self.item, production_order=production), 1)

    def test_variant_and_batch_are_separate_keys(self):
        from beeone_app.tests.factories.products import make_item_batch, make_item_variant

        item = self.item
        frappe.db.set_value("Item", item, {"use_batches": 1, "use_variants": 1})
        batch1 = make_item_batch(item=item).name
        batch2 = make_item_batch(item=item).name
        variant = make_item_variant(item=item).name
        self._stock(10, batch=batch1)
        self._stock(10, item_variant=variant)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._expense(1, batch=batch2)
        self.assertIn("потрібно 1, вільно 0", frappe.utils.strip_html_tags(str(ctx.exception)))
        with self.assertRaises(frappe.ValidationError):
            self._expense(1)  # the key without a variant and a batch is empty
        self.assertEqual(self._expense(1, batch=batch1).docstatus, 1)
        self.assertEqual(self._expense(1, item_variant=variant).docstatus, 1)

    def test_multi_row_same_key_summed(self):
        self._stock(10)
        rows = [_row("expense", self.wh, self.item, 6), _row("expense", self.wh, self.item, 6)]
        self._assert_rejected(self._free_message(12, 10), lambda: self._expense(0, rows=rows))

    def test_only_changed_keys_checked(self):
        from beeone_app.tests.factories.products import make_item

        other = make_item()
        _set_constant(1)
        with self.as_user(POSTER_ROLES):
            self._expense(3, rows=[_row("expense", self.wh, other.name, 3)])
        self.assertEqual(_qty(item=other.name, warehouse=self.wh), -3)
        _set_constant(0)
        self._stock(10)
        # the negative balance of another item does not block this document
        self.assertEqual(self._expense(4).docstatus, 1)
        self.assertEqual(_qty(item=self.item, warehouse=self.wh), 6)

    # ------------------------------------------------------------------ allow_negative_stock + right

    def test_negative_allowed_with_constant_and_right(self):
        self._stock(10)
        _set_constant(1)
        with self.as_user(POSTER_ROLES):
            doc = self._expense(12)
        self.assertEqual(doc.docstatus, 1)
        self.assertEqual(_qty(item=self.item, warehouse=self.wh), -2)

    def test_constant_on_without_right_rejected(self):
        self._stock(10)
        _set_constant(1)
        with self.as_user(PLAIN_ROLES):
            self.assertNotIn(POSTER, frappe.get_roles())
            self._assert_rejected(self._free_message(12, 10), lambda: self._expense(12))
        self.assertEqual(_qty(item=self.item, warehouse=self.wh), 10)

    def test_right_without_constant_rejected(self):
        self._stock(10)
        _set_constant(0)
        with self.as_user(POSTER_ROLES):
            self.assertIn(POSTER, frappe.get_roles())
            self._assert_rejected(self._free_message(12, 10), lambda: self._expense(12))
        self.assertEqual(_qty(item=self.item, warehouse=self.wh), 10)

    def test_amount_not_controlled(self):
        rows = [_row("adjust", self.wh, self.item, 0, amount=-50)]
        doc = self._expense(0, rows=rows)
        self.assertEqual(doc.docstatus, 1)
        from beeone_app.tests.factories.inventory import balance

        self.assertEqual(balance("Stock", item=self.item, warehouse=self.wh)["amount"], -50)

    # ------------------------------------------------------------------ lock and unposting

    def test_balance_read_with_lock(self):
        from frappe.beeone.registers.query import current_balance as real

        self._stock(10)
        with patch("beeone_app.core.balances.current_balance", side_effect=real) as spy:
            self._expense(4)
        self.assertTrue(spy.called)
        for call in spy.call_args_list:
            self.assertEqual(call.args[0], "Stock")
            self.assertTrue(call.kwargs.get("lock"), "the balance must be read with lock=True")

    def test_unpost_that_breaks_balance_rejected(self):
        receipt = _post(self.org, [_row("receipt", self.wh, self.item, 10)])
        self._expense(8)
        self.assertEqual(_qty(item=self.item, warehouse=self.wh), 2)
        with self.assertRaises(frappe.ValidationError) as ctx:
            receipt.cancel()
        text = frappe.utils.strip_html_tags(str(ctx.exception))
        # the same message as for a shortage; the numbers of an unposting are not fixed by the docs
        self.assertIn(f"Недостатньо залишку „{self.item_title}“ на складі „{self.wh_title}“: потрібно ", text)
        receipt.reload()
        self.assertEqual(receipt.docstatus, 1)
        self.assertEqual(_qty(item=self.item, warehouse=self.wh), 2)
