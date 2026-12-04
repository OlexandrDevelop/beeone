import frappe
from frappe.tests import IntegrationTestCase


class TestFnd002Stack(IntegrationTestCase):
    def test_tests_enabled(self):
        """Перевірка: frappe.conf.allow_tests істинне на тестовому сайті."""
        self.assertTrue(frappe.conf.allow_tests)

    def test_database_is_postgres(self):
        """Перевірка: frappe.db.db_type == 'postgres'."""
        self.assertEqual(frappe.db.db_type, "postgres")

    def test_beeone_core_present(self):
        """Перевірка: імпортуються frappe.beeone.registers і frappe.beeone.status."""
        import frappe.beeone.registers  # noqa: F401
        import frappe.beeone.status  # noqa: F401

        self.assertIsNotNone(frappe.beeone.registers)
        self.assertIsNotNone(frappe.beeone.status)
