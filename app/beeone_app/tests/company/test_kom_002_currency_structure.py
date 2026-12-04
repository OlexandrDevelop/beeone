"""Structural and permission contract for the HiveFirm Currency extension.

These checks intentionally cover only the structure assigned to KOM-002.
"""

from contextlib import contextmanager
from uuid import uuid4

import frappe
from beeone_app.tests.base import desk_names
from frappe.tests.utils import FrappeTestCase

class TestKOM002CurrencyStructure(FrappeTestCase):
    field_types = {
        "numeric_code": "Data",
        "title": "Data",
        "symbol": "Data",
        "rate_method": "Select",
        "rate_base_currency": "Link",
        "rate_markup": "Float",
        "fraction_digits": "Int",
        "words_main_forms": "Data",
        "words_main_gender": "Select",
        "words_fraction_forms": "Data",
        "words_fraction_gender": "Select",
        "comment": "Text",
        "deletion_mark": "Check",
    }

    def test_custom_fields_exist(self):
        meta = frappe.get_meta("Currency")
        for fieldname, fieldtype in self.field_types.items():
            with self.subTest(fieldname=fieldname):
                field = meta.get_field(fieldname)
                self.assertIsNotNone(field, f"Currency is missing {fieldname}")
                self.assertEqual(field.fieldtype, fieldtype)
        self.assertEqual(meta.get_field("rate_base_currency").options, "Currency")

    def test_required_flags(self):
        meta = frappe.get_meta("Currency")
        required = {
            "numeric_code",
            "title",
            "rate_method",
            "fraction_digits",
            "words_main_forms",
            "words_main_gender",
            "words_fraction_forms",
            "words_fraction_gender",
        }
        optional = {"symbol", "comment"}
        for fieldname in required:
            with self.subTest(fieldname=fieldname):
                self.assertEqual(meta.get_field(fieldname).reqd, 1)
        for fieldname in optional:
            with self.subTest(fieldname=fieldname):
                self.assertEqual(meta.get_field(fieldname).reqd, 0)

    def test_rate_method_options(self):
        field = frappe.get_meta("Currency").get_field("rate_method")
        self.assertEqual(field.options, "manual\nnbu_download\ncalculated")
        self.assertEqual(field.default, "manual")

    def test_gender_options(self):
        meta = frappe.get_meta("Currency")
        expected = "masculine\nfeminine\nneuter"
        self.assertEqual(meta.get_field("words_main_gender").options, expected)
        self.assertEqual(meta.get_field("words_fraction_gender").options, expected)

    def test_defaults(self):
        currency = self._make_currency()
        self.assertEqual(currency.fraction_digits, 2)
        self.assertEqual(currency.rate_markup, 0)
        self.assertEqual(currency.deletion_mark, 0)

    def test_base_currency_depends_on(self):
        meta = frappe.get_meta("Currency")
        condition = "eval:doc.rate_method=='calculated'"
        self.assertEqual(meta.get_field("rate_base_currency").depends_on, condition)
        self.assertEqual(meta.get_field("rate_base_currency").mandatory_depends_on, condition)
        self.assertEqual(meta.get_field("rate_markup").depends_on, condition)
        self.assertFalse(meta.get_field("rate_markup").mandatory_depends_on)

    def _make_user(self, role):
        email = f"kom002-{uuid4().hex}@example.test"
        user = frappe.get_doc(
            {
                "doctype": "User",
                "email": email,
                "first_name": "KOM-002 Test",
                "last_name": "Test",
                "enabled": 1,
                "roles": [{"role": role}],
            }
        )
        user.insert(ignore_permissions=True)
        return email

    def _make_currency(self, *args, **kwargs):
        from beeone_app.tests.factories.company import make_currency

        return make_currency(*args, **kwargs)

    @contextmanager
    def _as_user(self, user):
        previous_user = frappe.session.user
        frappe.set_user(user)
        try:
            yield
        finally:
            frappe.set_user(previous_user)

    def test_permissions_read_all(self):
        currency = self._make_currency()
        cashier = self._make_user("Касир")
        with self._as_user(cashier):
            names = frappe.get_list(
                "Currency", filters={"name": currency.name}, pluck="name"
            )
        self.assertEqual(names, [currency.name])

    def test_permissions_write_accountant(self):
        accountant = self._make_user("Бухгалтер")
        cashier = self._make_user("Касир")
        with self._as_user(accountant):
            currency = self._make_currency()
            self.assertTrue(frappe.db.exists("Currency", currency.name))
        with self._as_user(cashier):
            with self.assertRaises(PermissionError):
                self._make_currency()

    def test_words_fields_admin_only(self):
        currency = self._make_currency()
        accountant = self._make_user("Бухгалтер")
        with self._as_user(accountant):
            doc = frappe.get_doc("Currency", currency.name)
            doc.words_main_forms = "одиниця, одиниці, одиниць (зміна)"
            with self.assertRaises(PermissionError):
                doc.save()
        with self._as_user("Administrator"):
            doc = frappe.get_doc("Currency", currency.name)
            doc.words_main_forms = "одна, дві, багато"
            doc.save()
        self.assertEqual(
            frappe.db.get_value("Currency", currency.name, "words_main_forms"),
            "одна, дві, багато",
        )

    def test_deletion_mark_admin_only(self):
        currency = self._make_currency()
        accountant = self._make_user("Бухгалтер")
        with self._as_user(accountant):
            doc = frappe.get_doc("Currency", currency.name)
            doc.deletion_mark = 1
            with self.assertRaises(PermissionError):
                doc.save()
        with self._as_user("Administrator"):
            doc = frappe.get_doc("Currency", currency.name)
            doc.deletion_mark = 1
            doc.save()
        self.assertEqual(frappe.db.get_value("Currency", currency.name, "deletion_mark"), 1)

    def test_name_equals_code(self):
        currency = self._make_currency("USD")
        self.assertEqual(currency.name, "USD")
        self.assertEqual(currency.currency_name, "USD")
        self.assertEqual(
            frappe.get_list(
                "Currency", filters={"numeric_code": currency.numeric_code}, pluck="name"
            ),
            ["USD"],
        )

    def test_link_title_shown(self):
        meta = frappe.get_meta("Currency")
        self.assertEqual(meta.title_field, "title")
        self.assertTrue(meta.show_title_field_in_link)
        self.assertIn("numeric_code", (meta.search_fields or "").split(","))

    def test_desk_registration(self):
        from beeone_app.company.platform import DESK

        self.assertIn("Currency", desk_names(DESK["company"]))

    def test_factory_make_currency_unique(self):
        first = self._make_currency()
        second = self._make_currency()
        self.assertNotEqual(first.name, second.name)
        self.assertNotEqual(first.numeric_code, second.numeric_code)
        self.assertNotEqual(first.title, second.title)
