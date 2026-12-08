# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2760: the invoice for payment keeps the goods in «Товари» (`inventory`) and the services in «Послуги» (`services`).

Source of truth: docs/продажі/рахунок-на-оплату.md («Табличні частини», «ТЧ «Послуги»», «Підсумки документа», «Рухи по
регістрах», «Введення на підставі», «Друковані форми»). Both tables are rows of Sales Invoice for Payment Item; a
service (or a work) is refused in «Товари» and a good in «Послуги»; the totals, VAT, prints, the register «Рахунки на
оплату» and the documents on the basis (order ↔ invoice table into table, shipment, act) read both tables; the patch
moves the services of the existing invoices without changing their rows, sums and movements.
"""

from unittest import mock

import frappe

from beeone_app.core import api
from beeone_app.tests.base import BeeOneTestCase

INVOICE = "Sales Invoice for Payment"
ROWS = "Sales Invoice for Payment Item"
REGISTER = "Invoices for Payment Register"


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    return make_item(**values)


def _line(item, qty=1, price=100, **extra):
    from beeone_app.tests.factories.sales import _order_line

    return {**_order_line(item, qty=qty, price=price), **extra}


def _invoice(goods=(), services=(), **values):
    from beeone_app.tests.factories.sales import make_invoice_for_payment

    return make_invoice_for_payment(inventory=list(goods), services=list(services), **values)


def _order(goods=(), services=(), **values):
    from beeone_app.tests.factories.sales import make_customer_order

    return make_customer_order(inventory=list(goods), services=list(services), **values)


def _register(invoice):
    return [
        (float(row.amount), row.direction)
        for row in frappe.get_all(REGISTER, filters={"invoice": invoice}, fields=["amount", "direction"])
    ]


class TestT2760InvoiceForPaymentServices(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.good = _item()
        self.service = _item(item_type="service")

    # ---------------------------------------------------------------- structure and choice

    def test_services_table_structure(self):
        meta = frappe.get_meta(INVOICE)
        services, goods = meta.get_field("services"), meta.get_field("inventory")
        self.assertEqual((services.fieldtype, services.options, services.label), ("Table", ROWS, "Services"))
        self.assertEqual((goods.options, goods.label), (ROWS, "Goods"))
        fields = [f.fieldname for f in meta.fields]
        self.assertEqual(fields.index("services"), fields.index("inventory") + 1)
        # the tab labels of the form are translated: «Товари», «Послуги»
        self.assertEqual((frappe._("Goods", lang="uk"), frappe._("Services", lang="uk")), ("Товари", "Послуги"))

    def test_rows_go_to_their_tables(self):
        invoice = _invoice([_line(self.good, qty=2)], [_line(self.service, price=50)])
        invoice.reload()
        self.assertEqual([r.item for r in invoice.inventory], [self.good.name])
        self.assertEqual([r.item for r in invoice.services], [self.service.name])
        self.assertEqual((invoice.services[0].parentfield, invoice.services[0].idx), ("services", 1))

    def test_service_refused_in_goods(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _invoice([_line(self.good), _line(self.service)])
        self.assertIn("є послугою", str(ctx.exception))

    def test_work_refused_in_goods_and_taken_by_services(self):
        work = _item(item_type="work")
        with self.assertRaises(frappe.ValidationError):
            _invoice([_line(work)])
        invoice = _invoice([], [_line(work)])
        self.assertEqual([r.item for r in invoice.services], [work.name])

    def test_good_refused_in_services(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            _invoice([_line(self.good)], [_line(self.good)])
        self.assertIn("не є послугою", str(ctx.exception))

    def test_choice_filters_by_item_type(self):
        from beeone_app.core.choice import choice_filters

        doc = {"doctype": INVOICE, "inventory": [], "services": []}
        self.assertEqual(choice_filters(doc, "inventory.item")["item_type"], ["in", ["stock", "bundle"]])
        self.assertEqual(choice_filters(doc, "services.item")["item_type"], ["in", ["service", "work"]])

    # ---------------------------------------------------------------- totals, VAT, form

    def test_totals_and_vat_count_both_tables(self):
        from beeone_app.tests.factories.products import make_vat_rate

        rate = make_vat_rate().name  # 20 %
        good, service = _item(vat_rate=rate), _item(item_type="service", vat_rate=rate)
        # the service: 1 × 50 − 10 % = 45, VAT 20 % = 9, total 54
        discounted = {"discount_percent": 10, "discount_amount": 5, "amount": 45, "vat_amount": 9, "total": 54}
        invoice = _invoice([_line(good, qty=2, price=100)], [_line(service, qty=1, price=50, **discounted)])
        goods_row, service_row = invoice.inventory[0], invoice.services[0]
        self.assertGreater(float(service_row.vat_amount), 0)
        self.assertAlmostEqual(invoice.document_amount, goods_row.total + service_row.total, places=2)
        self.assertAlmostEqual(invoice.vat_amount, goods_row.vat_amount + service_row.vat_amount, places=2)
        self.assertAlmostEqual(float(invoice.discount_amount), 5.0, places=2)
        self.assertAlmostEqual(float(invoice.document_amount), 240.0 + 54.0, places=2)

    def test_service_column_change_recounts(self):
        invoice = _invoice([_line(self.good)], [_line(self.service, qty=1, price=50)])
        row = invoice.services[0]
        row.qty = 3
        api.field_changed(invoice, "services.qty", row_name=row.name)
        self.assertAlmostEqual(float(row.amount), 150.0, places=2)
        self.assertAlmostEqual(
            float(invoice.document_amount), float(invoice.inventory[0].total) + float(row.total), places=2
        )

    def test_service_item_fills_row(self):
        invoice = _invoice([_line(self.good)])
        row = invoice.append("services", {"item": self.service.name, "qty": 0})
        api.field_changed(invoice, "services.item", row_name=row.name)
        self.assertEqual(row.uom, self.service.stock_uom)
        self.assertEqual(float(row.qty), 1.0)

    def test_header_changes_reach_services(self):
        """The handlers of the header (rate, discounts, prices) walk «Послуги» as well."""
        from beeone_app.sales.doctype.customer_order import customer_order_prices_form as order_form

        invoice = _invoice([_line(self.good)], [_line(self.service)])
        self.assertEqual([r.name for r in order_form._rows(invoice)], [invoice.inventory[0].name, invoice.services[0].name])

    def test_post_checks_name_the_list(self):
        from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_post_checks import _check_rows

        invoice = _invoice([_line(self.good)], [_line(self.service)])
        invoice.services[0].vat_rate = None
        errors = []
        _check_rows(invoice, errors)
        self.assertEqual(errors, ["Не заповнено колонку „Ставка ПДВ“ у рядку 1 списку „Послуги“"])
        invoice.set("inventory", [])
        invoice.set("services", [])
        errors = []
        _check_rows(invoice, errors)
        self.assertEqual(errors, ["Не заповнено списки „Товари“ і „Послуги“"])

    # ---------------------------------------------------------------- picker and scanner

    def test_picker_puts_each_item_into_its_table(self):
        from beeone_app.inventory import picker

        invoice = _invoice([_line(_item())])
        selected = [
            {"item": self.good.name, "qty": 2, "uom": self.good.stock_uom},
            {"item": self.service.name, "qty": 1, "uom": self.service.stock_uom},
        ]
        result = picker.transfer(invoice, selected)
        self.assertEqual(result["errors"], [])
        self.assertIn(self.good.name, [r.item for r in invoice.inventory])
        self.assertNotIn(self.service.name, [r.item for r in invoice.inventory])
        self.assertEqual([(r.item, r.idx) for r in invoice.services], [(self.service.name, 1)])
        invoice.save()

    # ---------------------------------------------------------------- register

    def test_register_takes_both_tables(self):
        invoice = _invoice([_line(self.good, qty=2, price=100)], [_line(self.service, qty=1, price=50)])
        invoice.submit()
        expected = float(invoice.inventory[0].total) + float(invoice.services[0].total)
        self.assertGreater(float(invoice.services[0].total), 0)
        self.assertEqual(_register(invoice.name), [(expected, "receipt")])

    # ---------------------------------------------------------------- basis

    def test_order_to_invoice_table_into_table(self):
        from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_basis import fill_from_order

        order = _order([_line(self.good, qty=2)], [_line(self.service, qty=3, price=40, content="Монтаж")])
        invoice = fill_from_order(frappe.new_doc(INVOICE), order.name)
        self.assertEqual([r.item for r in invoice.inventory], [self.good.name])
        self.assertEqual([(r.item, r.content) for r in invoice.services], [(self.service.name, "Монтаж")])
        self.assertAlmostEqual(invoice.document_amount, order.document_amount, places=2)
        # the form path (a dict of a form)
        form = {"doctype": INVOICE, "inventory": [], "services": []}
        fill_from_order(form, order.name)
        self.assertEqual(([r["item"] for r in form["inventory"]], [r["item"] for r in form["services"]]),
                         ([self.good.name], [self.service.name]))

    def test_invoice_to_order_table_into_table(self):
        from beeone_app.sales.doctype.customer_order.customer_order_from_basis import make_customer_order_from_invoice

        invoice = _invoice([_line(self.good, qty=2)], [_line(self.service, qty=3)])
        order = make_customer_order_from_invoice(invoice.name)
        self.assertEqual([r.item for r in order.inventory], [self.good.name])
        self.assertEqual([r.item for r in order.services], [self.service.name])
        self.assertAlmostEqual(order.document_amount, invoice.document_amount, places=2)

    def test_shipment_and_act_from_invoice(self):
        from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_basis as basis
        from beeone_app.sales.platform import BASIS

        invoice = _invoice([_line(self.good, qty=2)], [_line(self.service, qty=3, price=40, content="Монтаж")])
        invoice.submit()
        shipment = basis.make_sales_shipment(invoice.name)
        self.assertEqual([(r.item, float(r.qty)) for r in shipment.inventory], [(self.good.name, 2.0)])
        self.assertAlmostEqual(shipment.document_amount, invoice.inventory[0].total, places=2)
        act = basis.make_service_act(invoice.name)
        self.assertEqual(act.doctype, "Service Act")
        self.assertEqual(
            [(r.item, float(r.qty), r.content) for r in act.services], [(self.service.name, 3.0, "Монтаж")]
        )
        self.assertEqual((act.counterparty, act.contract), (invoice.counterparty, invoice.contract))
        self.assertAlmostEqual(act.document_amount, invoice.services[0].total, places=2)
        self.assertTrue(
            any(b["source"] == INVOICE and b["target"] == "Service Act" and b["method"].endswith(".make_service_act")
                for b in BASIS)
        )

    def test_act_from_invoice_without_services_refused(self):
        from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_basis as basis

        invoice = _invoice([_line(self.good)])
        invoice.submit()
        with self.assertRaises(frappe.ValidationError):
            basis.make_service_act(invoice.name)

    # ---------------------------------------------------------------- prints

    def test_prints_read_services(self):
        from beeone_app.onec_forms.sales import sales_invoice_parts

        invoice = _invoice([_line(self.good, qty=2, price=100)], [_line(self.service, qty=1, price=50)])
        with mock.patch("beeone_app.onec_forms.sales._invoice_order_parts", side_effect=lambda d, k, g, s: (g, s)):
            goods, services = sales_invoice_parts(invoice)
        self.assertEqual(([r.item for r in goods], [r.item for r in services]), ([self.good.name], [self.service.name]))
        for print_format in ("sales_invoice_for_payment_form", "sales_invoice_commercial_offer"):
            with self.subTest(print_format=print_format):
                html = frappe.get_print(INVOICE, invoice.name, print_format=print_format, doc=invoice)
                self.assertIn(self.good.item_name, html)
                self.assertIn(self.service.item_name, html)

    def test_qr_amount_includes_services(self):
        from beeone_app.sales.print_format.sales_invoice_for_payment_form.qr_invoice import build_nbu_qr

        invoice = _invoice([_line(self.good, qty=2, price=100)], [_line(self.service, qty=1, price=50)])
        frappe.db.set_value("Bank Account", invoice.bank_account, "iban", "UA213223130000026007233566001")
        expected = float(invoice.inventory[0].total) + float(invoice.services[0].total)
        self.assertIn(f"{invoice.currency}{expected:.2f}", build_nbu_qr(invoice).split("\n"))

    # ---------------------------------------------------------------- patch of the existing invoices

    def test_patch_moves_services_losslessly(self):
        from beeone_app.patches import t2760_invoice_for_payment_services as patch

        other, work = _item(), _item(item_type="work")
        invoice = _invoice(
            [_line(self.good, qty=2), _line(other, qty=1, price=30)],
            [_line(self.service, qty=3, price=40), _line(work, qty=1, price=70)],
        )
        invoice.submit()
        good_row, other_row = invoice.inventory
        service_row, work_row = invoice.services
        # before T-2760: good, service, other, work — all in «Товари»
        for idx, name in enumerate([good_row.name, service_row.name, other_row.name, work_row.name], start=1):
            frappe.db.sql(
                'UPDATE "tabSales Invoice for Payment Item" SET "parentfield" = %s, "idx" = %s WHERE "name" = %s',
                ("inventory", idx, name),
            )
        columns = '"name", "item", "qty", "price", "amount", "vat_amount", "total", "discount_amount", "content"'
        query = f'SELECT {columns} FROM "tabSales Invoice for Payment Item" WHERE "parent" = %s'
        before_rows = {r[0]: r[1:] for r in frappe.db.sql(query, invoice.name)}
        before_head = frappe.db.get_value(INVOICE, invoice.name, ["document_amount", "vat_amount", "modified"])
        before_register = _register(invoice.name)
        self.assertIn(invoice.name, patch._invoices())

        self.assertEqual(patch.move_services(invoice.name), 2)

        after = frappe.get_doc(INVOICE, invoice.name)
        self.assertEqual([(r.name, r.idx) for r in after.inventory], [(good_row.name, 1), (other_row.name, 2)])
        self.assertEqual([(r.name, r.idx) for r in after.services], [(service_row.name, 1), (work_row.name, 2)])
        self.assertEqual({r[0]: r[1:] for r in frappe.db.sql(query, invoice.name)}, before_rows)
        self.assertEqual(frappe.db.get_value(INVOICE, invoice.name, ["document_amount", "vat_amount", "modified"]), before_head)
        self.assertEqual(_register(invoice.name), before_register)
        # a repeated run changes nothing
        self.assertNotIn(invoice.name, patch._invoices())
        self.assertEqual(patch.move_services(invoice.name), 0)
