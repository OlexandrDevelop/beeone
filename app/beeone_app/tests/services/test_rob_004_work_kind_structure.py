# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for Work Kind catalog structure (ROB-004).

Source of truth: docs/роботи-і-послуги/види-робіт.md
Sections: Призначення; Структура; Поля; Табличні частини; Поведінка полів;
          Форми; Перевірки при записі; Права; Відкриті питання.
"""

import csv
from pathlib import Path
import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag


class TestWorkKindStructure(HiveFirmTestCase):
    """Test suite verifying DocType Work Kind structure and contracts against docs/."""

    def _get_factory(self):
        try:
            from beeone_app.tests.factories.services import make_work_kind
            return make_work_kind
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Factory make_work_kind is not implemented in beeone_app.tests.factories.services: {exc}")

    def test_work_kind_structure(self):
        """AC1: DocType Work Kind schema, fields, catalog base class, platform registration, and translations."""
        # 1. DocType existence and metadata
        self.assertTrue(
            frappe.db.exists("DocType", "Work Kind"),
            "DocType 'Work Kind' must exist in Frappe database",
        )
        meta = frappe.get_meta("Work Kind")

        self.assertEqual(meta.module, "Services", "DocType 'Work Kind' must belong to module 'Services'")
        self.assertEqual(meta.title_field, "title", "title_field must be 'title'")
        self.assertFalse(meta.issingle, "Work Kind must not be a Single DocType")
        self.assertFalse(meta.istable, "Work Kind must not be a Child Table")
        self.assertFalse(meta.is_submittable, "Work Kind must not be Submittable")

        # 2. Document Controller and HiveFirmCatalog base class
        try:
            from beeone_app.core.catalog import HiveFirmCatalog
            from beeone_app.services.doctype.work_kind.work_kind import WorkKind

            self.assertTrue(
                issubclass(WorkKind, HiveFirmCatalog),
                "WorkKind controller must inherit from HiveFirmCatalog",
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"WorkKind controller class not found or import failed: {exc}")

        # 3. Required Fields validation according to docs/роботи-і-послуги/види-робіт.md
        code = meta.get_field("code")
        self.assertIsNotNone(code, "Field 'code' must exist")
        self.assertEqual(code.fieldtype, "Data", "Field 'code' must be Data")
        self.assertEqual(code.length, 9, "Field 'code' length must be 9")
        self.assertTrue(code.unique, "Field 'code' must be unique")
        self.assertTrue(code.read_only, "Field 'code' must be read_only")

        title = meta.get_field("title")
        self.assertIsNotNone(title, "Field 'title' must exist")
        self.assertEqual(title.fieldtype, "Data", "Field 'title' must be Data")
        self.assertEqual(title.length, 100, "Field 'title' length must be 100")
        self.assertTrue(title.reqd, "Field 'title' must be mandatory (reqd = 1)")

        is_group = meta.get_field("is_group")
        self.assertIsNotNone(is_group, "Field 'is_group' must exist")
        self.assertEqual(is_group.fieldtype, "Check", "Field 'is_group' must be Check")

        parent_work_kind = meta.get_field("parent_work_kind")
        self.assertIsNotNone(parent_work_kind, "Field 'parent_work_kind' must exist")
        self.assertEqual(parent_work_kind.fieldtype, "Link", "Field 'parent_work_kind' must be Link")
        self.assertEqual(parent_work_kind.options, "Work Kind", "Field 'parent_work_kind' options must be 'Work Kind'")
        self.assertFalse(parent_work_kind.reqd, "Field 'parent_work_kind' must be optional")

        is_billable = meta.get_field("is_billable")
        self.assertIsNotNone(is_billable, "Field 'is_billable' must exist")
        self.assertEqual(is_billable.fieldtype, "Check", "Field 'is_billable' must be Check")
        self.assertEqual(str(is_billable.default), "1", "Field 'is_billable' default must be 1 for elements")

        item = meta.get_field("item")
        self.assertIsNotNone(item, "Field 'item' must exist")
        self.assertEqual(item.fieldtype, "Link", "Field 'item' must be Link")
        self.assertEqual(item.options, "Item", "Field 'item' options must be 'Item'")
        self.assertFalse(item.reqd, "Field 'item' must be optional")

        comment = meta.get_field("comment")
        self.assertIsNotNone(comment, "Field 'comment' must exist")
        self.assertEqual(comment.fieldtype, "Text", "Field 'comment' must be Text")

        deletion_mark = meta.get_field("deletion_mark")
        self.assertIsNotNone(deletion_mark, "Field 'deletion_mark' must exist")
        self.assertEqual(deletion_mark.fieldtype, "Check", "Field 'deletion_mark' must be Check")

        # 4. Explicit negative contract checks: prices/rates must NOT be stored in Work Kind
        self.assertIsNone(
            meta.get_field("standard_hours"),
            "Field 'standard_hours' must NOT exist in Work Kind (prices/hours come from Item per docs)",
        )
        self.assertIsNone(
            meta.get_field("price_per_hour"),
            "Field 'price_per_hour' must NOT exist in Work Kind (prices/hours come from Item per docs)",
        )

        # 5. Platform desk registration in DESK['Роботи'] or DESK['services']
        try:
            from beeone_app.services import platform

            desk = getattr(platform, "DESK", {})
            registered = False
            for section in ("Роботи", "services"):
                if section in desk and "Work Kind" in desk[section]:
                    registered = True
                    break
            self.assertTrue(
                registered,
                f"Work Kind must be registered in beeone_app.services.platform.DESK under 'Роботи' or 'services', got {desk}",
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Could not import beeone_app.services.platform: {exc}")

        # 6. Ukrainian translations in beeone_app/services/translations/uk.csv
        uk_csv_path = Path(__file__).resolve().parents[2] / "services" / "translations" / "uk.csv"
        self.assertTrue(uk_csv_path.is_file(), f"uk.csv not found at {uk_csv_path}")

        translations = {}
        with open(uk_csv_path, encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2:
                    translations[row[0].strip()] = row[1].strip()

        self.assertIn("Work Kind", translations, "Translation for 'Work Kind' missing in uk.csv")
        self.assertEqual(
            translations["Work Kind"],
            "Вид робіт",
            "Translation for 'Work Kind' must be 'Вид робіт'",
        )

    def test_work_kind_factory(self):
        """AC2: Фабрика make_work_kind створює валідний запис у базі даних."""
        make_work_kind = self._get_factory()

        tag = make_tag()
        kind = make_work_kind(title=f"Repair Work {tag}", comment="Auto service work")

        self.assertTrue(kind.name)
        self.assertTrue(frappe.db.exists("Work Kind", kind.name))
        self.assertEqual(kind.title, f"Repair Work {tag}")
        self.assertEqual(kind.comment, "Auto service work")
        self.assertEqual(kind.is_billable, 1)
        self.assertEqual(kind.is_group, 0)
        self.assertEqual(kind.deletion_mark, 0)

        # Code must be autogenerated 9-digit string
        self.assertTrue(kind.code)
        self.assertEqual(len(kind.code), 9)
        self.assertTrue(kind.code.isdigit())

    def test_code_autonumbering(self):
        """AC1, AC2: Автонумерація code — 9 символів, унікальний, зростаючий."""
        make_work_kind = self._get_factory()

        tag = make_tag()
        k1 = make_work_kind(title=f"WK Code 1 {tag}")
        k2 = make_work_kind(title=f"WK Code 2 {tag}")

        self.assertTrue(k1.code)
        self.assertTrue(k2.code)
        self.assertEqual(len(k1.code), 9)
        self.assertEqual(len(k2.code), 9)
        self.assertTrue(k1.code.isdigit())
        self.assertTrue(k2.code.isdigit())
        self.assertNotEqual(k1.code, k2.code)
        self.assertGreater(int(k2.code), int(k1.code))

    def test_title_validation(self):
        """AC2: Перевірка обов'язковості title та унікальності в межах батьківської групи."""
        make_work_kind = self._get_factory()

        tag = make_tag()

        # 1. Empty title raises error
        doc = frappe.new_doc("Work Kind")
        doc.title = ""
        with self.assertRaises((frappe.ValidationError, ValueError)):
            doc.insert(ignore_permissions=True)

        # 2. Duplicate title in root group raises error
        title = f"Unique Work {tag}"
        k1 = make_work_kind(title=title)

        doc2 = frappe.new_doc("Work Kind")
        doc2.title = title
        with self.assertRaises(frappe.ValidationError):
            doc2.insert(ignore_permissions=True)

        # 3. Duplicate title allowed under different parent groups
        g1 = make_work_kind(title=f"Group 1 {tag}", is_group=1)
        g2 = make_work_kind(title=f"Group 2 {tag}", is_group=1)

        c1 = make_work_kind(title=f"Child Work {tag}", parent_work_kind=g1.name)
        c2 = make_work_kind(title=f"Child Work {tag}", parent_work_kind=g2.name)
        self.assertTrue(c1.name)
        self.assertTrue(c2.name)
        self.assertEqual(c1.title, c2.title)
        self.assertNotEqual(c1.parent_work_kind, c2.parent_work_kind)

        # 4. Duplicate title allowed if existing record is marked for deletion
        frappe.db.set_value("Work Kind", k1.name, "deletion_mark", 1)
        frappe.db.commit()

        doc3 = frappe.new_doc("Work Kind")
        doc3.title = title
        doc3.insert(ignore_permissions=True)
        self.assertTrue(doc3.name)

    def test_work_kind_hierarchy(self):
        """AC1, AC2: Ієрархія до 3 рівнів, заборона циклів, вкладення в себе та вибору елемента як групи."""
        make_work_kind = self._get_factory()

        tag = make_tag()

        # 1. Create hierarchy of 3 group levels
        g1 = make_work_kind(title=f"L1 Group {tag}", is_group=1)
        g2 = make_work_kind(title=f"L2 Group {tag}", is_group=1, parent_work_kind=g1.name)
        g3 = make_work_kind(title=f"L3 Group {tag}", is_group=1, parent_work_kind=g2.name)

        # Element at depth 3 under L3 group is allowed
        elem = make_work_kind(title=f"Element {tag}", is_group=0, parent_work_kind=g3.name)
        self.assertTrue(elem.name)

        # 2. Level 4 group exceeds depth limit (≤ 3)
        g4 = frappe.new_doc("Work Kind")
        g4.title = f"L4 Group {tag}"
        g4.is_group = 1
        g4.parent_work_kind = g3.name
        with self.assertRaises(frappe.ValidationError):
            g4.insert(ignore_permissions=True)

        # 3. Cannot nest group into itself
        g1_doc = frappe.get_doc("Work Kind", g1.name)
        g1_doc.parent_work_kind = g1.name
        with self.assertRaises(frappe.ValidationError):
            g1_doc.save(ignore_permissions=True)

        # 4. Cannot create cyclic dependency (g1 parent = g2)
        g1_doc = frappe.get_doc("Work Kind", g1.name)
        g1_doc.parent_work_kind = g2.name
        with self.assertRaises(frappe.ValidationError):
            g1_doc.save(ignore_permissions=True)

        # 5. Cannot set non-group element as parent_work_kind
        non_group = make_work_kind(title=f"Non Group {tag}", is_group=0)
        invalid_child = frappe.new_doc("Work Kind")
        invalid_child.title = f"Invalid Child {tag}"
        invalid_child.parent_work_kind = non_group.name
        with self.assertRaises(frappe.ValidationError):
            invalid_child.insert(ignore_permissions=True)

    def test_work_kind_billable_and_item(self):
        """AC1, AC2: is_billable default 1 for elements; item validation (must be service/work)."""
        make_work_kind = self._get_factory()

        tag = make_tag()

        # Element is billable by default
        elem = make_work_kind(title=f"Billable Elem {tag}", is_group=0)
        self.assertEqual(elem.is_billable, 1)

        # If Item doctype exists and has item_type / is_service, validate type constraint
        if frappe.db.exists("DocType", "Item"):
            item_meta = frappe.get_meta("Item")
            # If Item has type field, non-service/work item must be rejected
            type_field = (
                item_meta.get_field("item_type")
                or item_meta.get_field("type")
                or item_meta.get_field("is_service")
            )
            if type_field:
                from beeone_app.tests.factories.products import make_item

                # The factory fills the Item's own mandatory fields (item_name, stock_uom, vat_rate).
                values = {"item_name": f"Goods Item {tag}"}
                if type_field.fieldname == "is_service":
                    values["is_service"] = 0
                else:
                    values[type_field.fieldname] = "stock"
                invalid_item = make_item(**values)

                wk = frappe.new_doc("Work Kind")
                wk.title = f"Invalid Item WK {tag}"
                wk.item = invalid_item.name
                with self.assertRaises(frappe.ValidationError):
                    wk.insert(ignore_permissions=True)

    def test_work_kind_permissions(self):
        """AC3: Права доступу: читання для ролей обліку часу; створення/запис лише Менеджер сервісу та Адміністратор."""
        make_work_kind = self._get_factory()

        tag = make_tag()
        sample = make_work_kind(title=f"Perm Test {tag}")

        # 1. Administrator / System Manager can create and write
        with self.as_user(["Адміністратор"]):
            self.assertTrue(frappe.has_permission("Work Kind", "create"))
            self.assertTrue(frappe.has_permission("Work Kind", "read"))
            self.assertTrue(frappe.has_permission("Work Kind", "write"))

        # 2. Менеджер сервісу (Service Manager) can create and write
        with self.as_user(["Менеджер сервісу"]):
            self.assertTrue(frappe.has_permission("Work Kind", "create"))
            self.assertTrue(frappe.has_permission("Work Kind", "read"))
            self.assertTrue(frappe.has_permission("Work Kind", "write"))

        # 3. Time-tracking roles (e.g. Майстер-приймальник, Механік) have read-only access
        for role in ["Майстер-приймальник", "Механік"]:
            with self.as_user([role]):
                self.assertTrue(
                    frappe.has_permission("Work Kind", "read"),
                    f"Role '{role}' must have read permission for Work Kind",
                )
                self.assertFalse(
                    frappe.has_permission("Work Kind", "create"),
                    f"Role '{role}' must NOT have create permission for Work Kind",
                )
                with self.assertRaises((frappe.PermissionError, PermissionError)):
                    doc = frappe.new_doc("Work Kind")
                    doc.title = f"Unauthorized {role} {tag}"
                    doc.insert()

        # 4. Unprivileged role (Касир) cannot create or modify Work Kind
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission("Work Kind", "create"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                doc = frappe.new_doc("Work Kind")
                doc.title = f"Unauthorized Cashier {tag}"
                doc.insert()
