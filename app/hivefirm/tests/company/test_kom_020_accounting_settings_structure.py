# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib

import frappe
from hivefirm.tests.base import HiveFirmTestCase

PAGE = "accounting-settings"
PAGE_MODULE = "hivefirm.company.page.accounting_settings.accounting_settings"
SETTINGS = "HiveFirm Settings"

# section label -> [(fieldname, kind)] in the order of the "Перелік" table of docs/компанія/константи.md
EXPECTED = [
    ("Загальні", [
        ("use_multiple_organizations", "check"), ("use_multi_currency", "check"), ("use_contracts", "check"),
        ("use_additional_attributes", "check"), ("restrict_counterparty_access", "check"),
        ("allow_posted_edit", "check"), ("accounting_currency", "link"), ("accounting_start_date", "date"),
        ("default_organization", "link"), ("default_department", "link"), ("default_warehouse", "link"),
    ]),
    ("Номенклатура і склад", [
        ("use_item_variants", "check"), ("use_batches", "check"), ("use_multiple_uom", "check"),
        ("use_bundles", "check"), ("use_storage_bins", "check"), ("use_serial_numbers", "check"),
        ("use_order_scheme", "check"), ("use_reservation", "check"), ("auto_reserve", "check"),
        ("allow_negative_stock", "check"), ("use_commission_out", "check"), ("use_commission_in", "check"),
    ]),
    ("Ціни, знижки і ПДВ", [
        ("use_discounts", "check"), ("use_automatic_discounts", "check"), ("use_discount_cards", "check"),
        ("default_sales_price_type", "link"), ("default_purchase_price_type", "link"),
        ("default_vat_rate", "link"),
    ]),
    ("Продажі, закупівлі, виробництво, сервіс, CRM", [
        ("plan_payment_in_orders", "check"), ("use_work_orders", "check"), ("use_time_tracking", "check"),
        ("use_piecework", "check"), ("use_production", "check"), ("use_crm", "check"),
        ("use_mailings", "check"), ("use_segments", "check"), ("new_customer_order_state", "link"),
        ("new_supplier_order_state", "link"),
    ]),
    ("Гроші і роздріб", [
        ("use_payment_requests", "check"), ("use_acquiring", "check"), ("use_advance_holders", "check"),
        ("use_bank_exchange", "check"), ("use_retail", "check"),
        ("cash_flow_item_customer_receipts", "link"), ("cash_flow_item_supplier_payments", "link"),
    ]),
    ("Зарплата, майно, фінанси, ПДВ, бюджетування", [
        ("use_payroll", "check"), ("use_fixed_assets", "check"), ("use_cash_basis_reporting", "check"),
        ("use_budgeting", "check"), ("use_vat_accounting", "check"), ("default_business_line", "link"),
    ]),
    ("Контролі та межі значень", [
        ("rate_min_date", "date"), ("rate_max_days_ahead", "int"), ("rate_deviation_percent", "float"),
        ("cash_settlement_limit", "currency"), ("dashboard_cache_minutes", "int"),
        ("credit_limit_control", "select"), ("block_expired_batch_sale", "check"),
        ("default_slot_minutes", "int"), ("production_default_days", "int"),
    ]),
]
COUNTS = [11, 12, 6, 10, 7, 6, 9]

# links to other subsystems: the DocType fields appear only with KOM-107
FOREIGN_LINKS = {
    "default_sales_price_type", "default_purchase_price_type", "default_vat_rate",
    "new_customer_order_state", "new_supplier_order_state", "cash_flow_item_customer_receipts",
    "cash_flow_item_supplier_payments", "default_business_line",
}
ALL_IDS = [name for _, items in EXPECTED for name, _ in items]


class TestKom020AccountingSettingsStructure(HiveFirmTestCase):
    """Structure and access contracts for KOM-020: page «Налаштування обліку»
    (docs/компанія/налаштування-обліку.md, tasks/компанія/KOM-020-налаштування-обліку.md)."""

    def _module(self):
        try:
            return importlib.import_module(PAGE_MODULE)
        except ImportError as exc:
            self.fail(f"{PAGE_MODULE} is missing: {exc}")

    def _layout(self):
        layout = self._module().get_layout()
        self.assertIsInstance(layout, dict)
        return layout

    def _sections(self):
        sections = self._layout().get("sections")
        self.assertTrue(sections, "get_layout() must return 'sections'")
        return sections

    def _elements(self):
        return {e["fieldname"]: e for s in self._sections() for e in s["elements"]}

    def _page(self):
        self.assertTrue(frappe.db.exists("Page", PAGE), "Page 'accounting-settings' is missing")
        return frappe.get_doc("Page", PAGE)

    def test_ids_list_is_61(self):
        self.assertEqual(len(ALL_IDS), 61)
        self.assertEqual(len(set(ALL_IDS)), 61)
        self.assertEqual([len(items) for _, items in EXPECTED], COUNTS)

    def test_page_exists_and_titled(self):
        page = self._page()
        self.assertEqual(page.title, "Налаштування обліку")
        self.assertEqual(page.module, "Company")

    def test_page_roles(self):
        roles = {r.role for r in self._page().roles}
        self.assertIn("Адміністратор", roles)
        self.assertIn("Керівник", roles)
        self.assertNotIn("Менеджер з продажу", roles)

    def test_non_permitted_role_cannot_open(self):
        module = self._module()
        with self.as_user(["Менеджер з продажу"]):
            with self.assertRaises(frappe.PermissionError):
                module.get_layout()

    def test_permitted_roles_can_open(self):
        module = self._module()
        for role in ("Адміністратор", "Керівник"):
            with self.subTest(role=role):
                with self.as_user([role]):
                    self.assertEqual(len(module.get_layout()["sections"]), 7)
        self.assertEqual(len(module.get_layout()["sections"]), 7)  # Administrator

    def test_sections_in_order(self):
        self.assertEqual([s["label"] for s in self._sections()], [label for label, _ in EXPECTED])

    def test_elements_count_per_section(self):
        sections = self._sections()
        self.assertEqual([len(s["elements"]) for s in sections], COUNTS)
        self.assertEqual(sum(len(s["elements"]) for s in sections), 61)

    def test_element_ids_match_constants(self):
        elements = [e["fieldname"] for s in self._sections() for e in s["elements"]]
        self.assertEqual(len(elements), len(set(elements)))
        self.assertEqual(set(elements), set(ALL_IDS))
        meta = frappe.get_meta(SETTINGS)
        for fieldname in ALL_IDS:
            if fieldname in FOREIGN_LINKS:
                self.assertEqual(self._elements()[fieldname]["kind"], "link", fieldname)
            else:
                with self.subTest(fieldname=fieldname):
                    self.assertTrue(meta.has_field(fieldname), f"{fieldname} is missing in {SETTINGS}")

    def test_elements_follow_table_order(self):
        sections = self._sections()
        for section, (label, items) in zip(sections, EXPECTED):
            with self.subTest(section=label):
                self.assertEqual([e["fieldname"] for e in section["elements"]], [n for n, _ in items])
        self.assertEqual(sections[0]["elements"][0]["fieldname"], "use_multiple_organizations")
        self.assertEqual(sections[0]["elements"][-1]["fieldname"], "default_warehouse")
        self.assertEqual(sections[6]["elements"][0]["fieldname"], "rate_min_date")

    def test_element_kinds(self):
        elements = self._elements()
        for fieldname, kind in (
            ("use_batches", "check"), ("accounting_currency", "link"), ("accounting_start_date", "date"),
            ("rate_max_days_ahead", "int"), ("rate_deviation_percent", "float"),
            ("cash_settlement_limit", "currency"), ("credit_limit_control", "select"),
        ):
            with self.subTest(fieldname=fieldname):
                self.assertEqual(elements[fieldname]["kind"], kind)
        for label, items in EXPECTED:
            for fieldname, kind in items:
                with self.subTest(fieldname=fieldname):
                    self.assertEqual(elements[fieldname]["kind"], kind)

    def test_labels_are_ukrainian_names(self):
        elements = self._elements()
        self.assertEqual(elements["use_multiple_organizations"]["label"], "Облік за кількома організаціями")
        self.assertEqual(
            elements["allow_negative_stock"]["label"], "Дозволяти проведення з від'ємними залишками запасів"
        )

    def test_buttons_and_search(self):
        layout = self._layout()
        self.assertEqual(layout.get("buttons"), ["Зберегти", "Скасувати зміни", "Закрити"])
        self.assertTrue(layout.get("search"), "get_layout() must contain the search element")

    def test_desk_entry(self):
        from hivefirm.company import platform

        items = platform.DESK["Компанія"]
        self.assertIn(PAGE, items)
        self.assertNotIn(SETTINGS, items)
        for item in items:
            if isinstance(item, dict):
                self.assertNotEqual(item.get("doctype"), SETTINGS)
        self.assertIn("Currency", items)  # existing entries are kept

    def test_layout_has_no_write_side_effects(self):
        module = self._module()
        before = frappe.db.count("Version", {"ref_doctype": SETTINGS})
        module.get_layout()
        with self.as_user(["Керівник"]):
            module.get_layout()
        self.assertEqual(frappe.db.count("Version", {"ref_doctype": SETTINGS}), before)
