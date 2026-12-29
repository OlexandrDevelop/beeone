"""Друковані форми робочого місця працівника складу (docs/склад/робоче-місце-працівника-складу.md): номер на друк і
«прописом» як у 1С, «Складська видаткова» і «ТТН 2026» з макетів 1С заповнюються з видаткової накладної."""

import frappe

from beeone_app.inventory import storekeeper_prints as sp
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.sales import make_sales_shipment


class TestStorekeeperPrints(BeeOneTestCase):
    def test_number_for_print_drops_the_organization_prefix_and_zeros(self):
        doc = frappe._dict(name="БМ000000320-26", organization=None)
        self.assertEqual(sp.number_for_print(doc), "БМ000000320")
        prefix = frappe.db.get_value("Organization", {}, ["name", "document_prefix"], as_dict=True)
        if prefix and prefix.document_prefix:
            doc = frappe._dict(name=f"{prefix.document_prefix}000000320-26", organization=prefix.name)
            self.assertEqual(sp.number_for_print(doc), "320")

    def test_numbers_in_words_as_1c(self):
        self.assertEqual(sp.number_in_words(123456.78), "сто двадцять три тисячі чотириста п'ятдесят шість 78")
        self.assertEqual(sp.number_in_words_whole(416), "чотириста шістнадцять")
        self.assertEqual(sp.number_in_words_whole(0), "нуль")

    def test_mass_in_words_keeps_the_kilograms(self):
        # Baumax 2026-12-17: 0,21 т друкувалось «нуль»
        self.assertEqual(sp.mass_in_words(0.21), "нуль цілих двісті десять тисячних")
        self.assertEqual(sp.mass_in_words(1.001), "одна ціла одна тисячна")
        self.assertEqual(sp.mass_in_words(2), "дві")
        self.assertEqual(sp.mass_in_words(0), "нуль")

    def test_both_forms_render_from_a_shipment(self):
        doc = make_sales_shipment()
        skladska = sp.render(doc, "skladska")
        self.assertIn("Складська видаткова №", skladska)
        # постачальник — організація документа (іншу може задати застосунок клієнта хуком print_options)
        self.assertIn(frappe.db.get_value("Organization", doc.organization, "title"), skladska)
        self.assertEqual(skladska.count("Відвантажив комірник"), 2)  # two copies a page
        ttn = sp.render(doc, "ttn")
        self.assertIn("ТОВАРНО-ТРАНСПОРТНА НАКЛАДНА", ttn)
        self.assertIn("індивідуальна", ttn)
        self.assertIn("Видаткова накладна №", ttn)
        self.assertIn("landscape", ttn.replace("297mm 210mm", "landscape"))

    def test_page_comes_from_the_page_rule_for_the_browser_and_the_pdf(self):
        from frappe.utils.pdf import read_options_from_html

        doc = make_sales_shipment()
        _html, options = read_options_from_html(sp.storekeeper_print(doc, "ttn"))
        self.assertEqual((options["page-size"], options["orientation"]), ("A4", "Landscape"))
        # the template of 1С has zero margins: a printer would cut the edge of the form
        self.assertEqual({options[f"margin-{side}"] for side in ("top", "right", "bottom", "left")}, {"5mm"})
        _html, options = read_options_from_html(sp.storekeeper_print(doc, "skladska"))
        self.assertEqual(options["orientation"], "Portrait")
