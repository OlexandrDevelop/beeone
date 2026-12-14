# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import importlib
from unittest.mock import patch

import frappe
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "BeeOne Settings"

TABS = [
    ("general", "Загальні"),
    ("inventory", "Номенклатура і склад"),
    ("pricing", "Ціни, знижки і ПДВ"),
    ("sales", "Продажі, закупівлі, виробництво, сервіс, CRM"),
    ("money", "Гроші і роздріб"),
    ("finance", "Зарплата, майно, фінанси, ПДВ, бюджетування"),
    ("limits", "Контролі та межі значень"),
]

# tab -> [(fieldname, fieldtype, default)] in the order of the spec
GENERAL = [
    ("use_multiple_organizations", 0), ("use_multi_currency", 0), ("use_contracts", 0),
    ("use_additional_attributes", 0), ("restrict_counterparty_access", 0), ("allow_posted_edit", 1),
]
INVENTORY = [
    ("use_item_variants", 0), ("use_batches", 0), ("use_multiple_uom", 1), ("use_bundles", 0),
    ("use_storage_bins", 0), ("use_serial_numbers", 0), ("use_order_scheme", 0), ("use_reservation", 1),
    ("auto_reserve", 0), ("allow_negative_stock", 0), ("use_commission_out", 0), ("use_commission_in", 0),
]
PRICING = [("use_discounts", 0), ("use_automatic_discounts", 0), ("use_discount_cards", 0)]
SALES = [
    ("plan_payment_in_orders", 0), ("use_work_orders", 0), ("use_time_tracking", 0), ("use_piecework", 0),
    ("use_production", 0), ("use_crm", 0), ("use_mailings", 0), ("use_segments", 0),
]
MONEY = [
    ("use_payment_requests", 0), ("use_acquiring", 0), ("use_advance_holders", 0),
    ("use_bank_exchange", 0), ("use_retail", 0),
]
FINANCE = [
    ("use_payroll", 0), ("use_fixed_assets", 0), ("use_cash_basis_reporting", 0),
    ("use_budgeting", 0), ("use_vat_accounting", 0),
]
LIMITS_CHECK = [("block_expired_batch_sale", 0)]
ALL_OPTIONS = GENERAL + INVENTORY + PRICING + SALES + MONEY + FINANCE + LIMITS_CHECK

LIMITS = {
    "rate_min_date": "2000-01-01",
    "rate_max_days_ahead": 1,
    "rate_deviation_percent": 50,
    "cash_settlement_limit": 50000,
    "dashboard_cache_minutes": 5,
    "credit_limit_control": "Заборона",
    "default_slot_minutes": 60,
    "production_default_days": 7,
}


class TestKom010SettingsStructure(BeeOneTestCase):
    """Structure, access and factory contracts for KOM-010: BeeOne Settings
    (docs/компанія/константи.md, tasks/компанія/KOM-010-константи.md)."""

    def _meta(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType 'BeeOne Settings' is missing")
        return frappe.get_meta(DOCTYPE)

    def _field(self, fieldname):
        field = self._meta().get_field(fieldname)
        self.assertIsNotNone(field, f"Field '{fieldname}' is missing in BeeOne Settings")
        return field

    def _settings(self):
        try:
            return importlib.import_module("beeone_app.company.settings")
        except ImportError as exc:
            self.fail(f"beeone_app.company.settings is missing: {exc}")

    def _factory(self):
        try:
            return importlib.import_module("beeone_app.tests.factories.company").make_beeone_settings
        except (ImportError, AttributeError) as exc:
            self.fail(f"make_beeone_settings factory is missing: {exc}")

    def _required_values(self):
        from beeone_app.tests.factories.company import make_currency

        return {"accounting_currency": make_currency().name, "accounting_start_date": "2026-01-01"}

    def _make(self, **values):
        base = self._required_values()
        base.update(values)
        return self._factory()(**base)

    # ---------------------------------------------------------------- structure

    def test_settings_is_single_doctype(self):
        meta = self._meta()
        self.assertEqual(meta.issingle, 1)
        self.assertEqual(meta.module, "Company")

    def test_tabs_and_labels(self):
        tabs = [f for f in self._meta().fields if f.fieldtype == "Tab Break"]
        self.assertEqual([t.label for t in tabs], [label for _, label in TABS])
        self.assertEqual([t.fieldname for t in tabs], [name for name, _ in TABS])

    def test_fields_order_within_tabs(self):
        """Порядок полів у вкладці — як у таблиці «Перелік»."""
        expected = {
            "general": [n for n, _ in GENERAL[:5]] + ["allow_posted_edit"],
            "inventory": [n for n, _ in INVENTORY],
            "pricing": [n for n, _ in PRICING],
            "sales": [n for n, _ in SALES],
            "money": [n for n, _ in MONEY],
            "finance": [n for n, _ in FINANCE],
        }
        current, actual = None, {}
        for f in self._meta().fields:
            if f.fieldtype == "Tab Break":
                current = f.fieldname
                actual[current] = []
            elif f.fieldtype not in ("Section Break", "Column Break") and current:
                actual[current].append(f.fieldname)
        for tab, names in expected.items():
            with self.subTest(tab=tab):
                if tab == "general":
                    self.assertEqual(actual[tab][:6], names)
                else:
                    # the options keep the order of the spec; the constants of the later tasks stand among them
                    self.assertEqual([n for n in actual[tab] if n in names], names)

    def test_general_fields_types(self):
        for fieldname, options in (
            ("accounting_currency", "Currency"),
            ("default_organization", "Organization"),
            ("default_department", "Business Unit"),
            ("default_warehouse", "Business Unit"),
        ):
            with self.subTest(fieldname=fieldname):
                field = self._field(fieldname)
                self.assertEqual(field.fieldtype, "Link")
                self.assertEqual(field.options, options)
        self.assertTrue(self._field("accounting_currency").reqd)
        date_field = self._field("accounting_start_date")
        self.assertEqual(date_field.fieldtype, "Date")
        self.assertTrue(date_field.reqd)
        for fieldname in ("default_organization", "default_department", "default_warehouse"):
            self.assertFalse(self._field(fieldname).reqd)

    def test_option_fields_are_checks(self):
        self.assertEqual(len(ALL_OPTIONS), 40)
        for fieldname, _ in ALL_OPTIONS:
            with self.subTest(fieldname=fieldname):
                self.assertEqual(self._field(fieldname).fieldtype, "Check")

    def test_option_defaults(self):
        self._meta()
        for fieldname, default in ALL_OPTIONS:
            with self.subTest(fieldname=fieldname):
                self.assertEqual(int(self._field(fieldname).default or 0), default)
        doc = frappe.new_doc(DOCTYPE)
        for fieldname in ("allow_posted_edit", "use_reservation", "use_multiple_uom"):
            self.assertEqual(int(doc.get(fieldname)), 1, fieldname)
        for fieldname in ("use_multi_currency", "auto_reserve", "allow_negative_stock", "use_vat_accounting"):
            self.assertEqual(int(doc.get(fieldname) or 0), 0, fieldname)

    def test_limits_defaults(self):
        for fieldname, value in LIMITS.items():
            with self.subTest(fieldname=fieldname):
                field = self._field(fieldname)
                self.assertTrue(field.reqd, f"{fieldname} must be mandatory")
                if isinstance(value, str):
                    self.assertEqual(str(field.default), value)
                else:
                    self.assertEqual(float(field.default), float(value))

    def test_numeric_field_precision(self):
        for fieldname, fieldtype in (("rate_deviation_percent", "Float"), ("cash_settlement_limit", "Currency")):
            with self.subTest(fieldname=fieldname):
                field = self._field(fieldname)
                self.assertEqual(field.fieldtype, fieldtype)
                self.assertEqual(str(field.precision), "2")
        for fieldname in ("rate_max_days_ahead", "dashboard_cache_minutes", "default_slot_minutes",
                          "production_default_days"):
            with self.subTest(fieldname=fieldname):
                self.assertEqual(self._field(fieldname).fieldtype, "Int")
        self.assertEqual(self._field("rate_min_date").fieldtype, "Date")

    def test_credit_limit_control_options(self):
        field = self._field("credit_limit_control")
        self.assertEqual(field.fieldtype, "Select")
        self.assertEqual([o for o in (field.options or "").split("\n") if o], ["Попередження", "Заборона"])

    def test_labels_are_ukrainian(self):
        for fieldname in ("use_multi_currency", "accounting_currency", "credit_limit_control", "use_crm"):
            with self.subTest(fieldname=fieldname):
                label = self._field(fieldname).label
                self.assertTrue(any("Ѐ" <= ch <= "ӿ" for ch in label), label)

    def test_foreign_link_fields(self):
        """Поля-посилання на інші підсистеми (додані KOM-107)."""
        for fieldname, target in (
            ("default_sales_price_type", "Price Type"), ("default_purchase_price_type", "Price Type"),
            ("default_vat_rate", "VAT Rate"), ("new_customer_order_state", "Customer Order State"),
            ("new_supplier_order_state", "Supplier Order State"),
            ("cash_flow_item_customer_receipts", "Cash Flow Item"), ("cash_flow_item_supplier_payments", "Cash Flow Item"),
            ("default_business_line", "Business Line"),
        ):
            with self.subTest(fieldname=fieldname):
                field = self._meta().get_field(fieldname)
                self.assertIsNotNone(field)
                self.assertEqual((field.fieldtype, field.options), ("Link", target))

    # ---------------------------------------------------------------- registry

    def test_sections_registry(self):
        settings = self._settings()
        sections = settings.SECTIONS
        self.assertEqual(list(sections), [name for name, _ in TABS])
        self.assertEqual(sections["general"][0], "use_multiple_organizations")
        self.assertEqual(sections["general"][-1], "default_warehouse")
        self.assertEqual(sections["general"][:6], [n for n, _ in GENERAL])
        options = [n for n, _ in INVENTORY]
        self.assertEqual([n for n in sections["inventory"] if n in options], options)
        self.assertEqual(sections["limits"][-1], "production_default_days")
        listed = [n for names in sections.values() for n in names]
        self.assertEqual(len(listed), len(set(listed)), "a field is in more than one tab")
        doctype_fields = [
            f.fieldname for f in self._meta().fields
            if f.fieldtype not in ("Tab Break", "Section Break", "Column Break")
            # the own Telegram bot of the FOP mode (T-2897) is kept by the page «Сповіщення», not by a constant
            and not f.fieldname.startswith("telegram_")
        ]
        self.assertCountEqual(listed, doctype_fields)

    # ---------------------------------------------------------------- access

    def test_get_setting_reads_value_and_caches(self):
        settings = self._settings()
        self._make(use_contracts=1)
        self.assertEqual(settings.get_setting("use_contracts"), 1)
        calls = []
        real_sql = frappe.db.sql

        def counting_sql(*args, **kwargs):
            calls.append(args[0] if args else None)
            return real_sql(*args, **kwargs)

        with patch.object(frappe.db, "sql", side_effect=counting_sql):
            self.assertEqual(settings.get_setting("use_contracts"), 1)
        self.assertEqual(calls, [], "second read must come from the cache without a DB query")

    def test_cache_cleared_on_update(self):
        settings = self._settings()
        self._make(use_contracts=1)
        self.assertTrue(settings.is_enabled("use_contracts"))
        self._make(use_contracts=0)
        self.assertFalse(settings.is_enabled("use_contracts"))

    def test_clear_settings_cache_forces_reread(self):
        settings = self._settings()
        self._make(use_crm=1)
        self.assertEqual(settings.get_setting("use_crm"), 1)
        frappe.db.set_single_value(DOCTYPE, "use_crm", 0)
        settings.clear_settings_cache()
        self.assertEqual(settings.get_setting("use_crm"), 0)

    # ---------------------------------------------------------------- permissions

    def test_permissions(self):
        self._make()
        with self.as_user(["Адміністратор"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read"))
            self.assertTrue(frappe.has_permission(DOCTYPE, "write"))
            doc = frappe.get_doc(DOCTYPE)
            doc.use_crm = 1  # «Розсилки» needs «CRM і маркетинг» (KOM-105)
            doc.use_mailings = 1
            doc.save()
            self.assertEqual(frappe.get_doc(DOCTYPE).use_mailings, 1)
        with self.as_user(["Керівник"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write"))
            doc = frappe.get_doc(DOCTYPE)
            doc.use_mailings = 0
            with self.assertRaises(frappe.PermissionError):
                doc.save()
        with self.as_user(["Менеджер з продажу"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write"))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE).check_permission("read")

    def test_permission_rows(self):
        rows = {p.role: p for p in self._meta().permissions}
        self.assertEqual(set(rows), {"Адміністратор", "Керівник"})
        self.assertTrue(rows["Адміністратор"].read and rows["Адміністратор"].write)
        self.assertTrue(rows["Керівник"].read)
        self.assertFalse(rows["Керівник"].write)

    def test_change_log_registered(self):
        from beeone_app.company import platform

        self.assertIn(DOCTYPE, platform.CHANGE_LOG)
        self.assertIn("Organization", platform.CHANGE_LOG)
        self.assertIn(DOCTYPE, frappe.get_hooks("beeone_change_log_doctypes") or [])

    def test_not_in_desk(self):
        from beeone_app.company import platform

        def names(items):
            return [i["doctype"] if isinstance(i, dict) else i for i in items]

        for section, items in platform.DESK.items():
            self.assertNotIn(DOCTYPE, names(items), section)

    # ---------------------------------------------------------------- factory

    def test_factory_make_beeone_settings(self):
        doc = self._make(use_crm=1)
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertEqual(doc.use_crm, 1)
        self.assertEqual(frappe.db.get_single_value(DOCTYPE, "use_crm"), 1)
        self.assertEqual(self._settings().get_setting("use_crm"), 1)
