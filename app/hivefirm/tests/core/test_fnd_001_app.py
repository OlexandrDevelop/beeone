import frappe
from frappe.tests import IntegrationTestCase


EXPECTED_MODULES = [
    "HF Core",
    "Company",
    "Counterparties",
    "Products",
    "Pricing",
    "CRM",
    "Sales",
    "Purchases",
    "Inventory",
    "Manufacturing",
    "Services",
    "Retail",
    "Money",
    "Settlements",
    "Payroll",
    "Assets",
    "Finance",
    "Budgeting",
    "VAT",
    "Ledger",
    "Tax Reporting",
    "Administration",
]


class TestFnd001App(IntegrationTestCase):
    def test_app_installed(self):
        """Перевірка, що застосунок hivefirm встановлено на сайт."""
        self.assertIn("hivefirm", frappe.get_installed_apps())

    def test_all_modules_registered(self):
        """Перевірка, що для кожного з 22 модулів створено Module Def з app_name = 'hivefirm'."""
        registered = frappe.get_all(
            "Module Def",
            filters={"app_name": "hivefirm"},
            pluck="name",
        )
        for module in EXPECTED_MODULES:
            self.assertIn(
                module,
                registered,
                f"Module '{module}' not registered in Module Def for hivefirm",
            )
        self.assertEqual(len(registered), 22)

    def test_site_language_uk_not_fixed(self):
        """Перевірка: System Settings.language == 'uk' і beeone_language не зафіксовано в conf."""
        self.assertEqual(frappe.db.get_single_value("System Settings", "language"), "uk")
        self.assertFalse(frappe.conf.get("beeone_language"))

    def test_time_zone_kyiv(self):
        """Перевірка: System Settings.time_zone == 'Europe/Kyiv'."""
        self.assertEqual(frappe.db.get_single_value("System Settings", "time_zone"), "Europe/Kyiv")
