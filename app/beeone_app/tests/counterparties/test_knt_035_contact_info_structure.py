# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for KNT-035: Регістр «Контактна інформація» — структура незалежного неперіодичного регістру відомостей.

Acceptance criteria:
- AC1: Регістр Contact Info (вид Information: Plain, неперіодичний, незалежний, без реєстратора, без totals) реалізований за специфікацією.
- AC2: Виміри owner_type, owner, line_no формують унікальний ключ; визначено всі ресурси й реквізити та contact_info_meta.py з індексами.
- AC3: Налаштовано права доступу ролей (читання менеджерам, створення лише Адміністратор) та фабрику make_contact_info.
- AC4: Усі визначені тести test_knt_035_contact_info_structure.py проходять (кожен ≤ 20 с).
- AC5: Незалежне рев’ю та повний dev/test-all.sh успішні; відкритих блокувальних зауважень немає.
"""

import csv
import importlib
import json
from pathlib import Path
import unittest

import frappe
from frappe.model.document import Document

from beeone_app.counterparties import enums
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag


def make_contact_info(*args, **kwargs):
    """Factory helper forwarding to make_contact_info in factories/counterparties.py."""
    try:
        from beeone_app.tests.factories.counterparties import (
            make_contact_info as factory,
        )
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError(
            "Factory make_contact_info is not implemented"
        ) from exc
    return factory(*args, **kwargs)


class TestKnt035ContactInfoStructure(HiveFirmTestCase):
    """Specification and contract tests for Register 'Contact Info' structure (KNT-035)."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "counterparties"
            / "doctype"
            / "contact_info"
            / "contact_info.json"
        )

    def _load_doctype(self) -> dict:
        path = self._get_doctype_json_path()
        if not path.is_file():
            self.fail(f"DocType 'Contact Info' JSON file is missing: {path}")
        with path.open(encoding="utf-8") as f:
            return json.load(f)

    def _get_fields_dict(self, meta: dict) -> dict[str, dict]:
        return {field.get("fieldname"): field for field in meta.get("fields", [])}

    def _load_meta_module(self):
        try:
            return importlib.import_module("beeone_app.counterparties.contact_info_meta")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Module 'beeone_app.counterparties.contact_info_meta' is missing: {exc}")

    def _load_controller_class(self):
        try:
            mod = importlib.import_module(
                "beeone_app.counterparties.doctype.contact_info.contact_info"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Controller module 'contact_info.py' is missing: {exc}")
        cls = getattr(mod, "ContactInfo", None)
        if cls is None:
            self.fail("Class 'ContactInfo' not found in contact_info.py")
        return cls

    def _create_sample_record(self, **overrides):
        """Helper to create a Contact Info record with Administrator privileges."""
        tag = make_tag()
        defaults = {
            "doctype": "Contact Info",
            "owner_type": "counterparty",
            "owner": f"CP-{tag}",
            "line_no": 1,
            "kind": "work_phone",
            "type": "phone",
            "presentation": f"+380 (44) 123-45-{tag[:2]}",
            "phone_country_code": "+380",
            "phone_area_code": "44",
            "phone_number": "1234567",
            "phone_digits": "380441234567",
        }
        defaults.update(overrides)
        try:
            doc = frappe.get_doc(defaults)
            doc.insert(ignore_permissions=True)
            return doc
        except Exception as exc:
            self.fail(f"Failed to create sample Contact Info record: {exc}")

    def test_register_kind(self):
        """AC1: Метадані регістру: register_kind == 'Information: Plain', без реєстратора й totals."""
        meta_mod = self._load_meta_module()
        self.assertEqual(
            getattr(meta_mod, "REGISTER_KIND", None),
            "Information: Plain",
            "contact_info_meta.REGISTER_KIND must be 'Information: Plain'",
        )
        self.assertIn(
            getattr(meta_mod, "TOTALS", None),
            (None, False, "", "None"),
            "contact_info_meta.TOTALS must be None / 'None'",
        )
        self.assertIn(
            getattr(meta_mod, "REGISTRAR_FIELD", None),
            (None, False, ""),
            "contact_info_meta.REGISTRAR_FIELD must be None or empty",
        )

        # Check platform Register doc if present in database
        if frappe.db.exists("Register", "Contact Info"):
            reg = frappe.get_doc("Register", "Contact Info")
            self.assertEqual(reg.register_kind, "Information: Plain")
            self.assertFalse(reg.registrar_field)
            self.assertIn(reg.totals, (None, "", "None"))

        # DocType JSON properties: regular doctype, not single, not table, not submittable
        doctype_data = self._load_doctype()
        self.assertEqual(doctype_data.get("issingle", 0), 0)
        self.assertEqual(doctype_data.get("istable", 0), 0)
        self.assertEqual(doctype_data.get("is_submittable", 0), 0)

    def test_dimensions(self):
        """AC2: Виміри owner_type, owner, line_no; решта полів — ресурси/реквізити."""
        meta_mod = self._load_meta_module()
        dims = getattr(meta_mod, "DIMENSIONS", None)
        self.assertIsNotNone(dims, "contact_info_meta.DIMENSIONS must be defined")
        self.assertEqual(
            set(dims),
            {"owner_type", "owner", "line_no"},
            f"DIMENSIONS must be owner_type, owner, line_no; got {dims}",
        )

        resources = getattr(meta_mod, "RESOURCES", None)
        self.assertIsNotNone(resources, "contact_info_meta.RESOURCES must be defined")
        expected_resources = {
            "kind",
            "type",
            "presentation",
            "country",
            "postal_code",
            "region",
            "district",
            "city",
            "street",
            "building",
            "apartment",
            "phone_country_code",
            "phone_area_code",
            "phone_number",
            "phone_extension",
        }
        self.assertEqual(
            set(resources),
            expected_resources,
            f"RESOURCES must match the 15 specification resources; got {resources}",
        )

        attributes = getattr(meta_mod, "ATTRIBUTES", None)
        self.assertIsNotNone(attributes, "contact_info_meta.ATTRIBUTES must be defined")
        self.assertEqual(
            set(attributes),
            {"phone_digits", "comment"},
            f"ATTRIBUTES must be phone_digits, comment; got {attributes}",
        )

        # DocType JSON field definitions
        doctype_data = self._load_doctype()
        fields = self._get_fields_dict(doctype_data)

        # Dimension fields
        self.assertIn("owner_type", fields)
        self.assertEqual(fields["owner_type"].get("fieldtype"), "Select")
        self.assertTrue(fields["owner_type"].get("reqd"))

        self.assertIn("owner", fields)
        self.assertEqual(fields["owner"].get("fieldtype"), "Dynamic Link")
        self.assertEqual(fields["owner"].get("options"), "owner_type")
        self.assertTrue(fields["owner"].get("reqd"))

        self.assertIn("line_no", fields)
        self.assertEqual(fields["line_no"].get("fieldtype"), "Int")
        self.assertTrue(fields["line_no"].get("reqd"))

        # All resources and attributes exist in DocType
        all_expected_fields = set(dims) | expected_resources | {"phone_digits", "comment"}
        missing_fields = all_expected_fields - set(fields.keys())
        self.assertEqual(missing_fields, set(), f"DocType is missing fields: {missing_fields}")

    def test_field_lengths(self):
        """AC2: presentation 500, country 60, postal_code 10, street 100, building 20,
        phone_country_code 5, phone_number 15, phone_extension 10, phone_digits 20, comment 250."""
        doctype_data = self._load_doctype()
        fields = self._get_fields_dict(doctype_data)

        expected_lengths = {
            "presentation": 500,
            "country": 60,
            "postal_code": 10,
            "region": 60,
            "district": 60,
            "city": 60,
            "street": 100,
            "building": 20,
            "apartment": 20,
            "phone_country_code": 5,
            "phone_area_code": 5,
            "phone_number": 15,
            "phone_extension": 10,
            "phone_digits": 20,
            "comment": 250,
        }
        for fieldname, expected_len in expected_lengths.items():
            with self.subTest(field=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' missing in DocType JSON")
                actual_len = int(fields[fieldname].get("length") or 0)
                self.assertEqual(
                    actual_len,
                    expected_len,
                    f"Field '{fieldname}' length must be {expected_len}, got {actual_len}",
                )

    def test_unique_key(self):
        """AC2: Два записи з однаковим (owner_type, owner, line_no) -> помилка унікальності."""
        record = self._create_sample_record()

        # Attempt to create duplicate with identical (owner_type, owner, line_no)
        duplicate_doc = frappe.get_doc({
            "doctype": "Contact Info",
            "owner_type": record.owner_type,
            "owner": record.owner,
            "line_no": record.line_no,
            "kind": "email",
            "type": "email",
            "presentation": "test@example.com",
        })
        with self.assertRaises(
            (frappe.DuplicateEntryError, frappe.UniqueValidationError, frappe.ValidationError, Exception),
            msg="Inserting second record with same (owner_type, owner, line_no) must raise uniqueness error",
        ):
            duplicate_doc.insert(ignore_permissions=True)

        # Positive case: record with line_no = 2 succeeds
        doc_next_line = frappe.get_doc({
            "doctype": "Contact Info",
            "owner_type": record.owner_type,
            "owner": record.owner,
            "line_no": record.line_no + 1,
            "kind": "email",
            "type": "email",
            "presentation": "test2@example.com",
        })
        doc_next_line.insert(ignore_permissions=True)
        self.assertTrue(bool(doc_next_line.name))

    def test_owner_doctype_map(self):
        """AC2: OWNER_DOCTYPE має 6 ключів, що збігаються з enums.ids('contact_info_owner_type')."""
        meta_mod = self._load_meta_module()
        self.assertTrue(
            hasattr(meta_mod, "OWNER_DOCTYPE"),
            "contact_info_meta.py must define OWNER_DOCTYPE dictionary",
        )
        owner_doctype = meta_mod.OWNER_DOCTYPE
        self.assertIsInstance(owner_doctype, dict)

        expected_keys = set(enums.ids("contact_info_owner_type"))
        self.assertEqual(
            set(owner_doctype.keys()),
            expected_keys,
            f"OWNER_DOCTYPE keys must match enums.ids('contact_info_owner_type'); got {set(owner_doctype.keys())}",
        )
        self.assertEqual(len(owner_doctype), 6)

        expected_map = {
            "counterparty": "Counterparty",
            "contact_person": "Contact Person",
            "organization": "Organization",
            "business_unit": "Business Unit",
            "individual": "Individual",
            "lead": "Lead",
        }
        for k, expected_dt in expected_map.items():
            self.assertEqual(
                owner_doctype.get(k),
                expected_dt,
                f"OWNER_DOCTYPE['{k}'] must be '{expected_dt}', got '{owner_doctype.get(k)}'",
            )

    def test_indexes(self):
        """AC2: Є індекси (type, phone_digits), (type, presentation), (owner_type, city)."""
        meta_mod = self._load_meta_module()
        self.assertTrue(
            hasattr(meta_mod, "INDEXES"),
            "contact_info_meta.py must define INDEXES tuple/list",
        )
        indexes = meta_mod.INDEXES
        self.assertIsInstance(indexes, (list, tuple))

        normalized_indexes = {
            tuple(idx) if isinstance(idx, (list, tuple)) else (idx,)
            for idx in indexes
        }
        required_indexes = {
            ("type", "phone_digits"),
            ("type", "presentation"),
            ("owner_type", "city"),
        }
        for req_idx in required_indexes:
            self.assertIn(
                req_idx,
                normalized_indexes,
                f"INDEXES must include index {req_idx}; defined: {normalized_indexes}",
            )

    def test_enum_fields_use_enums(self):
        """AC2: kind має 10 варіантів, type — 5, owner_type — 6."""
        doctype_data = self._load_doctype()
        fields = self._get_fields_dict(doctype_data)

        # kind
        self.assertIn("kind", fields)
        self.assertEqual(fields["kind"].get("fieldtype"), "Select")
        kind_opts = [
            v.strip()
            for v in (fields["kind"].get("options") or "").splitlines()
            if v.strip()
        ]
        self.assertEqual(len(kind_opts), 10, f"kind must have 10 options; got {len(kind_opts)}")
        self.assertEqual(kind_opts, enums.ids("contact_info_kind"))

        # type
        self.assertIn("type", fields)
        self.assertEqual(fields["type"].get("fieldtype"), "Select")
        type_opts = [
            v.strip()
            for v in (fields["type"].get("options") or "").splitlines()
            if v.strip()
        ]
        self.assertEqual(len(type_opts), 5, f"type must have 5 options; got {len(type_opts)}")
        self.assertEqual(type_opts, enums.ids("contact_info_type"))

        # owner_type
        self.assertIn("owner_type", fields)
        self.assertEqual(fields["owner_type"].get("fieldtype"), "Select")
        owner_type_opts = [
            v.strip()
            for v in (fields["owner_type"].get("options") or "").splitlines()
            if v.strip()
        ]
        self.assertEqual(
            len(owner_type_opts),
            6,
            f"owner_type must have 6 options; got {len(owner_type_opts)}",
        )
        self.assertEqual(owner_type_opts, enums.ids("contact_info_owner_type"))

    def test_manager_cannot_insert_directly(self):
        """AC3: «Менеджер з продажу» не створює запис напряму (PermissionError), але читає."""
        record = self._create_sample_record()

        with self.as_user(["Менеджер з продажу"]):
            # Positive contract: user can read
            self.assertTrue(
                frappe.has_permission("Contact Info", "read"),
                "Менеджер з продажу must have read permission for Contact Info",
            )
            fetched = frappe.get_doc("Contact Info", record.name)
            self.assertEqual(fetched.owner, record.owner)

            # Negative contract: user cannot create directly
            self.assertFalse(
                frappe.has_permission("Contact Info", "create"),
                "Менеджер з продажу must NOT have create permission for Contact Info",
            )
            with self.assertRaises(
                (frappe.PermissionError, PermissionError),
                msg="Менеджер з продажу attempting to insert directly must raise PermissionError",
            ):
                tag = make_tag()
                frappe.get_doc({
                    "doctype": "Contact Info",
                    "owner_type": "counterparty",
                    "owner": f"CP-{tag}",
                    "line_no": 1,
                    "kind": "work_phone",
                    "type": "phone",
                    "presentation": "+380 (44) 999-99-99",
                }).insert()

    def test_storekeeper_reads(self):
        """AC3: «Комірник» читає, але не створює напряму."""
        record = self._create_sample_record()

        with self.as_user(["Комірник"]):
            # Positive contract: user can read
            self.assertTrue(
                frappe.has_permission("Contact Info", "read"),
                "Комірник must have read permission for Contact Info",
            )
            fetched = frappe.get_doc("Contact Info", record.name)
            self.assertEqual(fetched.owner, record.owner)

            # Negative contract: user cannot create directly
            self.assertFalse(
                frappe.has_permission("Contact Info", "create"),
                "Комірник must NOT have create permission for Contact Info",
            )
            with self.assertRaises(
                (frappe.PermissionError, PermissionError),
                msg="Комірник attempting to insert directly must raise PermissionError",
            ):
                tag = make_tag()
                frappe.get_doc({
                    "doctype": "Contact Info",
                    "owner_type": "counterparty",
                    "owner": f"CP-{tag}",
                    "line_no": 1,
                    "kind": "work_phone",
                    "type": "phone",
                    "presentation": "+380 (44) 999-99-99",
                }).insert()

    def test_cashier_no_access(self):
        """AC3: «Касир» не має доступу до Contact Info (ні читання, ні створення)."""
        record = self._create_sample_record()

        with self.as_user(["Касир"]):
            # Negative contract: no read, no create permissions
            self.assertFalse(
                frappe.has_permission("Contact Info", "read"),
                "Касир must NOT have read permission for Contact Info",
            )
            self.assertFalse(
                frappe.has_permission("Contact Info", "create"),
                "Касир must NOT have create permission for Contact Info",
            )

            # Negative contract: attempting to get doc raises PermissionError
            with self.assertRaises(
                (frappe.PermissionError, PermissionError),
                msg="Касир attempting to get_doc must raise PermissionError",
            ):
                frappe.get_doc("Contact Info", record.name)

            # Negative contract: attempting to insert raises PermissionError
            with self.assertRaises(
                (frappe.PermissionError, PermissionError),
                msg="Касир attempting to insert must raise PermissionError",
            ):
                tag = make_tag()
                frappe.get_doc({
                    "doctype": "Contact Info",
                    "owner_type": "counterparty",
                    "owner": f"CP-{tag}",
                    "line_no": 1,
                    "kind": "work_phone",
                    "type": "phone",
                    "presentation": "+380 (44) 999-99-99",
                }).insert()

    def test_admin_and_lead_permissions(self):
        """AC3: Адміністратор може створювати напряму; Керівник та Закупівельник читають, але не створюють напряму."""
        record = self._create_sample_record()

        # Адміністратор has full rights
        with self.as_user(["Адміністратор"]):
            self.assertTrue(frappe.has_permission("Contact Info", "read"))
            self.assertTrue(frappe.has_permission("Contact Info", "create"))
            tag = make_tag()
            admin_doc = frappe.get_doc({
                "doctype": "Contact Info",
                "owner_type": "counterparty",
                "owner": f"CP-{tag}",
                "line_no": 1,
                "kind": "work_phone",
                "type": "phone",
                "presentation": "+380 (44) 555-55-55",
            }).insert()
            self.assertTrue(bool(admin_doc.name))

        # Керівник reads, cannot create directly
        with self.as_user(["Керівник"]):
            self.assertTrue(frappe.has_permission("Contact Info", "read"))
            self.assertFalse(frappe.has_permission("Contact Info", "create"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                tag = make_tag()
                frappe.get_doc({
                    "doctype": "Contact Info",
                    "owner_type": "counterparty",
                    "owner": f"CP-{tag}",
                    "line_no": 1,
                    "kind": "work_phone",
                    "type": "phone",
                    "presentation": "+380 (44) 666-66-66",
                }).insert()

        # Закупівельник reads, cannot create directly
        with self.as_user(["Закупівельник"]):
            self.assertTrue(frappe.has_permission("Contact Info", "read"))
            self.assertFalse(frappe.has_permission("Contact Info", "create"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                tag = make_tag()
                frappe.get_doc({
                    "doctype": "Contact Info",
                    "owner_type": "counterparty",
                    "owner": f"CP-{tag}",
                    "line_no": 1,
                    "kind": "work_phone",
                    "type": "phone",
                    "presentation": "+380 (44) 777-77-77",
                }).insert()

    def test_factory_make_contact_info(self):
        """AC3: Фабрика make_contact_info(owner_type, owner, **rows) створює валідні записи."""
        try:
            from beeone_app.tests.factories.counterparties import make_contact_info as factory_fn
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_contact_info is not implemented: {exc}")

        tag1 = make_tag()
        doc1 = factory_fn(owner_type="counterparty", owner=f"CP-{tag1}")
        self.assertEqual(doc1.doctype, "Contact Info")
        self.assertEqual(doc1.owner_type, "counterparty")
        self.assertEqual(doc1.owner, f"CP-{tag1}")
        self.assertTrue(bool(doc1.name))

        # Sequential calls generate distinct records
        tag2 = make_tag()
        doc2 = factory_fn(owner_type="counterparty", owner=f"CP-{tag2}")
        self.assertNotEqual(doc1.name, doc2.name)

    def test_translations(self):
        """AC1, AC2: Переклади Contact Info та його полів у translations/uk.csv."""
        csv_path = self._get_app_root() / "counterparties" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing: {csv_path}")

        translations = {}
        with csv_path.open(encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2:
                    translations[row[0].strip()] = row[1].strip()

        self.assertIn(
            "Contact Info",
            translations,
            "beeone_app/counterparties/translations/uk.csv must contain translation for 'Contact Info'",
        )
        self.assertEqual(
            translations["Contact Info"],
            "Контактна інформація",
            "Translation for 'Contact Info' must be 'Контактна інформація'",
        )

    def test_controller_class(self):
        """AC1: ContactInfo controller exists and subclasses frappe.model.document.Document."""
        cls = self._load_controller_class()
        self.assertTrue(
            issubclass(cls, Document),
            "ContactInfo controller must inherit from frappe.model.document.Document",
        )

    def test_doctype_json_structure(self):
        """AC1: Перевірка загальної структури та метаданих DocType Contact Info."""
        meta = self._load_doctype()
        self.assertEqual(meta.get("name"), "Contact Info")
        self.assertEqual(meta.get("module"), "Counterparties")
        self.assertFalse(meta.get("is_tree"))
        self.assertFalse(meta.get("is_submittable"))
        self.assertFalse(meta.get("istable"))
        self.assertFalse(meta.get("issingle"))


if __name__ == "__main__":
    unittest.main()
