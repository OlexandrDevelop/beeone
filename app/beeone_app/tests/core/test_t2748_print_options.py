"""T-2748: hooks for the apps of a client — `print_options` (the organization, VAT, bank details and weight line of the
order, invoice, «Складська видаткова» and «ТТН 2026» print forms) and `beeone_form_modules` (form handlers of another
app run only on the sites with that app)."""

import os
import sys
from unittest.mock import patch

import frappe

from beeone_app.core import forms
from beeone_app.core.print_options import order_weight, print_lines, print_options
from beeone_app.inventory import storekeeper_prints as sp
from beeone_app.onec_forms import onec_form
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_bank_account, make_organization
from beeone_app.tests.factories.sales import make_customer_order, make_sales_shipment

HOOK_PATH = "beeone_app.tests.core.test_t2748_print_options.app_print_options"
_OPTIONS = {}


def app_print_options(doc, form):
    """The hook function of a test app: what the test put into _OPTIONS."""
    return dict(_OPTIONS) or None


def _jinja(form):
    path = frappe.get_app_path("beeone_app", "sales", "print_format", form, f"{form}.html")
    with open(path, encoding="utf-8") as f:
        return f.read()


class TestPrintOptions(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        _OPTIONS.clear()
        self.other = make_organization(legal_entity_kind="individual_entrepreneur", title="Підприємець Т2748",
            full_name="Фізична особа-підприємець Т2748", legal_address="с. Тестове, вул. Друку, 7")

    def _hooked(self):
        return patch("beeone_app.core.print_options._hooks", return_value=[HOOK_PATH])

    def test_without_the_hook_the_document_organization_vat_and_bank_are_printed(self):
        order = make_customer_order()
        options = print_options(order, "customer_order")
        self.assertEqual((options.organization, options.vat, options.bank, options.weight),
            (order.organization, True, True, False))

    def test_the_hook_changes_only_its_keys(self):
        order = make_customer_order()
        _OPTIONS.update(organization=self.other.name, vat=False, unknown=1)
        with self._hooked():
            options = print_options(order, "customer_order")
        self.assertEqual((options.organization, options.vat, options.bank), (self.other.name, False, True))
        self.assertNotIn("unknown", options)

    def test_1c_order_form_prints_the_hook_organization_without_vat_and_bank(self):
        order = make_customer_order()
        account = make_bank_account(organization=order.organization)
        frappe.db.set_value("Customer Order", order.name, "bank_account", account.name)
        order.reload()
        iban = frappe.db.get_value("Bank Account", account.name, "iban")
        own = onec_form(order, "customer_order")
        self.assertIn(iban, own)
        _OPTIONS.update(organization=self.other.name, vat=False, bank=False)
        with self._hooked():
            html = onec_form(order, "customer_order")
        self.assertIn("Фізична особа-підприємець Т2748", html)
        self.assertIn("с. Тестове, вул. Друку, 7", html)
        self.assertNotIn(iban, html)
        self.assertNotIn("ПДВ", html)

    def test_jinja_order_and_invoice_print_the_hook_organization_and_the_weight(self):
        order = make_customer_order()
        account = make_bank_account(organization=order.organization)
        frappe.db.set_value("Customer Order", order.name, "bank_account", account.name)
        order.reload()
        iban = frappe.db.get_value("Bank Account", account.name, "iban")
        for form in ("customer_order", "invoice_for_payment"):
            own = frappe.render_template(_jinja(form), {"doc": order})
            self.assertIn(iban, own, form)
            self.assertNotIn("Вага замовлення", own, form)
        _OPTIONS.update(organization=self.other.name, vat=False, bank=False, weight=True)
        with self._hooked():
            for form in ("customer_order", "invoice_for_payment"):
                html = frappe.render_template(_jinja(form), {"doc": order})
                self.assertIn("Фізична особа-підприємець Т2748", html, form)
                self.assertNotIn(iban, html, form)
                self.assertNotIn("ПДВ", html, form)
                self.assertIn(f"Вага замовлення: {order_weight(order)} кг", html, form)

    def test_order_weight_is_quantity_times_the_weight_of_the_unit(self):
        from beeone_app.tests.factories.products import make_uom

        order = make_customer_order()
        row = order.inventory[0]
        self.assertEqual(order_weight(order), 0)
        # the base unit: the net weight of the item
        frappe.db.set_value("Item", row.item, "weight", 2.5)
        self.assertEqual(order_weight(order), round(row.qty * 2.5, 3))
        # a packaging: its own weight, else the weight of the item × the factor
        bag = frappe.get_doc({"doctype": "Item UOM", "item": row.item, "uom": make_uom().name, "uom_name": "мішок",
            "conversion_factor": 30}).insert(ignore_permissions=True)
        packed = frappe._dict(item=row.item, qty=2, uom_doctype="Item UOM", uom=bag.name)
        self.assertEqual(order_weight({"inventory": [packed]}), 150)
        frappe.db.set_value("Item UOM", bag.name, "weight", 31)
        self.assertEqual(order_weight({"inventory": [packed]}), 62)

    def test_storekeeper_forms_print_the_document_or_the_hook_organization(self):
        doc = make_sales_shipment()
        title = frappe.db.get_value("Organization", doc.organization, "title")
        self.assertIn(title, sp.render(doc, "skladska"))
        doc.reflect_in_ledger = 0
        _OPTIONS.update(organization=self.other.name)
        with self._hooked():
            skladska = sp.render(doc, "skladska")
            ttn = sp.render(doc, "ttn")
        self.assertIn("Підприємець Т2748", skladska)
        self.assertIn("Фізична особа-підприємець Т2748", ttn)
        self.assertIn("код за ДРФО", ttn)
        head = dict(sp.ttn_parts(doc)[0][1])
        self.assertEqual((head["ОтпущеноНаСуммуПрописью"], head["СуммаНДС"]), ("", ""))

    def test_no_client_strings_in_the_storekeeper_prints(self):
        path = os.path.join(os.path.dirname(sp.__file__), "storekeeper_prints.py")
        with open(path, encoding="utf-8") as f:
            self.assertNotIn("Чорнобай", f.read())


class TestPrintedMarkup(BeeOneTestCase):
    """Print option `markup`: the goods are printed with the markup, «Знижка» = printed − document, «До оплати» =
    the document amount; the document does not change."""

    def setUp(self):
        super().setUp()
        _OPTIONS.clear()

    def _order(self):
        from beeone_app.tests.factories.products import make_item
        from beeone_app.tests.factories.sales import _order_line

        line = {**_order_line(make_item(), qty=2, price=12), "amount": 24, "vat_amount": 4, "total": 24}
        return make_customer_order(inventory=[line], amount_includes_vat=1)

    def test_print_lines(self):
        order = self._order()
        self.assertEqual([(l.price, l.amount) for l in print_lines(order).lines], [(12, 24)])
        printed = print_lines(order, 10)
        self.assertEqual([(l.price, l.amount) for l in printed.lines], [(13.2, 26.4)])
        self.assertEqual(printed.total, 26.4)
        self.assertEqual((order.inventory[0].price, order.inventory[0].amount, order.document_amount), (12, 24, 24))

    def test_1c_order_form(self):
        from beeone_app.onec_forms import build

        order = self._order()
        _OPTIONS.update(markup=10)
        with patch("beeone_app.core.print_options._hooks", return_value=[HOOK_PATH]):
            _template, parts, _page = build(order, "customer_order")
        rows = [p[1] for p in parts if isinstance(p, tuple) and p[0].startswith("Строка")]
        self.assertEqual([(round(r["Цена"], 2), r["Сумма"]) for r in rows], [(13.2, 26.4)])
        totals = [(p[1].get("НДС"), p[1].get("ВсегоНДС")) for p in parts if isinstance(p, tuple) and p[0] == "ИтогоНДС"]
        self.assertIn(("Знижка:", "2,40"), totals)
        self.assertIn(("До оплати:", "24,00"), totals)

    def test_jinja_order_and_invoice(self):
        order = self._order()
        _OPTIONS.update(markup=10)
        with patch("beeone_app.core.print_options._hooks", return_value=[HOOK_PATH]):
            html = frappe.render_template(_jinja("customer_order"), {"doc": order})
            invoice = frappe.render_template(_jinja("invoice_for_payment"), {"doc": order})
        for text in ("13.20", "26.40", "Знижка", "2.40", "До оплати"):
            self.assertIn(text, html)
        for text in ("13,20", "26,40", "Знижка", "2,40", "До оплати", "24,00"):
            self.assertIn(text, invoice)


class TestFormModulesHook(BeeOneTestCase):
    def test_handlers_of_an_app_run_only_on_a_site_with_the_app(self):
        registry = forms.FormHandlerRegistry()
        registry._initialized = True

        def own(doc, row=None):
            pass

        def other(doc, row=None):
            pass

        def installed(doc, row=None):
            pass

        registry.register_on_change("Customer Order", "inventory.item", own)
        registry._importing = "not_installed_app_t2748"
        registry.register_on_change("Customer Order", "inventory.item", other)
        registry.register_totals("Customer Order", other)
        registry._importing = "beeone_app"
        registry.register_on_change("Customer Order", "inventory.item", installed)
        registry._importing = None
        self.assertEqual(registry.get_on_change("Customer Order", "inventory.item"), [own, installed])
        self.assertEqual(registry.get_totals("Customer Order"), [])

    def test_modules_of_the_hook_are_imported_after_beeone_and_tagged(self):
        registry = forms.FormHandlerRegistry()
        registry._initialized = True
        module = "beeone_app.tests.core.t2748_form_module"
        sys.modules.pop(module, None)
        with patch("frappe.get_hooks", return_value=[module]), patch.object(forms, "registry", registry):
            registry.ensure_initialized()
        self.assertEqual(set(registry._app_of.values()), {"beeone_app"})
        self.assertTrue(registry.get_on_change("Customer Order", "inventory.qty"))
