# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-034: Customer Order — create on the basis: Sales Invoice for Payment, Sales Shipment, Service Act.

Source of truth is docs/продажі/замовлення-покупця.md (sections «Введення на підставі», «Замовлення-наряд»,
«Рухи по регістрах») and docs/05-платформа.md (`basis_map`, `make_on_basis`). Where the task text differs from the docs
or the built structure:
- the function names of `customer_order_basis.py` are not fixed by the docs, so the tests find the commands in
  `beeone_app.sales.platform.BASIS` by `source`/`target` and call the registered `method` with the registered `args`
  (the way `make_on_basis` does); the real `make_on_basis` is called for the role checks;
- the back reference in the rows of the shipment and the act is the Link `row_order` (PRD-008, PRD-009), not
  `customer_order`; the header field `customer_order` exists in all three documents (`test_back_reference_field_exists`);
- «невідвантажений залишок» is read from the register «Customer Orders Register» (receipt of the posted order minus the
  expense rows of other registrars: the tests write them with the fixture `make_customer_orders_register_row`);
  the same register is the source of the unfulfilled remainder of the act (service rows);
- the `bank_account` and `amount_includes_vat` of the order are checked on the invoice only: the docs list them for the
  invoice header; the shipment and the act take «шапка» without that list;
- «відповідальний = співробітник поточного користувача» is checked with an Employee whose `user` is the session user.
Deferred without stubs: nothing; other documents on the basis (money, purchases, production, VAT, CRM, time) are PRD-035.
"""

import frappe

from beeone_app.tests.base import BeeOneTestCase

ORDER = "Customer Order"
INVOICE = "Sales Invoice for Payment"
SHIPMENT = "Sales Shipment"
ACT = "Service Act"
TODAY = "2026-07-01"
CANCELED_MESSAGE = "Замовлення у стані „Скасоване“: введення на підставі недоступне"


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    return make_item(**values)


def _line(item, qty=1, price=100, **extra):
    from beeone_app.tests.factories.sales import _order_line

    return {**_order_line(item, qty=qty, price=price), **extra}


def _split(rows):
    """T-2755: the goods of an order of sale go to «Товари» (`inventory`), the services to «Послуги» (`services`)."""
    services = [r for r in rows if r.get("item") and frappe.db.get_value("Item", r["item"], "item_type") == "service"]
    return {"inventory": [r for r in rows if r not in services], "services": services}


def _states():
    from beeone_app.sales.setup.customer_order_states import ensure_predefined_states

    ensure_predefined_states()
    return {
        key: frappe.db.get_value("Customer Order State", {"predefined_id": f"state_{key}"}, "name")
        for key in ("open", "in_progress", "completed", "canceled")
    }


def _entry(target):
    from beeone_app.sales import platform

    found = [e for e in platform.BASIS if e.get("source") == ORDER and e.get("target") == target]
    if len(found) != 1:
        raise AssertionError(f"BASIS must have exactly one record {ORDER} -> {target}, found {len(found)}")
    return found[0]


def _make(order_name, target):
    """The new unsaved document made by the registered command of `target`."""
    from frappe.beeone.basis import fill_args

    entry = _entry(target)
    args = fill_args(entry.get("args") or {"source_name": "{name}"}, order_name, ORDER)
    return frappe.get_attr(entry["method"])(**args)


class TestPrd034CustomerOrderBasisSales(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_business_unit, make_organization

        self.states = _states()
        self.organization = make_organization().name
        self.warehouse = make_business_unit(unit_type="warehouse")
        frappe.local.message_log = []

    # ---------------------------------------------------------------- helpers

    def _order(self, rows, submit=True, state="open", **values):
        from beeone_app.tests.factories.sales import make_customer_order

        values.setdefault("organization", self.organization)
        values.setdefault("reserve_warehouse", self.warehouse.name)
        order = make_customer_order(**_split(rows), order_state=self.states[state], **values)
        if submit:
            order.submit()
            order.reload()
        return order

    def _work_order(self, works, materials, **values):
        from beeone_app.tests.factories.sales import make_customer_order

        order = make_customer_order(
            operation_kind="work_order",
            organization=self.organization,
            order_state=self.states["open"],
            reserve_warehouse=self.warehouse.name,
            works=works,
            materials=materials,
            **values,
        )
        order.submit()
        order.reload()
        return order

    def _ship(self, order, item, qty):
        from beeone_app.tests.factories.sales import make_customer_orders_register_row

        make_customer_orders_register_row(order, item, qty, direction="expense")

    # ---------------------------------------------------------------- registry

    def test_basis_registered(self):
        from beeone_app.sales import platform

        # the documents of other subsystems on the basis of the order are PRD-035 (customer_order_basis_other)
        module = "beeone_app.sales.doctype.customer_order.customer_order_basis."
        found = {e["target"]: e for e in platform.BASIS
                 if e.get("source") == ORDER and e["method"].startswith(module)}
        self.assertEqual(set(found), {INVOICE, SHIPMENT, ACT})
        self.assertEqual(len([e for e in platform.BASIS if e.get("source") == ORDER and e["target"] in found]), 3)
        for target, entry in found.items():
            with self.subTest(target=target):
                self.assertTrue(entry.get("submitted"))
                self.assertTrue(entry.get("label"))
                self.assertTrue(frappe.get_attr(entry["method"]))
        self.assertEqual(len({e["method"] for e in found.values()}), 3)

    def test_basis_map_collected_for_button(self):
        """The button «Створити на підставі» shows the three commands (they reach `basis_map`)."""
        from beeone_app.core.platform import get_basis_map

        targets = {e["target"] for e in get_basis_map() if e.get("source") == ORDER}
        self.assertTrue({INVOICE, SHIPMENT, ACT} <= targets)

    # ---------------------------------------------------------------- invoice

    def test_invoice_header_copied(self):
        from beeone_app.tests.factories.pricing import make_price_type

        price_type = make_price_type().name
        item = _item()
        # VAT inside the amount (А2 for `amount_includes_vat`): vat = amount * rate / (100 + rate), total = amount.
        rate = frappe.db.get_value("VAT Rate", item.vat_rate, "rate") or 0
        line = _line(item, qty=1, price=120)
        line.update(amount=120, vat_amount=round(120 * rate / (100 + rate), 2), total=120)
        order = self._order(
            [line],
            price_type=price_type,
            amount_includes_vat=1,
            vat_taxation="taxable",
        )
        invoice = _make(order.name, INVOICE)
        self.assertEqual(invoice.doctype, INVOICE)
        self.assertTrue(invoice.is_new())
        self.assertTrue(not invoice.name or str(invoice.name).startswith("new-"))
        for field in ("organization", "counterparty", "contract", "price_type", "currency", "vat_taxation", "bank_account"):
            with self.subTest(field=field):
                self.assertEqual(invoice.get(field), order.get(field))
        self.assertEqual(invoice.price_type, price_type)
        self.assertEqual(int(invoice.amount_includes_vat or 0), 1)
        self.assertEqual(invoice.customer_order, order.name)

    def test_invoice_rows_all_with_prices(self):
        a, b, c = _item(), _item(), _item(item_type="service")
        order = self._order(
            [
                _line(a, qty=2, price=50),
                _line(b, qty=3, price=70, discount_percent=10),
                _line(c, qty=1, price=300),
            ]
        )
        invoice = _make(order.name, INVOICE)
        # «Товари» of the order go to «Товари» of the invoice, «Послуги» to «Послуги» (T-2760)
        self.assertEqual((len(invoice.inventory), len(invoice.services)), (2, 1))
        pairs = list(zip(order.inventory, invoice.inventory)) + list(zip(order.services, invoice.services))
        self.assertEqual(len(pairs), 3)
        for source, row in pairs:
            with self.subTest(item=source.item):
                self.assertEqual(row.item, source.item)
                self.assertEqual(float(row.qty), float(source.qty))
                self.assertEqual(float(row.price), float(source.price))
                self.assertEqual(float(row.discount_percent or 0), float(source.discount_percent or 0))
                self.assertEqual(row.vat_rate, source.vat_rate)

    def test_invoice_work_order_takes_works_and_own_materials(self):
        service, own, customer = _item(item_type="service"), _item(), _item()
        order = self._work_order(
            works=[{**_line(service, qty=2), "duration_hours": 2}],
            materials=[
                {**_line(own, qty=3), "source_kind": "own", "reserve": 0},
                {**_line(customer, qty=1, price=0), "source_kind": "customer", "reserve": 0},
            ],
        )
        invoice = _make(order.name, INVOICE)
        # the works go to «Послуги» of the invoice, the own materials to «Товари» (T-2760)
        self.assertEqual([r.item for r in invoice.inventory], [own.name])
        self.assertEqual([r.item for r in invoice.services], [service.name])

    # ---------------------------------------------------------------- shipment

    def test_shipment_only_unshipped_stock(self):
        full, part, service = _item(), _item(), _item(item_type="service")
        order = self._order([_line(full, qty=5), _line(part, qty=10, price=20), _line(service, qty=2)])
        self._ship(order, full, 5)
        self._ship(order, part, 4)
        shipment = _make(order.name, SHIPMENT)
        self.assertEqual(shipment.doctype, SHIPMENT)
        self.assertEqual([(r.item, float(r.qty)) for r in shipment.inventory], [(part.name, 6.0)])
        self.assertEqual(shipment.customer_order, order.name)
        self.assertEqual(shipment.inventory[0].row_order, order.name)

    def test_shipment_qty_in_row_uom(self):
        from beeone_app.tests.factories.products import make_item_uom

        item = _item()
        box = make_item_uom(item=item.name, conversion_factor=12)
        order = self._order(
            [_line(item, qty=3, price=120, uom_doctype="Item UOM", uom=box.name, conversion_factor=12)]
        )
        self._ship(order, item, 12)
        row = _make(order.name, SHIPMENT).inventory[0]
        self.assertEqual(float(row.qty), 2.0)
        self.assertEqual((row.uom_doctype, row.uom, float(row.conversion_factor)), ("Item UOM", box.name, 12.0))

    def test_shipment_warehouse_is_reserve_warehouse(self):
        order = self._order([_line(_item())])
        self.assertEqual(_make(order.name, SHIPMENT).warehouse, self.warehouse.name)

    def test_shipment_prices_from_order(self):
        item = _item()
        order = self._order([_line(item, qty=4, price=80, discount_percent=5)])
        row = _make(order.name, SHIPMENT).inventory[0]
        self.assertEqual(float(row.price), 80.0)
        self.assertEqual(float(row.discount_percent or 0), 5.0)
        self.assertEqual(row.vat_rate, order.inventory[0].vat_rate)
        self.assertEqual(float(row.qty), 4.0)

    def test_shipment_no_remainder_error(self):
        item = _item()
        order = self._order([_line(item, qty=2)])
        self._ship(order, item, 2)
        self.assertFrappeError(lambda: _make(order.name, SHIPMENT), f"За замовленням „{order.name}“ немає невідвантажених рядків")

    def test_shipment_work_order_takes_own_materials(self):
        service, own, customer, shipped = _item(item_type="service"), _item(), _item(), _item()
        order = self._work_order(
            works=[{**_line(service, qty=2), "duration_hours": 2}],
            materials=[
                {**_line(own, qty=5), "source_kind": "own", "reserve": 0},
                {**_line(shipped, qty=1), "source_kind": "own", "reserve": 0},
                {**_line(customer, qty=1, price=0), "source_kind": "customer", "reserve": 0},
            ],
        )
        self._ship(order, own, 2)
        self._ship(order, shipped, 1)
        shipment = _make(order.name, SHIPMENT)
        self.assertEqual([(r.item, float(r.qty)) for r in shipment.inventory], [(own.name, 3.0)])

    # ---------------------------------------------------------------- act

    def test_act_only_services_unfulfilled(self):
        done, open_, stock = _item(item_type="service"), _item(item_type="service"), _item()
        order = self._order([_line(done, qty=2, price=500), _line(open_, qty=1, price=300), _line(stock, qty=4)])
        self._ship(order, done, 2)
        act = _make(order.name, ACT)
        self.assertEqual(act.doctype, ACT)
        self.assertEqual([(r.item, float(r.qty)) for r in act.services], [(open_.name, 1.0)])
        self.assertEqual(act.customer_order, order.name)
        self.assertEqual(act.services[0].row_order, order.name)
        self.assertEqual(float(act.services[0].price), 300.0)

    def test_act_partial_remainder(self):
        service = _item(item_type="service")
        order = self._order([_line(service, qty=2)])
        self._ship(order, service, 1)
        act = _make(order.name, ACT)
        self.assertEqual([(r.item, float(r.qty)) for r in act.services], [(service.name, 1.0)])

    def test_work_order_to_act_takes_works(self):
        done, open_, material = _item(item_type="service"), _item(item_type="service"), _item()
        order = self._work_order(
            works=[{**_line(done, qty=1), "duration_hours": 1}, {**_line(open_, qty=3), "duration_hours": 3}],
            materials=[{**_line(material, qty=2), "source_kind": "own", "reserve": 0}],
        )
        self._ship(order, done, 1)
        self._ship(order, open_, 1)
        act = _make(order.name, ACT)
        self.assertEqual([(r.item, float(r.qty)) for r in act.services], [(open_.name, 2.0)])

    # ---------------------------------------------------------------- common rules

    def test_canceled_order_rejected(self):
        order = self._order([_line(_item())])
        frappe.db.set_value(ORDER, order.name, "order_state", self.states["canceled"], update_modified=False)
        for target in (INVOICE, SHIPMENT, ACT):
            with self.subTest(target=target):
                self.assertFrappeError(lambda: _make(order.name, target), CANCELED_MESSAGE)

    def test_back_reference_field_exists(self):
        for doctype in (INVOICE, SHIPMENT, ACT):
            with self.subTest(doctype=doctype):
                field = frappe.get_meta(doctype).get_field("customer_order")
                self.assertIsNotNone(field)
                self.assertEqual((field.fieldtype, field.options), ("Link", ORDER))

    def test_basis_dates_and_user_defaults(self):
        from beeone_app.tests.factories.payroll import make_employee

        employee = make_employee(user=frappe.session.user)
        item, service = _item(), _item(item_type="service")
        order = self._order([_line(item, qty=1), _line(service, qty=1)])
        with self.on_date(TODAY):
            for target in (INVOICE, SHIPMENT, ACT):
                with self.subTest(target=target):
                    doc = _make(order.name, target)
                    self.assertEqual(str(doc.posting_date)[:10], TODAY)
                    self.assertEqual(doc.responsible, employee.name)
                    self.assertEqual(doc.owner, frappe.session.user)
        shipment = _make(order.name, SHIPMENT)
        self.assertEqual(shipment.operation_kind, "sale")

    # ---------------------------------------------------------------- real actions under roles

    def test_make_on_basis_under_roles(self):
        """The real `make_on_basis` of the platform: a head makes the three documents; a storekeeper may not create."""
        from frappe.beeone.basis import make_on_basis

        item, service = _item(), _item(item_type="service")
        order = self._order([_line(item, qty=2), _line(service, qty=1)])
        with self.as_user(["Керівник"]):
            for target in (INVOICE, SHIPMENT, ACT):
                with self.subTest(target=target):
                    entry = _entry(target)
                    doc = make_on_basis(ORDER, order.name, entry["method"], target)
                    doc = frappe.get_doc(doc) if isinstance(doc, dict) else doc
                    self.assertEqual(doc.doctype, target)
                    self.assertEqual(doc.customer_order, order.name)
        with self.as_user(["Комірник"]):
            with self.assertRaises(frappe.PermissionError):
                make_on_basis(ORDER, order.name, _entry(INVOICE)["method"], INVOICE)

    def test_make_on_basis_draft_order_refused(self):
        from frappe.beeone.basis import make_on_basis

        order = self._order([_line(_item())], submit=False)
        with self.assertRaises(frappe.ValidationError):
            make_on_basis(ORDER, order.name, _entry(INVOICE)["method"], INVOICE)
