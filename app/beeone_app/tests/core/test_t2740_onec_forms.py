"""T-2740 source contract: docs/компанія/друковані-форми-1с.md.

AC1 every registered form has its 1C template and every area it outputs exists in the template; every «(1С)» print
format calls a registered form and is the default of its document; AC2 the main documents render with the 1C texts.
"""

import glob
import json
import os
import re

import frappe

from beeone_app.onec_forms import build, forms, onec_form
from beeone_app.onec_forms.common import TEMPLATES, template
from beeone_app.tests.base import BeeOneTestCase

APP = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))


class TestOnecForms(BeeOneTestCase):
    def test_ac1_templates_and_print_formats(self):
        registered = forms()
        self.assertGreaterEqual(len(registered), 14)
        for form, (_fn, name, _page) in registered.items():
            with self.subTest(form=form):
                self.assertTrue(os.path.exists(os.path.join(TEMPLATES, name)), name)
                self.assertTrue(template(name).areas)
        for path in glob.glob(os.path.join(APP, "*", "print_format", "*_1c", "*_1c.json")):
            data = json.load(open(path))
            # one form, or a dispatch by the kind of the document: {"hire": "hire_p1_2008", ...}[doc.operation_kind] (T-3068)
            used = re.findall(r'(?:onec_form\(doc, |: )"([a-z][a-z0-9_]+)"', data["html"])
            with self.subTest(print_format=data["name"]):
                self.assertTrue(used, data["html"])
                for form in used:
                    self.assertIn(form, registered)
                self.assertEqual(frappe.get_meta(data["doc_type"]).default_print_format, data["name"])

    def _areas_exist(self, doc, form):
        name, parts, _page = build(doc, form)
        tpl = template(name)
        for part in parts:
            if isinstance(part, (tuple, list)):
                self.assertIn(part[0], tpl.areas, f"{form}: {part[0]}")

    def test_ac2_sales_shipment(self):
        from beeone_app.tests.factories.sales import make_sales_shipment

        doc = make_sales_shipment()
        self._areas_exist(doc, "sales_shipment")
        html = onec_form(doc, "sales_shipment")
        self.assertIn("Видаткова накладна №", html)
        self.assertIn("Всього найменувань", html)

    def test_ac2_cash_receipt(self):
        from beeone_app.tests.factories.money import make_cash_receipt

        doc = make_cash_receipt()
        self._areas_exist(doc, "cash_receipt")
        self.assertIn("Прибутковий касовий ордер", onec_form(doc, "cash_receipt"))

    def test_ac2_purchase_receipt(self):
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        doc = make_purchase_receipt()
        self._areas_exist(doc, "purchase_receipt")
        self.assertIn("накладна №", onec_form(doc, "purchase_receipt"))
