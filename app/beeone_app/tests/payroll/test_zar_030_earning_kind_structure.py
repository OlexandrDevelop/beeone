# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Structural and contract tests for Earning Deduction Kind catalog (ZAR-030).

Acceptance criteria:
- AC1: Реалізовано об'єкти ZAR-030 відповідно до специфікації
       tasks/зарплата/ZAR-030-види-нарахувань-структура.md та
       docs/зарплата/види-нарахувань-і-утримань.md.
- AC2: Усі тести test_zar_030_earning_kind_structure.py проходять (кожен ≤ 20 с).
- AC3: Незалежне рев'ю та повний dev/test-all.sh успішні на PostgreSQL;
       відкритих блокувальних зауважень немає.
"""

import csv
import importlib
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.finance import make_income_expense_item

DOCTYPE = "Earning Deduction Kind"
RATE_DOCTYPE = "Earning Deduction Rate"
BASE_DOCTYPE = "Earning Deduction Base"


def _meta(doctype_name: str = DOCTYPE):
    return frappe.get_meta(doctype_name)


class TestZar030EarningKindStructure(HiveFirmTestCase):
    """Specification and contract tests for DocType Earning Deduction Kind structure (ZAR-030)."""

    def setUp(self):
        super().setUp()
        for name in (DOCTYPE, RATE_DOCTYPE, BASE_DOCTYPE):
            self.assertTrue(frappe.db.exists("DocType", name), f"DocType {name} відсутній")

    def test_doctype_fields(self):
        """Header and child table fields exist with expected types, lengths, and options."""
        header_fields = {field.fieldname: field for field in _meta(DOCTYPE).fields}

        expected_header = {
            "code": ("Data", 20),
            "title": ("Data", 100),
            "earning_class": ("Select", None),
            "calc_method": ("Select", None),
            "is_taxable": ("Check", None),
            "in_ssc_base": ("Check", None),
            "tax": ("Link", None),
            "income_expense_item": ("Link", None),
            "payee": ("Link", None),
            "calc_order": ("Int", None),
            "comment": ("Text", None),
            "is_predefined": ("Check", None),
            "deletion_mark": ("Check", None),
            "rates": ("Table", None),
            "base_kinds": ("Table", None),
        }

        for fieldname, (fieldtype, length) in expected_header.items():
            self.assertIn(fieldname, header_fields, f"Field '{fieldname}' missing in {DOCTYPE}")
            field = header_fields[fieldname]
            self.assertEqual(field.fieldtype, fieldtype, f"Field '{fieldname}' has wrong type")
            if length is not None:
                self.assertEqual(int(field.length), length, f"Field '{fieldname}' length mismatch")

        self.assertEqual(header_fields["rates"].options, RATE_DOCTYPE)
        self.assertEqual(header_fields["base_kinds"].options, BASE_DOCTYPE)
        self.assertEqual(int(header_fields["rates"].permlevel or 0), 1, "rates table must have permlevel 1")

        # Child table: Earning Deduction Rate
        rate_fields = {field.fieldname: field for field in _meta(RATE_DOCTYPE).fields}
        expected_rate = {
            "valid_from": "Date",
            "rate_percent": "Float",
            "min_base": "Currency",
            "max_base": "Currency",
        }
        for fieldname, fieldtype in expected_rate.items():
            self.assertIn(fieldname, rate_fields, f"Field '{fieldname}' missing in {RATE_DOCTYPE}")
            self.assertEqual(rate_fields[fieldname].fieldtype, fieldtype, f"Field '{fieldname}' wrong type in {RATE_DOCTYPE}")

        self.assertEqual(int(rate_fields["rate_percent"].precision or 4), 4, "rate_percent precision must be 4")
        self.assertEqual(int(rate_fields["min_base"].precision or 2), 2, "min_base precision must be 2")
        self.assertEqual(int(rate_fields["max_base"].precision or 2), 2, "max_base precision must be 2")

        # Child table: Earning Deduction Base
        base_fields = {field.fieldname: field for field in _meta(BASE_DOCTYPE).fields}
        self.assertIn("base_kind", base_fields, f"Field 'base_kind' missing in {BASE_DOCTYPE}")
        self.assertEqual(base_fields["base_kind"].fieldtype, "Link")
        self.assertEqual(base_fields["base_kind"].options, DOCTYPE)

    def test_required_fields(self):
        """Header requires code, title, earning_class, calc_method, calc_order; child tables have required columns."""
        header_fields = {field.fieldname: field for field in _meta(DOCTYPE).fields}
        self.assertTrue(header_fields["code"].reqd, "code must be required")
        self.assertTrue(header_fields["title"].reqd, "title must be required")
        self.assertTrue(header_fields["earning_class"].reqd, "earning_class must be required")
        self.assertTrue(header_fields["calc_method"].reqd, "calc_method must be required")
        self.assertTrue(header_fields["calc_order"].reqd, "calc_order must be required")

        rate_fields = {field.fieldname: field for field in _meta(RATE_DOCTYPE).fields}
        self.assertTrue(rate_fields["valid_from"].reqd, "valid_from must be required in Earning Deduction Rate")

        base_fields = {field.fieldname: field for field in _meta(BASE_DOCTYPE).fields}
        self.assertTrue(base_fields["base_kind"].reqd, "base_kind must be required in Earning Deduction Base")

        # Negative runtime validations: missing required fields fail on insert
        valid_payload = {
            "doctype": DOCTYPE,
            "code": f"test_{make_tag().lower()}",
            "title": f"Вид {make_tag()}",
            "earning_class": "accrual",
            "calc_method": "fixed",
            "calc_order": 10,
        }

        for req_field in ("code", "title", "earning_class", "calc_method", "calc_order"):
            with self.subTest(missing_field=req_field):
                invalid_payload = dict(valid_payload)
                del invalid_payload[req_field]
                with self.assertRaises((frappe.MandatoryError, frappe.ValidationError)):
                    frappe.get_doc(invalid_payload).insert()

    def test_rates_table_columns(self):
        """Child table Earning Deduction Rate has 4 columns and valid_from is required."""
        rate_meta = _meta(RATE_DOCTYPE)
        self.assertTrue(rate_meta.istable, f"{RATE_DOCTYPE} must have istable=1")
        fieldnames = {f.fieldname for f in rate_meta.fields if not f.fieldname.startswith("_")}
        for col in ("valid_from", "rate_percent", "min_base", "max_base"):
            self.assertIn(col, fieldnames, f"Column '{col}' must be present in {RATE_DOCTYPE}")

        # Negative check: saving row in rates without valid_from fails
        with self.assertRaises((frappe.MandatoryError, frappe.ValidationError)):
            frappe.get_doc({
                "doctype": DOCTYPE,
                "code": f"k_{make_tag().lower()}",
                "title": f"Вид {make_tag()}",
                "earning_class": "accrual",
                "calc_method": "fixed",
                "calc_order": 10,
                "rates": [{"rate_percent": 10.0}],
            }).insert()

    def test_base_kinds_table(self):
        """Child table Earning Deduction Base links to Earning Deduction Kind and is required."""
        base_meta = _meta(BASE_DOCTYPE)
        self.assertTrue(base_meta.istable, f"{BASE_DOCTYPE} must have istable=1")
        field = base_meta.get_field("base_kind")
        self.assertIsNotNone(field, f"Field 'base_kind' not found in {BASE_DOCTYPE}")
        self.assertEqual(field.fieldtype, "Link")
        self.assertEqual(field.options, DOCTYPE)
        self.assertTrue(field.reqd)

        # Negative check: saving row in base_kinds without base_kind fails
        with self.assertRaises((frappe.MandatoryError, frappe.ValidationError)):
            frappe.get_doc({
                "doctype": DOCTYPE,
                "code": f"k_{make_tag().lower()}",
                "title": f"Вид {make_tag()}",
                "earning_class": "accrual",
                "calc_method": "percent_of_base",
                "calc_order": 20,
                "base_kinds": [{}],
            }).insert()

    def test_links(self):
        """tax links to Tax Kind, income_expense_item links to Income Expense Item, payee links to Counterparty."""
        header_fields = {field.fieldname: field for field in _meta(DOCTYPE).fields}

        self.assertEqual(header_fields["tax"].fieldtype, "Link")
        self.assertEqual(header_fields["tax"].options, "Tax Kind")

        self.assertEqual(header_fields["income_expense_item"].fieldtype, "Link")
        self.assertEqual(header_fields["income_expense_item"].options, "Income Expense Item")

        self.assertEqual(header_fields["payee"].fieldtype, "Link")
        self.assertEqual(header_fields["payee"].options, "Counterparty")

    def test_class_default_accrual(self):
        """earning_class default is accrual, and options include accrual, deduction, employer_contribution."""
        field = _meta(DOCTYPE).get_field("earning_class")
        self.assertEqual(field.default, "accrual")
        options = [opt.strip() for opt in (field.options or "").splitlines() if opt.strip()]
        for expected_opt in ("accrual", "deduction", "employer_contribution"):
            self.assertIn(expected_opt, options, f"Option '{expected_opt}' missing from earning_class")

        # Document instantiated without explicit earning_class defaults to accrual
        doc = frappe.new_doc(DOCTYPE)
        self.assertEqual(doc.earning_class, "accrual")

    def test_calc_method_options(self):
        """calc_method options contain all 10 calculation methods from documentation."""
        field = _meta(DOCTYPE).get_field("calc_method")
        options = [opt.strip() for opt in (field.options or "").splitlines() if opt.strip()]
        expected_methods = [
            "fixed",
            "salary",
            "hourly",
            "piecework",
            "sales_percent",
            "percent_of_base",
            "manual",
            "pit",
            "military_levy",
            "ssc",
        ]
        for method in expected_methods:
            self.assertIn(method, options, f"Calculation method '{method}' missing from calc_method")

    def test_title_field_and_search(self):
        """title_field is 'title'; search_fields include code and title."""
        meta = _meta(DOCTYPE)
        self.assertEqual(meta.title_field, "title")
        search_fields = [f.strip() for f in (meta.search_fields or "").split(",") if f.strip()]
        self.assertIn("code", search_fields, "code must be in search_fields")
        self.assertIn("title", search_fields, "title must be in search_fields")

    def test_catalog_inheritance_and_properties(self):
        """Earning Deduction Kind inherits from HiveFirmCatalog, not tree, not submittable."""
        meta = _meta(DOCTYPE)
        self.assertEqual(meta.module, "Payroll")
        self.assertFalse(meta.istable, f"{DOCTYPE} must not be a child table")
        self.assertFalse(meta.is_tree, f"{DOCTYPE} must not be a tree")
        self.assertFalse(meta.is_submittable, f"{DOCTYPE} must not be submittable")

        # Controller class inheritance
        controller_module = importlib.import_module(
            "beeone_app.payroll.doctype.earning_deduction_kind.earning_deduction_kind"
        )
        controller_cls = getattr(controller_module, "EarningDeductionKind")
        from beeone_app.core.catalog import HiveFirmCatalog
        self.assertTrue(
            issubclass(controller_cls, HiveFirmCatalog),
            "EarningDeductionKind must inherit from HiveFirmCatalog",
        )

        self.assertTrue(_meta(RATE_DOCTYPE).istable, f"{RATE_DOCTYPE} must have istable=1")
        self.assertTrue(_meta(BASE_DOCTYPE).istable, f"{BASE_DOCTYPE} must have istable=1")

    def test_child_tables_persistence(self):
        """Child tables rates and base_kinds persist correctly on insert and reload."""
        tag = make_tag().lower()
        base_kind = frappe.get_doc({
            "doctype": DOCTYPE,
            "code": f"b_{tag}",
            "title": f"Базове нарахування {tag}",
            "earning_class": "accrual",
            "calc_method": "salary",
            "calc_order": 10,
            "income_expense_item": make_income_expense_item().name,
        })
        base_kind.insert()

        main_doc = frappe.get_doc({
            "doctype": DOCTYPE,
            "code": f"m_{tag}",
            "title": f"Основне нарахування {tag}",
            "earning_class": "accrual",
            "calc_method": "percent_of_base",
            "calc_order": 20,
            "income_expense_item": make_income_expense_item().name,
            "rates": [
                {
                    "valid_from": "2026-01-01",
                    "rate_percent": 18.0000,
                    "min_base": 8647.00,
                    "max_base": 129705.00,
                }
            ],
            "base_kinds": [
                {
                    "base_kind": base_kind.name,
                }
            ],
        })
        main_doc.insert()

        reloaded = frappe.get_doc(DOCTYPE, main_doc.name)
        self.assertEqual(len(reloaded.rates), 1, "rates table must have 1 row")
        self.assertEqual(str(reloaded.rates[0].valid_from), "2026-01-01")
        self.assertAlmostEqual(float(reloaded.rates[0].rate_percent), 18.0, places=4)
        self.assertAlmostEqual(float(reloaded.rates[0].min_base), 8647.0, places=2)
        self.assertAlmostEqual(float(reloaded.rates[0].max_base), 129705.0, places=2)

        self.assertEqual(len(reloaded.base_kinds), 1, "base_kinds table must have 1 row")
        self.assertEqual(reloaded.base_kinds[0].base_kind, base_kind.name)

    def test_permissions_accountant_edits(self):
        """Role 'Бухгалтер' can create and edit documents; 'Кадровик' can only read."""
        # Setup existing document
        existing = frappe.get_doc({
            "doctype": DOCTYPE,
            "code": f"k_shared_{make_tag().lower()}",
            "title": f"Вид спільний {make_tag()}",
            "earning_class": "accrual",
            "calc_method": "fixed",
            "calc_order": 10,
            "income_expense_item": make_income_expense_item().name,
        })
        existing.insert()

        item_for_buh = make_income_expense_item().name

        # 1. Accountant can create and write
        with self.as_user(["Бухгалтер"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read"), "Бухгалтер must have read access")
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"), "Бухгалтер must have create access")
            self.assertTrue(frappe.has_permission(DOCTYPE, "write"), "Бухгалтер must have write access")

            buh_doc = frappe.get_doc({
                "doctype": DOCTYPE,
                "code": f"k_buh_{make_tag().lower()}",
                "title": f"Вид бухгалтера {make_tag()}",
                "earning_class": "accrual",
                "calc_method": "fixed",
                "calc_order": 10,
                "income_expense_item": item_for_buh,
            })
            buh_doc.insert()
            self.assertTrue(buh_doc.name)

            buh_doc.comment = "Змінено бухгалтером"
            buh_doc.save()
            self.assertEqual(buh_doc.comment, "Змінено бухгалтером")

        # 2. HR (Кадровик) can read but cannot create or write
        with self.as_user(["Кадровик"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read"), "Кадровик must have read access")
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"), "Кадровик must NOT have create access")
            self.assertFalse(frappe.has_permission(DOCTYPE, "write"), "Кадровик must NOT have write access")

            # Positive read check
            fetched = frappe.get_doc(DOCTYPE, existing.name)
            self.assertEqual(fetched.name, existing.name)

            # Negative create check
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": DOCTYPE,
                    "code": f"k_hr_{make_tag().lower()}",
                    "title": f"Спроба кадровика {make_tag()}",
                    "earning_class": "accrual",
                    "calc_method": "fixed",
                    "calc_order": 10,
                }).insert()

            # Negative write check
            fetched.comment = "Спроба зміни кадровиком"
            with self.assertRaises(frappe.PermissionError):
                fetched.save()

        # 3. Guest and unauthorized roles cannot create or write
        self.assertFalse(frappe.has_permission(DOCTYPE, "create", user="Guest"))
        self.assertFalse(frappe.has_permission(DOCTYPE, "write", user="Guest"))

    def test_rates_edit_admin_only(self):
        """Editing child table rates requires role 'Адміністратор' (permlevel 1)."""
        tag = make_tag().lower()
        initial_doc = frappe.get_doc({
            "doctype": DOCTYPE,
            "code": f"k_rate_{tag}",
            "title": f"Вид ставок {tag}",
            "earning_class": "deduction",
            "calc_method": "pit",
            "calc_order": 80,
            "rates": [
                {
                    "valid_from": "2026-01-01",
                    "rate_percent": 18.0,
                }
            ],
        })
        initial_doc.insert()

        # 1. Accountant does not have write permission on permlevel 1
        with self.as_user(["Бухгалтер"]):
            self.assertFalse(
                1 in _meta().get_permlevel_access("write"),
                "Бухгалтер must NOT have write access to permlevel 1 (rates)",
            )
            buh_doc = frappe.get_doc(DOCTYPE, initial_doc.name)
            buh_doc.append("rates", {"valid_from": "2027-01-01", "rate_percent": 20.0})
            try:
                buh_doc.save()
                # If Frappe does not throw PermissionError, validate_higher_perm_levels must have reverted/discarded the rate change
                reloaded = frappe.get_doc(DOCTYPE, initial_doc.name)
                self.assertEqual(
                    len(reloaded.rates),
                    1,
                    "Бухгалтер must not be able to modify rates child table",
                )
            except frappe.PermissionError:
                pass

        # 2. Administrator has write permission on permlevel 1 and can update rates
        with self.as_user(["Адміністратор"]):
            self.assertTrue(
                1 in _meta().get_permlevel_access("write"),
                "Адміністратор must have write access to permlevel 1 (rates)",
            )
            admin_doc = frappe.get_doc(DOCTYPE, initial_doc.name)
            admin_doc.append("rates", {"valid_from": "2027-01-01", "rate_percent": 20.0})
            admin_doc.save()

            reloaded_admin = frappe.get_doc(DOCTYPE, initial_doc.name)
            self.assertEqual(len(reloaded_admin.rates), 2, "Адміністратор must successfully update rates")

    def test_factory_make_kind(self):
        """make_earning_deduction_kind returns a persisted doc with lowercase code and required defaults."""
        try:
            from beeone_app.tests.factories.payroll import make_earning_deduction_kind
        except (ImportError, AttributeError):
            self.fail("Factory 'make_earning_deduction_kind' not implemented in beeone_app.tests.factories.payroll")

        kind = make_earning_deduction_kind()
        self.assertEqual(kind.doctype, DOCTYPE)
        self.assertTrue(kind.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, kind.name))
        self.assertTrue(kind.code.startswith("kind_"), f"Code '{kind.code}' must start with 'kind_'")
        self.assertEqual(kind.code, kind.code.lower(), f"Code '{kind.code}' must be lowercase")
        self.assertEqual(kind.earning_class, "accrual")
        self.assertEqual(kind.calc_method, "fixed")
        self.assertEqual(int(kind.calc_order), 10)
        self.assertEqual(int(kind.is_taxable), 1)
        self.assertEqual(int(kind.in_ssc_base), 1)
        self.assertTrue(kind.income_expense_item, "income_expense_item must be populated by default")

    def test_is_predefined_readonly(self):
        """is_predefined field is read-only."""
        field = _meta(DOCTYPE).get_field("is_predefined")
        self.assertIsNotNone(field, "Field 'is_predefined' not found")
        self.assertTrue(field.read_only, "is_predefined must be read_only")

    def test_list_view_fields(self):
        """code, title, earning_class, and calc_method appear in list view."""
        meta = _meta(DOCTYPE)
        fields = {field.fieldname: field for field in meta.fields}
        self.assertTrue(fields["code"].in_list_view, "code must be in list view")
        self.assertTrue(fields["title"].in_list_view, "title must be in list view")
        self.assertTrue(fields["earning_class"].in_list_view, "earning_class must be in list view")
        self.assertTrue(fields["calc_method"].in_list_view, "calc_method must be in list view")

    def test_in_desk(self):
        """Earning Deduction Kind is registered in platform DESK under Payroll / Зарплата."""
        try:
            from beeone_app.payroll.platform import DESK
        except (ImportError, AttributeError):
            self.fail("beeone_app.payroll.platform.DESK not found")

        desk_items = DESK.get("payroll") or DESK.get("payroll") or []
        self.assertIn(
            DOCTYPE,
            desk_items,
            f"{DOCTYPE} must be registered in DESK['Payroll'] or DESK['Зарплата']",
        )

    def test_ukrainian_translations(self):
        """translations/uk.csv contains Ukrainian translations for Earning Deduction Kind and related terms."""
        app_root = Path(__file__).resolve().parents[2]
        csv_path = app_root / "payroll" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translation file missing: {csv_path}")

        with csv_path.open(encoding="utf-8") as f:
            translations = {row[0]: row[1] for row in csv.reader(f) if len(row) >= 2}

        required_keys = [
            "Earning Deduction Kind",
            "Earning Deduction Rate",
            "Earning Deduction Base",
            "Earning Class",
            "Calculation Method",
            "Rates",
            "Base Kinds",
        ]
        for key in required_keys:
            self.assertIn(key, translations, f"Translation key '{key}' missing from uk.csv")
