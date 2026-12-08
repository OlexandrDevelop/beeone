# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2755: the order of sale keeps the goods in «Товари» (`inventory`) and the services in «Послуги» (`services`).

Source of truth: docs/продажі/замовлення-покупця.md («Табличні частини», «ТЧ «Послуги»», «Підсумки документа», «Рухи по
регістрах», «Введення на підставі»). Both tables are rows of Customer Order Inventory; a service is refused in «Товари»
and a good in «Послуги»; the totals, discounts, movements, prints and the documents on the basis read both tables; the
patch moves the services of the existing orders without changing their rows, sums and movements; the 1С loader puts
ТЧ «Услуги» into «Послуги».
"""

from types import SimpleNamespace
from unittest import mock

import frappe

from beeone_app.core import api
from beeone_app.tests.base import BeeOneTestCase

ORDER = "Customer Order"
ROWS = "Customer Order Inventory"
REGISTER = "Customer Orders Register"


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    return make_item(**values)


def _line(item, qty=1, price=100, **extra):
    from beeone_app.tests.factories.sales import _order_line

    return {**_order_line(item, qty=qty, price=price), **extra}


def _order(goods=(), services=(), **values):
    from beeone_app.tests.factories.sales import make_customer_order

    return make_customer_order(inventory=list(goods), services=list(services), **values)


def _states():
    from beeone_app.sales.setup.customer_order_states import ensure_predefined_states

    ensure_predefined_states()
    return {
        key: frappe.db.get_value("Customer Order State", {"predefined_id": f"state_{key}"}, "name")
        for key in ("open", "in_progress")
    }


def _register(order):
    return sorted(
        (row.item, float(row.qty), row.direction)
        for row in frappe.get_all(REGISTER, filters={"customer_order": order}, fields=["item", "qty", "direction"])
    )


class TestT2755CustomerOrderServices(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.good = _item()
        self.service = _item(item_type="service")

    # ---------------------------------------------------------------- structure and choice

    def test_services_table_structure(self):
        meta = frappe.get_meta(ORDER)
        services, goods = meta.get_field("services"), meta.get_field("inventory")
        self.assertEqual((services.fieldtype, services.options), ("Table", ROWS))
        self.assertEqual(goods.options, ROWS)
        self.assertIn("operation_kind=='sale'", services.depends_on)
        fields = [f.fieldname for f in meta.fields]
        self.assertEqual(fields.index("services"), fields.index("inventory") + 1)
        self.assertTrue(frappe.get_meta("Customer Order Auto Discount").has_field("service_row"))

    def test_rows_go_to_their_tables(self):
        order = _order([_line(self.good, qty=2)], [_line(self.service, price=50)])
        order.reload()
        self.assertEqual([r.item for r in order.inventory], [self.good.name])
        self.assertEqual([r.item for r in order.services], [self.service.name])
        self.assertEqual(order.services[0].parentfield, "services")

    def test_service_refused_in_goods(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _order([_line(self.good), _line(self.service)])
        self.assertIn("є послугою", str(ctx.exception))

    def test_good_refused_in_services(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _order([], [_line(self.good)])
        self.assertIn("не є послугою", str(ctx.exception))

    def test_service_has_no_reserve_or_batch(self):
        order = _order([_line(self.good)], [_line(self.service, reserve=1)])
        self.assertEqual(float(order.services[0].reserve), 0.0)
        self.assertFalse(order.services[0].batch)

    def test_choice_filters_by_item_type(self):
        from beeone_app.core.choice import choice_filters

        doc = {"doctype": ORDER, "operation_kind": "sale", "inventory": [], "services": []}
        self.assertEqual(choice_filters(doc, "inventory.item")["item_type"], ["in", ["stock"]])
        self.assertEqual(choice_filters(doc, "services.item")["item_type"], ["in", ["service"]])

    def test_work_order_refuses_services(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _order(operation_kind="work_order", services=[_line(self.service)])
        self.assertIn("„Послуги“ не заповнюють", str(ctx.exception))

    # ---------------------------------------------------------------- totals and form

    def test_totals_count_both_tables(self):
        order = _order([_line(self.good, qty=2, price=100)], [_line(self.service, qty=1, price=50)])
        goods, service = order.inventory[0], order.services[0]
        self.assertAlmostEqual(order.document_amount, goods.total + service.total, places=2)
        self.assertAlmostEqual(order.vat_amount, goods.vat_amount + service.vat_amount, places=2)
        self.assertGreater(service.total, 0)

    def test_service_column_change_recounts(self):
        order = _order([_line(self.good)], [_line(self.service, qty=1, price=50)])
        row = order.services[0]
        row.qty = 3
        result = api.field_changed(order, "services.qty", row_name=row.name)
        doc = result["doc"] if isinstance(result, dict) and "doc" in result else result
        services = doc.get("services") if hasattr(doc, "get") else doc["services"]
        amount = services[0].get("amount") if hasattr(services[0], "get") else services[0]["amount"]
        self.assertAlmostEqual(float(amount), 150.0, places=2)
        total = doc.get("document_amount")
        self.assertAlmostEqual(float(total), float(order.inventory[0].total) + float(services[0].get("total")), places=2)

    def test_service_item_fills_row(self):
        order = _order([_line(self.good)])
        row = order.append("services", {"item": self.service.name, "qty": 0})
        api.field_changed(order, "services.item", row_name=row.name)
        self.assertEqual(row.uom, self.service.stock_uom)
        self.assertEqual(float(row.qty), 1.0)

    # ---------------------------------------------------------------- automatic discounts

    def test_automatic_discount_detail_of_services(self):
        from beeone_app.pricing import discount_engine
        from beeone_app.tests.factories.company import enable_options
        from beeone_app.tests.factories.pricing import make_automatic_discount

        enable_options("use_discounts", "use_automatic_discounts")
        discount = make_automatic_discount(percent=5, scope_kind="all_items")
        order = _order([_line(self.good, price=100)], [_line(self.service, price=200)])
        discount_engine.apply_automatic_discounts(order)
        mine = [d for d in order.auto_discount_detail if d.discount == discount.name]
        self.assertEqual(
            sorted((int(d.get("service_row") or 0), d.inventory_row, float(d.amount)) for d in mine),
            [(0, 1, 5.0), (1, 1, 10.0)],
        )
        self.assertGreater(float(order.services[0].discount_amount), 0)
        order.save()  # the check of the detail accepts the rows of «Послуги»

    # ---------------------------------------------------------------- picker and scanner

    def test_picker_puts_each_item_into_its_table(self):
        from beeone_app.inventory import picker

        order = _order([_line(_item())])
        selected = [
            {"item": self.good.name, "qty": 2, "uom": self.good.stock_uom},
            {"item": self.service.name, "qty": 1, "uom": self.service.stock_uom},
        ]
        result = picker.transfer(order, selected)
        self.assertEqual(result["errors"], [])
        self.assertIn(self.good.name, [r.item for r in order.inventory])
        self.assertNotIn(self.service.name, [r.item for r in order.inventory])
        self.assertEqual([r.item for r in order.services], [self.service.name])
        self.assertEqual([r.idx for r in order.services], [1])
        order.save()

    # ---------------------------------------------------------------- movements, basis, print

    def _posted(self, goods, services):
        states = _states()
        order = _order(goods, services, order_state=states["in_progress"])
        order.submit()
        return order

    def test_orders_register_has_services(self):
        order = self._posted([_line(self.good, qty=2)], [_line(self.service, qty=3)])
        self.assertEqual(
            _register(order.name),
            sorted([(self.good.name, 2.0, "receipt"), (self.service.name, 3.0, "receipt")]),
        )

    def test_basis_invoice_act_shipment(self):
        from beeone_app.sales.doctype.customer_order import customer_order_basis as basis

        order = self._posted([_line(self.good, qty=2)], [_line(self.service, qty=3, price=40, content="Монтаж")])
        invoice = basis.make_sales_invoice(order.name)
        # the invoice has «Товари» and «Послуги» as well (T-2760)
        self.assertEqual([r.item for r in invoice.inventory], [self.good.name])
        self.assertEqual([r.item for r in invoice.services], [self.service.name])
        self.assertAlmostEqual(invoice.document_amount, order.document_amount, places=2)
        act = basis.make_service_act(order.name)
        self.assertEqual([(r.item, float(r.qty), r.content) for r in act.services], [(self.service.name, 3.0, "Монтаж")])
        self.assertAlmostEqual(act.document_amount, order.services[0].total, places=2)
        shipment = basis.make_sales_shipment(order.name)
        self.assertEqual([r.item for r in shipment.inventory], [self.good.name])

    def test_order_from_invoice_splits_rows(self):
        from beeone_app.sales.doctype.customer_order.customer_order_from_basis import make_customer_order_from_invoice
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        invoice = make_invoice_for_payment(inventory=[_line(self.good, qty=2)], services=[_line(self.service, qty=3)])
        copy = make_customer_order_from_invoice(invoice.name)
        self.assertEqual([r.item for r in copy.inventory], [self.good.name])
        self.assertEqual([r.item for r in copy.services], [self.service.name])
        self.assertAlmostEqual(copy.document_amount, invoice.document_amount, places=2)

    def test_print_reads_services(self):
        from beeone_app.core.print_options import print_lines
        from beeone_app.onec_forms.sales import customer_order_parts

        order = _order([_line(self.good, qty=2, price=100)], [_line(self.service, qty=1, price=50)])
        printed = print_lines(order, 0, ["inventory", "services"])
        self.assertEqual([line.r.item for line in printed.lines], [self.good.name, self.service.name])
        self.assertAlmostEqual(printed.total, 250.0, places=2)
        with mock.patch("beeone_app.onec_forms.sales._invoice_order_parts", side_effect=lambda d, k, g, s: (g, s)):
            goods, services = customer_order_parts(order)
        self.assertEqual(([r.item for r in goods], [r.item for r in services]), ([self.good.name], [self.service.name]))

    def test_customer_order_print_format_renders_services(self):
        order = _order([_line(self.good, qty=2, price=100)], [_line(self.service, qty=1, price=50)])
        html = frappe.get_print(ORDER, order.name, print_format="Замовлення покупця", doc=order)
        self.assertIn(self.service.item_name, html)
        self.assertIn(self.good.item_name, html)

    # ---------------------------------------------------------------- patch of the existing orders

    def _old_shape(self, order, layout):
        """Put the rows into the shape before T-2755: every row in «Товари», in the order of `layout` (row names)."""
        for idx, name in enumerate(layout, start=1):
            frappe.db.sql(
                'UPDATE "tabCustomer Order Inventory" SET "parentfield" = %s, "idx" = %s WHERE "name" = %s',
                ("inventory", idx, name),
            )

    def test_patch_moves_services_losslessly(self):
        from beeone_app.patches import t2755_customer_order_services as patch

        other = _item()
        order = self._posted(
            [_line(self.good, qty=2), _line(other, qty=1, price=30)], [_line(self.service, qty=3, price=40)]
        )
        good_row, other_row, service_row = order.inventory[0], order.inventory[1], order.services[0]
        # before T-2755: good, service, other — all in «Товари»; the detail refers to the 2nd and 3rd row
        self._old_shape(order, [good_row.name, service_row.name, other_row.name])
        discount = frappe.get_doc({"doctype": "Automatic Discount", "title": "T-2755 patch", "assignment": "percent",
            "percent": 1, "scope_kind": "all_items"}).insert(ignore_permissions=True)
        for number in (2, 3):
            frappe.get_doc({"doctype": "Customer Order Auto Discount", "parent": order.name, "parenttype": ORDER,
                "parentfield": "auto_discount_detail", "idx": number, "inventory_row": number,
                "discount": discount.name, "percent": 1, "amount": 1}).db_insert()
        columns = '"name", "item", "qty", "price", "amount", "vat_amount", "total", "discount_amount", "content"'
        before_rows = {
            r[0]: r[1:] for r in frappe.db.sql(f'SELECT {columns} FROM "tabCustomer Order Inventory" WHERE "parent" = %s', order.name)
        }
        before_head = frappe.db.get_value(ORDER, order.name, ["document_amount", "vat_amount", "modified"])
        before_register = _register(order.name)
        self.assertIn(order.name, patch._orders())

        self.assertEqual(patch.move_services(order.name), 1)

        after = frappe.get_doc(ORDER, order.name)
        self.assertEqual([(r.name, r.idx) for r in after.inventory], [(good_row.name, 1), (other_row.name, 2)])
        self.assertEqual([(r.name, r.idx) for r in after.services], [(service_row.name, 1)])
        after_rows = {
            r[0]: r[1:] for r in frappe.db.sql(f'SELECT {columns} FROM "tabCustomer Order Inventory" WHERE "parent" = %s', order.name)
        }
        self.assertEqual(after_rows, before_rows)
        self.assertEqual(frappe.db.get_value(ORDER, order.name, ["document_amount", "vat_amount", "modified"]), before_head)
        self.assertEqual(_register(order.name), before_register)
        detail = sorted((int(d.service_row or 0), d.inventory_row) for d in after.auto_discount_detail)
        self.assertEqual(detail, [(0, 2), (1, 1)])
        # a repeated run changes nothing
        self.assertNotIn(order.name, patch._orders())
        self.assertEqual(patch.move_services(order.name), 0)

    # ---------------------------------------------------------------- 1С loader

    def test_loader_puts_1c_services_into_services(self):
        from beeone_app.migration.utp import doc_sales

        items = {"g": self.good.name, "s": self.service.name}

        def item_row(ctx, row, **kw):
            return {"item": items[row["Номенклатура"]], "qty": row["Количество"]}

        record = {
            "Товары": [{"Номенклатура": "g", "Количество": 2}],
            "Услуги": [{"Номенклатура": "s", "Количество": 1, "Содержание": "Доставка по місту"}],
        }
        with mock.patch.multiple(
            doc_sales,
            header=lambda ctx, r, warehouse_field=None: {"counterparty": None, "organization": None},
            party=lambda *a, **k: None,
            vat_fields=lambda ctx, r: {},
            order_state=lambda ctx, posted: None,
            sale_price_type=lambda ctx, v: None,
            own_contact=lambda ctx, r, cp: None,
            item_row=item_row,
        ):
            ctx = SimpleNamespace(ref=lambda v, doctype: None)
            [(doctype, vals)] = doc_sales.customer_order(ctx, record)
            only_services = doc_sales.customer_order(ctx, {"Услуги": record["Услуги"]})
        self.assertEqual(doctype, ORDER)
        self.assertEqual([r["item"] for r in vals["inventory"]], [self.good.name])
        self.assertEqual([(r["item"], r["content"]) for r in vals["services"]], [(self.service.name, "Доставка по місту")])
        self.assertEqual([r["item"] for r in only_services[0][1]["services"]], [self.service.name])
