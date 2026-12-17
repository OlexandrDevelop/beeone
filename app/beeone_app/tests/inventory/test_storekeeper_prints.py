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

    def test_frappe_print_format_carries_pdf_page_options_for_landscape_only(self):
        # T-2969: the server PDF reads orientation/margins from the .print-format rule, not from @page
        doc = make_sales_shipment()
        ttn = sp.storekeeper_print(doc, "ttn")
        rule = ".print-format{orientation:Landscape;page-size:A4;margin-top:0mm;margin-right:5mm;margin-bottom:0mm;margin-left:5mm}"
        self.assertIn(rule, ttn)
        # the browser reset comes after it, so printing from the browser keeps margins from @page
        self.assertLess(ttn.index(rule), ttn.index(".print-format{padding:0!important;margin:0!important"))
        self.assertNotIn("orientation:", sp.storekeeper_print(doc, "skladska"))
