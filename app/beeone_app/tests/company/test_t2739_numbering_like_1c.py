"""T-2739 source contract: docs/компанія/нумерація.md («Призначення», «Алгоритм присвоєння номера», «Поле „Номер“»).

AC1 a new document gets the number «префікс бази + префікс організації + лічильник» of 11 characters, the id is the number
and the year; AC2 the number is unique within the kind and the year; AC3 the number of a named document is its id without
the year and the suffix; AC4 a document is presented «<номер> від <дата>» in links and «<вид> <номер> від <дата>» in reports.
"""

import re

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.core.numbering import number_from_name
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag


class TestNumberingLike1C(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_organization

        frappe.db.set_single_value("BeeOne Settings", "number_prefix", "В")
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        # a unique organization prefix: the counter of the kind and the prefix is the test's own
        self.prefix = "Т" + re.sub(r"[^A-ZА-ЯІЇЄҐ]", "", make_tag().upper())[:1] or "ТХ"
        self.org = make_organization(document_prefix=self.prefix).name
        frappe.db.delete("Numbering Setting", {"ref_doctype": "Customer Order"})

    def order(self, **values):
        from beeone_app.tests.factories.sales import make_customer_order

        return make_customer_order(organization=self.org, **values)

    def test_ac1_number_and_id(self):
        first, second = self.order(), self.order()
        head = "В" + self.prefix
        self.assertRegex(first.number, rf"^{head}\d+$")
        self.assertEqual(len(first.number), 11)
        self.assertEqual(int(second.number[len(head):]), int(first.number[len(head):]) + 1)
        self.assertEqual(first.name, f"{first.number}-26")

    def test_ac2_unique_within_kind_and_year(self):
        taken = self.order()
        with self.assertRaisesRegex(frappe.ValidationError, f"Документ з номером {taken.number} за 2026 рік уже є"):
            self.order(number=taken.number)
        other_year = self.order(number=taken.number, posting_date="2025-06-16")
        self.assertEqual((other_year.number, other_year.name), (taken.number, f"{taken.number}-25"))

    def test_ac2_a_taken_number_is_skipped(self):
        first = self.order()
        head = "В" + self.prefix
        manual = f"{head}{int(first.number[len(head):]) + 1:0{11 - len(head)}d}"
        self.order(number=manual)
        self.assertEqual(int(self.order().number[len(head):]), int(manual[len(head):]) + 1)

    def test_ac3_number_from_name(self):
        for name, number in (("УО000000004-26-2", "УО000000004"), ("УО000000004-26", "УО000000004"), ("6-25", "6"),
                             ("УОНо000000000005-26", "УОНо000000000005"), ("НЗ-26-00000001", "НЗ-26-00000001")):
            self.assertEqual(number_from_name(name), number)

    def test_ac4_presentation_in_links_and_reports(self):
        from frappe.beeone.presentation import document_title
        from frappe.desk.link_title import get_link_titles

        doc = self.order()
        self.assertEqual(get_link_titles("Customer Order", "number", {doc.name})[doc.name], f"{doc.number} від 15.06.2026")
        title = document_title("Customer Order", doc.name)
        self.assertTrue(title.endswith(f" {doc.number} від 15.06.2026"), title)
        self.assertNotIn(doc.name, title)
