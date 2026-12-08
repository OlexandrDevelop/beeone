# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-031: Customer Order — movements of the registers «Customer Orders Register» and «Stock» (reserve), closing.

Source of truth is docs/продажі/замовлення-покупця.md (sections «Рухи по регістрах», «Рухи замовлення-наряду по регістрах»,
«Скасування проведення і повторне проведення», «Статуси») and docs/склад/регістр-запаси.md. Where the task text differs
from the docs or cannot be checked as written:
- the document is not yet declared as a writer of the registers (no `Document Movements` record for «Customer Order»):
  `test_document_movements_declared` fixes it; Developer declares it in `hooks.py` (after-migrate ensure, append-only);
- a row of the type «Робота» cannot be saved in a sale order (PRD-024 refuses the item type on save), so the skip of the
  non-stock types is checked on the in-memory document through `make_movements()` (no stubs, no register writes);
  the same call checks that a service row with `reserve` > 0 writes no reserve;
- «є відвантаження» is read from the register «Customer Orders Register»: expense rows of this order written by other
  registrars (the shipment of PRD-008 writes them; the tests use the registrar fixture `make_customer_orders_register_row`);
- the posted edit is a plain `save()` of the posted order: the movements are rewritten in the same step (`repost`);
- `test_amounts_in_accounting_currency`: neither register has a non-zero money resource (the orders register has only
  `qty`, the reserve moves carry amount 0), so ×40 cannot be observed; the test checks that quantities are never
  multiplied by the rate and that the money resource of the reserve stays 0 in a USD order (exchange rate 40);
- the post checks of PRD-027 read only the table `inventory`, so a work order is refused on posting
  («Не заповнено список „Запаси“»); `test_work_order_movements` needs the post checks to read `works` and `materials`
  for the kind «Замовлення-наряд» (docs: «Додаткові перевірки замовлення-наряду»). Developer owns this change.
Deferred without stubs: nothing; the payment calendar and the resource load registers belong to PRD-032.
"""

import frappe

from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Customer Order"
ORDERS = "Customer Orders Register"
STOCK = "Stock"
REGISTRAR_TYPE = "Customer Order"
SHIPMENT_WARNING = "За замовленням є відвантаження; після скасування проведення воно стане некоректним"


def _make_order(**values):
    try:
        from beeone_app.tests.factories.sales import make_customer_order
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_customer_order is missing") from exc
    return make_customer_order(**values)


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    return make_item(**values)


def _vat_rate(rate=20.0):
    from beeone_app.tests.factories.products import make_vat_rate

    existing = frappe.db.get_value("VAT Rate", {"rate": rate, "vat_kind": "taxable", "disabled": 0}, "name")
    return existing or make_vat_rate(rate=rate).name


def _row(item, qty=1, price=100, **extra):
    """A consistent row of a Customer Order table (VAT 20 % on top of the amount)."""
    vat_rate = _vat_rate(20.0)
    amount = round(qty * price, 2)
    vat_amount = round(amount * 0.2, 2)
    row = {
        "item": item.name,
        "qty": qty,
        "uom_doctype": "UOM",
        "uom": item.stock_uom,
        "conversion_factor": 1,
        "price": price,
        "amount": amount,
        "vat_rate": vat_rate,
        "vat_amount": vat_amount,
        "total": round(amount + vat_amount, 2),
    }
    row.update(extra)
    return row


def _box_row(item, qty, box, factor=12, **extra):
    """A row in the unit «box» of the item (Item UOM) with `factor` base units."""
    return _row(item, qty=qty, uom_doctype="Item UOM", uom=box.name, conversion_factor=factor, **extra)


def _states():
    from beeone_app.sales.setup.customer_order_states import ensure_predefined_states

    ensure_predefined_states()
    return {
        key: frappe.db.get_value("Customer Order State", {"predefined_id": f"state_{key}"}, "name")
        for key in ("open", "in_progress", "completed", "canceled")
    }


def _messages():
    return "\n".join(str(entry) for entry in (frappe.local.message_log or []))


def _split(rows):
    """T-2755: the goods of an order of sale go to «Товари» (`inventory`), the services to «Послуги» (`services`)."""
    services = [r for r in rows if r.get("item") and frappe.db.get_value("Item", r["item"], "item_type") == "service"]
    return {"inventory": [r for r in rows if r not in services], "services": services}


class TestPrd031CustomerOrderMovementsOrdersReserve(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_business_unit, make_organization

        self.states = _states()
        self.organization = make_organization().name
        self.warehouse = make_business_unit(unit_type="warehouse")
        frappe.local.message_log = []

    # ---------------------------------------------------------------- helpers

    def _stock(self, item, qty, **dims):
        from beeone_app.tests.factories.inventory import put_stock

        put_stock(self.organization, self.warehouse.name, item.name, qty, **dims)

    def _order(self, rows, state="open", **values):
        values.setdefault("organization", self.organization)
        values.setdefault("reserve_warehouse", self.warehouse.name)
        return _make_order(**_split(rows), order_state=self.states[state], **values)

    def _posted(self, rows, state="open", **values):
        order = self._order(rows, state=state, **values)
        order.submit()
        order.reload()
        self.assertEqual(order.docstatus, 1)
        return order

    def _rows(self, order, register):
        return frappe.get_all(
            register,
            filters={"registrar_type": REGISTRAR_TYPE, "registrar": order.name},
            fields=["*"],
            order_by="line_no asc, creation asc, name asc",
            limit=0,
        )

    def _reserve_rows(self, order):
        return [row for row in self._rows(order, STOCK) if row.customer_order]

    def _free_rows(self, order):
        return [row for row in self._rows(order, STOCK) if not row.customer_order]

    def _ship(self, order, item, qty):
        from beeone_app.tests.factories.sales import make_customer_orders_register_row

        make_customer_orders_register_row(order, item, qty, "expense")

    def _balance(self, order):
        from beeone_app.tests.factories.inventory import balance

        return balance(ORDERS, customer_order=order.name)["qty"]

    def _move_state(self, order, state):
        doc = frappe.get_doc(DOCTYPE, order.name)
        doc.order_state = self.states[state]
        doc.save()
        return doc

    # ---------------------------------------------------------------- declaration

    def test_document_movements_declared(self):
        from frappe.beeone.registers import meta

        meta.clear_cache()
        self.assertEqual(sorted(meta.movement_registers(DOCTYPE)), sorted([ORDERS, STOCK, "Payment Calendar", "Resource Load Register"]))

    # ---------------------------------------------------------------- «Замовлення покупців»

    def test_orders_register_income_per_row(self):
        goods, service = _item(), _item(item_type="service")
        order = self._posted([_row(goods, qty=5), _row(service, qty=2)])
        rows = self._rows(order, ORDERS)
        self.assertEqual(len(rows), 2)
        self.assertEqual({row.direction for row in rows}, {"receipt"})
        self.assertEqual({row.item: float(row.qty) for row in rows}, {goods.name: 5.0, service.name: 2.0})

    def test_orders_register_base_units(self):
        from beeone_app.tests.factories.products import make_item_uom

        item = _item()
        box = make_item_uom(item=item.name, conversion_factor=12)
        order = self._posted([_box_row(item, 3, box)])
        rows = self._rows(order, ORDERS)
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0].qty), 36.0)

    def test_orders_register_rows_collapsed(self):
        item = _item()
        order = self._posted([_row(item, qty=2), _row(item, qty=3)])
        rows = self._rows(order, ORDERS)
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0].qty), 5.0)

    def test_orders_register_dimensions_and_attribute(self):
        from beeone_app.tests.factories.products import make_item_variant

        item = _item(use_variants=1)
        variant = make_item_variant(item=item.name)
        order = self._posted([_row(item, qty=4, item_variant=variant.name)], shipment_date="2026-07-01")
        rows = self._rows(order, ORDERS)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.organization, self.organization)
        self.assertEqual(row.customer_order, order.name)
        self.assertEqual(row.item, item.name)
        self.assertEqual(row.item_variant, variant.name)
        self.assertEqual(str(row.shipment_date), "2026-07-01")
        self.assertEqual(float(row.qty), 4.0)

    def test_orders_register_skips_non_stock_types(self):
        goods, service, work = _item(), _item(item_type="service"), _item(item_type="work")
        doc = _make_order(organization=self.organization, order_state=self.states["open"])
        doc.set("inventory", [])
        for item in (goods, service, work):
            doc.append("inventory", _row(item, qty=2, reserve=0))
        rows = doc.make_movements().get(ORDERS) or []
        self.assertEqual({row["item"] for row in rows}, {goods.name, service.name})

    # ---------------------------------------------------------------- states

    def test_canceled_state_has_no_movements(self):
        item = _item()
        self._stock(item, 10)
        order = self._posted([_row(item, qty=4, reserve=4)])
        self.assertTrue(self._rows(order, ORDERS) and self._reserve_rows(order))

        self._move_state(order, "canceled")
        self.assertEqual(self._rows(order, ORDERS), [])
        self.assertEqual(self._rows(order, STOCK), [])

        direct = self._posted([_row(item, qty=4, reserve=4)], state="canceled")
        self.assertEqual(self._rows(direct, ORDERS), [])
        self.assertEqual(self._rows(direct, STOCK), [])

    def test_completed_state_closes_order(self):
        item = _item()
        self._stock(item, 10)
        order = self._posted([_row(item, qty=5, reserve=2)])
        self._ship(order, item, 3)
        self.assertEqual(self._balance(order), 2.0)
        self.assertTrue(self._reserve_rows(order))

        self._move_state(order, "in_progress")
        self._move_state(order, "completed")
        closing = [row for row in self._rows(order, ORDERS) if row.direction == "expense"]
        self.assertEqual([float(row.qty) for row in closing], [-2.0])
        self.assertEqual(self._balance(order), 0.0)
        self.assertEqual(self._rows(order, STOCK), [])

    def test_completed_state_without_shipments_closes_full(self):
        item = _item()
        order = self._posted([_row(item, qty=5)], state="completed")
        closing = [row for row in self._rows(order, ORDERS) if row.direction == "expense"]
        self.assertEqual([float(row.qty) for row in closing], [-5.0])
        self.assertEqual(self._balance(order), 0.0)

    # ---------------------------------------------------------------- reserve

    def test_reserve_two_movements(self):
        item = _item()
        self._stock(item, 10)
        order = self._posted([_row(item, qty=4, reserve=4)])
        free, reserve = self._free_rows(order), self._reserve_rows(order)
        self.assertEqual(len(free), 1)
        self.assertEqual(len(reserve), 1)
        self.assertEqual((free[0].direction, float(free[0].qty), float(free[0].amount)), ("expense", -4.0, 0.0))
        self.assertEqual((reserve[0].direction, float(reserve[0].qty), float(reserve[0].amount)), ("receipt", 4.0, 0.0))
        for row in (free[0], reserve[0]):
            self.assertEqual(row.organization, self.organization)
            self.assertEqual(row.warehouse, self.warehouse.name)
            self.assertEqual(row.item, item.name)
        self.assertEqual(reserve[0].customer_order, order.name)

        from beeone_app.tests.factories.inventory import balance

        self.assertEqual(balance(STOCK, item=item.name, customer_order="")["qty"], 6.0)
        self.assertEqual(balance(STOCK, item=item.name, customer_order=order.name)["qty"], 4.0)

    def test_reserve_multiplied_by_factor(self):
        from beeone_app.tests.factories.products import make_item_uom

        item = _item()
        box = make_item_uom(item=item.name, conversion_factor=12)
        self._stock(item, 50)
        order = self._posted([_box_row(item, 2, box, reserve=2)])
        self.assertEqual([float(row.qty) for row in self._free_rows(order)], [-24.0])
        self.assertEqual([float(row.qty) for row in self._reserve_rows(order)], [24.0])

    def test_reserve_skipped_for_zero_and_services(self):
        goods, service = _item(), _item(item_type="service")
        order = self._posted([_row(goods, qty=3, reserve=0), _row(service, qty=1, reserve=0)])
        self.assertEqual(self._rows(order, STOCK), [])
        self.assertEqual(len(self._rows(order, ORDERS)), 2)

        doc = _make_order(organization=self.organization, order_state=self.states["open"])
        doc.set("inventory", [])
        doc.append("services", _row(service, qty=2, reserve=2))
        self.assertEqual(doc.make_movements().get(STOCK) or [], [])

    def test_reserve_not_written_in_open_completed(self):
        item = _item()
        self._stock(item, 10)
        order = self._posted([_row(item, qty=3, reserve=3)], state="completed")
        self.assertEqual(self._rows(order, STOCK), [])
        self.assertEqual(len(self._rows(order, ORDERS)), 2)  # income and the closing expense

    def test_reserve_negative_free_balance_rejected(self):
        item = _item(item_name=f"Стіл {frappe.generate_hash(length=5)}")
        self._stock(item, 3)
        order = self._order([_row(item, qty=5, reserve=5)])
        with self.assertRaises(frappe.ValidationError) as ctx:
            order.submit()
        self.assertIn(
            f"Недостатньо вільного залишку „{item.item_name}“ на складі „{self.warehouse.title}“: потрібно 5, вільно 3",
            str(ctx.exception),
        )
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 0)
        self.assertEqual(self._rows(order, ORDERS) + self._rows(order, STOCK), [])

    def test_reserve_free_balance_control_of_the_register(self):
        """The control of the register stops the posting even when the document check passes (the balance is read under lock)."""
        from unittest.mock import patch

        item = _item(item_name=f"Стіл {frappe.generate_hash(length=5)}")
        self._stock(item, 3)
        order = self._order([_row(item, qty=5, reserve=5)])
        with patch("beeone_app.inventory.stock_queries.free_balance", return_value=(50, 0)):
            with self.assertRaises(frappe.ValidationError) as ctx:
                order.submit()
        text = str(ctx.exception)
        self.assertIn("Недостатньо", text)
        self.assertIn(item.item_name, text)
        self.assertIn("потрібно 5, вільно 3", text)
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 0)
        self.assertEqual(self._rows(order, ORDERS) + self._rows(order, STOCK), [])

    # ---------------------------------------------------------------- work order

    def test_work_order_movements(self):
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_work_orders", 1)
        clear_settings_cache()
        from beeone_app.tests.factories.payroll import (
            make_employee,
            make_individual,
            make_individual_document,
            make_tax_id,
        )
        from beeone_app.tests.factories.sales import _order_line

        service, own, customer = _item(item_type="service"), _item(), _item()
        self._stock(own, 10)
        # the factory makes its own default performer with the default passport and tax id: this one differs
        performer = make_individual(documents=[make_individual_document(number="654321")], tax_id=make_tax_id())
        works = [{**_order_line(service, qty=2), "duration_hours": 2}]
        materials = [
            {**_order_line(own, qty=3), "source_kind": "own", "reserve": 3},
            {**_order_line(customer, qty=1, price=0), "source_kind": "customer", "reserve": 0},
        ]
        order = _make_order(
            operation_kind="work_order",
            organization=self.organization,
            order_state=self.states["open"],
            reserve_warehouse=self.warehouse.name,
            works=works,
            materials=materials,
            performers=[
                {
                    "employee": make_employee(organization=self.organization, individual=performer.name).name,
                    "line_start": "2026-06-15 09:00:00",
                    "line_end": "2026-06-15 11:00:00",
                    "hours": 2,
                }
            ],
        )
        order.submit()
        orders = {row.item: float(row.qty) for row in self._rows(order, ORDERS)}
        self.assertEqual(orders, {service.name: 2.0, own.name: 3.0})
        self.assertEqual(sum(orders.values()), 5.0)
        self.assertEqual([(row.item, float(row.qty)) for row in self._reserve_rows(order)], [(own.name, 3.0)])
        self.assertEqual([(row.item, float(row.qty)) for row in self._free_rows(order)], [(own.name, -3.0)])

    # ---------------------------------------------------------------- unpost, repost

    def test_cancel_posting_removes_all_movements(self):
        item = _item()
        self._stock(item, 10)
        order = self._posted([_row(item, qty=4, reserve=4)])
        self.assertTrue(self._rows(order, ORDERS) and self._rows(order, STOCK))
        order.cancel()
        self.assertEqual(self._rows(order, ORDERS), [])
        self.assertEqual(self._rows(order, STOCK), [])

        from beeone_app.tests.factories.inventory import balance

        self.assertEqual(balance(STOCK, item=item.name, customer_order="")["qty"], 10.0)

    def test_unpost_warns_when_shipments_exist(self):
        item = _item()
        order = self._posted([_row(item, qty=5)])
        self._ship(order, item, 3)
        frappe.local.message_log = []
        order.cancel()
        # the 1C model: the unposting ends in a draft
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 0)
        self.assertIn(SHIPMENT_WARNING, _messages())
        self.assertEqual(self._rows(order, ORDERS), [])

    def test_unpost_without_shipments_has_no_warning(self):
        item = _item()
        order = self._posted([_row(item, qty=5)])
        frappe.local.message_log = []
        order.cancel()
        # the 1C model: the unposting ends in a draft
        self.assertEqual(frappe.db.get_value(DOCTYPE, order.name, "docstatus"), 0)
        self.assertNotIn(SHIPMENT_WARNING, _messages())

    def _edit_qty(self, order, qty, reserve=None):
        doc = frappe.get_doc(DOCTYPE, order.name)
        row = doc.inventory[0]
        row.qty = qty
        row.amount = round(qty * row.price, 2)
        row.vat_amount = round(row.amount * 0.2, 2)
        row.total = round(row.amount + row.vat_amount, 2)
        if reserve is not None:
            row.reserve = reserve
        doc.save()
        return doc

    def test_posted_edit_replaces_movements(self):
        item = _item()
        self._stock(item, 20)
        order = self._posted([_row(item, qty=5, reserve=5)])
        self._edit_qty(order, 7, reserve=7)
        orders = self._rows(order, ORDERS)
        self.assertEqual([float(row.qty) for row in orders], [7.0])
        self.assertEqual([float(row.qty) for row in self._free_rows(order)], [-7.0])
        self.assertEqual([float(row.qty) for row in self._reserve_rows(order)], [7.0])

    def test_posted_edit_cannot_reduce_qty_below_shipped(self):
        item = _item()
        order = self._posted([_row(item, qty=5)])
        self._ship(order, item, 3)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._edit_qty(order, 2)
        self.assertIn("Кількість у рядку 1 менша за вже відвантажену (3)", str(ctx.exception))
        self.assertEqual([float(row.qty) for row in self._rows(order, ORDERS)], [5.0])

    # ---------------------------------------------------------------- currency

    def test_amounts_in_accounting_currency(self):
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_currency

        # a fresh site has multi-currency accounting off: a USD contract needs it
        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        item = _item()
        self._stock(item, 10)
        usd = make_currency("USD").name
        order = self._posted([_row(item, qty=4, price=50, reserve=4)], currency=usd, exchange_rate=40, exchange_multiplicity=1)
        self.assertEqual([float(row.qty) for row in self._rows(order, ORDERS)], [4.0])
        reserve = self._free_rows(order) + self._reserve_rows(order)
        self.assertEqual(sorted(float(row.qty) for row in reserve), [-4.0, 4.0])
        self.assertEqual({float(row.amount) for row in reserve}, {0.0})
