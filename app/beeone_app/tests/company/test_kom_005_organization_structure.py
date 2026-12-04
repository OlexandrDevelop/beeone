# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

ALL_ROLES = [
    "Керівник",
    "Менеджер з продажу",
    "Закупівельник",
    "Комірник",
    "Касир",
    "Бухгалтер-обліковець",
    "Адміністратор",
]
SUBSECTION = "Організації, підрозділи, склади"
REF_DOCTYPE = "HF Test Ref"



def _delete_organizations():
    """No organization (rolled back after the test); their own records go with them, as a deletion takes them."""
    from beeone_app.company.doctype.organization.organization import OWN_RECORDS

    for doctype in OWN_RECORDS:
        frappe.db.delete(doctype, {"organization": ["is", "set"]})
    frappe.db.delete("Organization")

class TestKom005OrganizationStructure(HiveFirmTestCase):
    """Structure, autonumbering, permission, utils and factory contracts for KOM-005: Organization."""

    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "company" / "doctype" / "organization" / "organization.json"
        self.assertTrue(path.is_file(), f"DocType 'Organization' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.company")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.company cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _make_organization(self, **values):
        return self._factory("make_organization")(**values)

    def _utils(self):
        try:
            return importlib.import_module("beeone_app.company.utils")
        except ImportError as exc:
            self.fail(f"beeone_app.company.utils is missing: {exc}")

    def _insert_raw(self, code: str):
        """Insert an Organization with a fixed code, bypassing the factory (a legal entity needs its EDRPOU)."""
        import secrets

        from beeone_app.tests.factories.company import make_edrpou

        doc = frappe.get_doc(
            {
                "doctype": "Organization",
                "code": code,
                "title": f"Org {code}",
                "full_name": f"Org {code}",
                "legal_entity_kind": "legal_entity",
                "edrpou": make_edrpou(secrets.randbelow(10_000_000)),
                "legal_address": "м. Київ, вул. Тестова, 1",
            }
        )
        doc.insert(ignore_permissions=True)
        return doc

    def _make_ref_doctype(self):
        if frappe.db.exists("DocType", REF_DOCTYPE):
            frappe.delete_doc("DocType", REF_DOCTYPE, force=True, ignore_permissions=True)
        doc = frappe.get_doc(
            {
                "doctype": "DocType",
                "name": REF_DOCTYPE,
                "module": "Company",
                "custom": 1,
                "autoname": "hash",
                "permissions": [{"role": "System Manager", "read": 1, "write": 1, "create": 1}],
                "fields": [
                    {
                        "fieldname": "organization",
                        "fieldtype": "Link",
                        "label": "Organization",
                        "options": "Organization",
                    }
                ],
            }
        )
        doc.insert(ignore_permissions=True)

        def _cleanup():
            if frappe.db.exists("DocType", REF_DOCTYPE):
                frappe.delete_doc("DocType", REF_DOCTYPE, force=True, ignore_permissions=True)

        self.addCleanup(_cleanup)

    # ------------------------------------------------------------------ structure

    def test_doctype_fields(self):
        """Усі поля п. 1 є із заявленими типами й довжинами; заборонених полів немає."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Organization")
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        fields = self._fields()

        expected = {
            "code": ("Data", 9),
            "title": ("Data", 100),
            "full_name": ("Data", 255),
            "legal_entity_kind": ("Select", None),
            "edrpou": ("Data", 8),
            "rnokpp": ("Data", 10),
            "refused_rnokpp": ("Check", None),
            "passport_series_number": ("Data", 20),
            "proprietor_name": ("Data", 150),
            "vat_number": ("Data", 12),
            "document_prefix": ("Data", 5),
            "legal_address": ("Text", None),
            "actual_address": ("Text", None),
            "phone": ("Data", 50),
            "email": ("Data", 100),
            "logo": ("Attach Image", None),
            "stamp_image": ("Attach Image", None),
            "signature_image": ("Attach Image", None),
            "comment": ("Text", None),
            "activity_start_date": ("Date", None),
            "registration_date": ("Date", None),
            "main_kved": ("Link", None),
            "deletion_mark": ("Check", None),
        }
        for fieldname, (fieldtype, length) in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if length is not None:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)

        for fieldname in ("title", "full_name", "legal_entity_kind", "legal_address"):
            with self.subTest(required=fieldname):
                self.assertTrue(bool(fields[fieldname].get("reqd")), f"{fieldname} must be required")
        # «за умовою» обов'язковість у структурі не ставиться
        for fieldname in (
            "edrpou",
            "rnokpp",
            "proprietor_name",
            "activity_start_date",
            "passport_series_number",
        ):
            with self.subTest(conditional=fieldname):
                self.assertFalse(bool(fields[fieldname].get("reqd")), f"{fieldname} must not be required")

        # added by the later tasks (KOM-006/007, the accounting policy): present now
        for fieldname in ("main_bank_account", "main_cash_box", "own_counterparty", "current_tax_system"):
            with self.subTest(present=fieldname):
                self.assertIn(fieldname, fields)

    def test_no_hierarchy_no_child_tables(self):
        """Немає is_group, parent-поля, власника й табличних частин."""
        data = self._doctype_json()
        fields = self._fields()
        self.assertNotIn("is_group", fields)
        self.assertNotIn("owner", fields)
        self.assertFalse(bool(data.get("is_tree")), "Organization must not be a tree")
        self.assertFalse(data.get("nsm_parent_field"))
        self.assertFalse(
            [name for name in fields if name.startswith("parent")],
            "Organization must have no parent-field",
        )
        tables = [f for f in data.get("fields", []) if f.get("fieldtype") in ("Table", "Table MultiSelect")]
        self.assertEqual(tables, [], "Child tables must not be present")

    def test_title_field_and_search_fields(self):
        """title_field == title; search_fields містить title, full_name, edrpou, rnokpp; ім'я = code."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "title")
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        for name in ("title", "full_name", "edrpou", "rnokpp"):
            self.assertIn(name, search)
        self.assertTrue(bool(data.get("show_title_field_in_link")))

        try:
            mod = importlib.import_module("beeone_app.company.doctype.organization.organization")
        except ImportError as exc:
            self.fail(f"Organization controller module is missing: {exc}")
        from beeone_app.core.catalog import HiveFirmCatalog

        cls = getattr(mod, "Organization", None)
        self.assertIsNotNone(cls, "Class Organization is missing")
        self.assertTrue(issubclass(cls, HiveFirmCatalog))

    def test_legal_entity_kind_options(self):
        """Варіанти Select: legal_entity, individual_entrepreneur; за замовчуванням legal_entity."""
        field = self._fields()["legal_entity_kind"]
        options = [o.strip() for o in (field.get("options") or "").split("\n") if o.strip()]
        self.assertEqual(options, ["legal_entity", "individual_entrepreneur"])
        self.assertEqual(field.get("default"), "legal_entity")
        meta = frappe.get_meta("Organization")
        self.assertEqual(meta.get_field("legal_entity_kind").default, "legal_entity")

    def test_main_kved_links_to_kved(self):
        """main_kved посилається на Economic Activity (KVED)."""
        field = self._fields()["main_kved"]
        self.assertEqual(field.get("fieldtype"), "Link")
        self.assertEqual(field.get("options"), "Economic Activity")

    def test_code_read_only_unique(self):
        """code лише для читання й унікальний."""
        field = self._fields()["code"]
        self.assertTrue(bool(field.get("read_only")), "code must be read-only")
        self.assertTrue(bool(field.get("unique")), "code must be unique")
        meta = frappe.get_meta("Organization")
        self.assertTrue(bool(meta.get_field("code").read_only))
        self.assertTrue(bool(meta.get_field("code").unique))

    def test_deletion_mark_default_zero(self):
        """Нова організація має deletion_mark == 0."""
        field = self._fields()["deletion_mark"]
        self.assertIn(str(field.get("default", "0")), ("0", ""))
        self.assertEqual(int(field.get("permlevel") or 0), 1)
        doc = self._make_organization()
        self.assertEqual(int(doc.deletion_mark), 0)

    # ------------------------------------------------------------------ autonumbering

    def test_code_autonumber_first(self):
        """Перша організація отримує код 00000001, name == code."""
        _delete_organizations()
        doc = self._make_organization()
        self.assertEqual(doc.code, "00000001")
        self.assertEqual(doc.name, doc.code)
        self.assertTrue(frappe.db.exists("Organization", "00000001"))

    def test_code_autonumber_max_plus_one(self):
        """Є коди 00000001 і 00000007 → наступна 00000008."""
        _delete_organizations()
        self._insert_raw("00000001")
        self._insert_raw("00000007")
        doc = self._make_organization()
        self.assertEqual(doc.code, "00000008")
        self.assertEqual(doc.name, "00000008")

    def test_next_code_ignores_non_numeric(self):
        """next_code при кодах 00000002 і ABC повертає 00000003."""
        _delete_organizations()
        self._insert_raw("00000002")
        self._insert_raw("ABC")
        next_code = getattr(self._utils(), "next_code", None)
        self.assertIsNotNone(next_code, "next_code is missing in beeone_app.company.utils")
        self.assertEqual(next_code("Organization"), "00000003")
        self.assertEqual(next_code("Organization", digits=4), "0003")

    # ------------------------------------------------------------------ permissions

    def test_read_permission_all_roles(self):
        """Користувач з кожною з 7 ролей читає Organization."""
        doc = self._make_organization()
        for role in ALL_ROLES:
            with self.subTest(role=role):
                with self.as_user([role]):
                    self.assertTrue(frappe.has_permission("Organization", "read", doc=doc.name))
                    names = frappe.get_list("Organization", filters={"name": doc.name}, pluck="name")
                    self.assertEqual(names, [doc.name])

    def test_write_roles(self):
        """«Керівник» і «Адміністратор» створюють організацію; «Бухгалтер-обліковець» — PermissionError."""
        for role in ("Керівник", "Адміністратор"):
            with self.subTest(role=role):
                with self.as_user([role]):
                    doc = self._make_organization()
                    self.assertTrue(frappe.db.exists("Organization", doc.name))

        with self.as_user(["Бухгалтер-обліковець"]):
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                self._make_organization()

    def test_deletion_mark_only_administrator(self):
        """«Адміністратор» ставить deletion_mark = 1; для «Керівника» поле не змінюється (permlevel)."""
        doc = self._make_organization()

        with self.as_user(["Керівник"]):
            boss_doc = frappe.get_doc("Organization", doc.name)
            boss_doc.deletion_mark = 1
            boss_doc.title = boss_doc.title + " B"
            boss_doc.save()
        self.assertEqual(int(frappe.db.get_value("Organization", doc.name, "deletion_mark")), 0)

        with self.as_user(["Адміністратор"]):
            admin_doc = frappe.get_doc("Organization", doc.name)
            admin_doc.deletion_mark = 1
            admin_doc.save()
        self.assertEqual(int(frappe.db.get_value("Organization", doc.name, "deletion_mark")), 1)

    # ------------------------------------------------------------------ platform

    def test_change_log_enabled(self):
        """Organization у CHANGE_LOG; після зміни title є запис Version."""
        from beeone_app.company import platform

        self.assertIn("Organization", getattr(platform, "CHANGE_LOG", []))
        doc = self._make_organization()
        doc.title = doc.title + " змінено"
        doc.save(ignore_permissions=True)
        versions = frappe.get_all(
            "Version", filters={"ref_doctype": "Organization", "docname": doc.name}, pluck="name"
        )
        self.assertTrue(versions, "No Version record after changing Organization.title")

    def test_desk_item(self):
        """Organization у підрозділі «Організації, підрозділи, склади» розділу «Компанія»; без права читання не видно."""
        from beeone_app.company.platform import DESK

        self.assertIn("company", DESK)
        section = DESK["company"]
        found = False
        if isinstance(section, dict):
            found = "Organization" in (section.get(SUBSECTION) or [])
        else:
            for item in section:
                if item == "Organization":
                    self.fail("Organization must be placed in the subsection, not directly in the section")
                if isinstance(item, dict) and (item.get("doctype") or item.get("target")) == "Organization":
                    found = (item.get("subsection") or item.get("group")) == SUBSECTION
        self.assertTrue(found, f"Organization must be in DESK['Компанія'] subsection '{SUBSECTION}'")

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Касир"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        mine = [i for i in items if i.get("doctype") == "Organization"]
        self.assertTrue(mine, "Organization is not visible to a user with read permission")
        self.assertEqual(mine[0].get("subsection"), SUBSECTION)

        with self.as_user([]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        self.assertFalse(
            [i for i in items if i.get("doctype") == "Organization"],
            "Organization must be hidden from a user without read permission",
        )

    def test_not_posted_editable(self):
        """Organization відсутній у POSTED_EDITABLE."""
        from beeone_app.company import platform

        self.assertNotIn("Organization", getattr(platform, "POSTED_EDITABLE", []))

    # ------------------------------------------------------------------ utils

    def test_is_used_detects_link(self):
        """До створення посилання is_used == False, після — True; used_in == ['HF Test Ref']."""
        utils = self._utils()
        self.assertTrue(hasattr(utils, "is_used") and hasattr(utils, "used_in"))
        from beeone_app.company.doctype.organization.organization import OWN_RECORDS

        org = self._make_organization()
        self._make_ref_doctype()
        # the organization is made with its own records (the first accounting policy, the main cash box)
        own = utils.used_in("Organization", org.name)
        self.assertTrue(set(own) <= set(OWN_RECORDS), own)
        self.assertFalse(utils.is_used("Organization", org.name, ignore=OWN_RECORDS))

        frappe.get_doc({"doctype": REF_DOCTYPE, "organization": org.name}).insert(ignore_permissions=True)
        self.assertTrue(utils.is_used("Organization", org.name, ignore=OWN_RECORDS))
        self.assertEqual(utils.used_in("Organization", org.name), sorted([*own, REF_DOCTYPE]))

    def test_is_used_ignores_version_and_ignore_list(self):
        """Запис у Version не робить організацію «використаною»; ignore=('HF Test Ref',) теж."""
        utils = self._utils()
        org = self._make_organization()
        org.title = org.title + " v2"
        org.save(ignore_permissions=True)
        frappe.get_doc(
            {
                "doctype": "Version",
                "ref_doctype": "Organization",
                "docname": org.name,
                "data": json.dumps({"changed": [["title", "a", "b"]]}),
            }
        ).insert(ignore_permissions=True)
        from beeone_app.company.doctype.organization.organization import OWN_RECORDS

        self.assertFalse(utils.is_used("Organization", org.name, ignore=OWN_RECORDS))

        self._make_ref_doctype()
        frappe.get_doc({"doctype": REF_DOCTYPE, "organization": org.name}).insert(ignore_permissions=True)
        self.assertTrue(utils.is_used("Organization", org.name, ignore=OWN_RECORDS))
        self.assertFalse(utils.is_used("Organization", org.name, ignore=(*OWN_RECORDS, REF_DOCTYPE)))

    # ------------------------------------------------------------------ factory

    def test_make_organization_legal_entity(self):
        """Фабрика юрособи: ЄДРПОУ проходить перевірку FND-009, legal_entity_kind == legal_entity."""
        from beeone_app.core.localization import validate_edrpou

        doc = self._make_organization()
        self.assertEqual(doc.legal_entity_kind, "legal_entity")
        self.assertEqual(validate_edrpou(doc.edrpou), doc.edrpou)
        self.assertTrue(doc.title.startswith("Організація "))
        self.assertEqual(doc.full_name, doc.title)
        self.assertEqual(doc.legal_address, "м. Київ, вул. Тестова, 1")

    def test_make_organization_fop(self):
        """Фабрика ФОП: 10-цифровий РНОКПП з правильною контрольною цифрою, proprietor_name, activity_start_date."""
        from beeone_app.core.localization import validate_rnokpp

        doc = self._make_organization(legal_entity_kind="individual_entrepreneur")
        self.assertEqual(doc.legal_entity_kind, "individual_entrepreneur")
        self.assertEqual(len(doc.rnokpp), 10)
        self.assertEqual(validate_rnokpp(doc.rnokpp), doc.rnokpp)
        self.assertTrue(doc.proprietor_name)
        self.assertTrue(doc.activity_start_date)

    def test_factory_codes_unique_per_seed(self):
        """make_edrpou(1) != make_edrpou(2); усі коди валідні; те саме для make_rnokpp."""
        from beeone_app.core.localization import validate_edrpou, validate_rnokpp

        make_edrpou = self._factory("make_edrpou")
        make_rnokpp = self._factory("make_rnokpp")
        self.assertNotEqual(make_edrpou(1), make_edrpou(2))
        self.assertNotEqual(make_rnokpp(1), make_rnokpp(2))
        for seed in range(1, 40):
            with self.subTest(seed=seed):
                self.assertEqual(validate_edrpou(make_edrpou(seed)), make_edrpou(seed))
                self.assertEqual(validate_rnokpp(make_rnokpp(seed)), make_rnokpp(seed))

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        """_('Organization') = «Організація»; мітка full_name = «Повне найменування»; individual_entrepreneur = «ФОП»."""
        csv_path = self._app_root() / "company" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            mapping = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}

        self.assertEqual(mapping.get("Organization"), "Організація")
        self.assertEqual(mapping.get("individual_entrepreneur"), "ФОП")

        fields = self._fields()
        full_name_label = fields["full_name"]["label"]
        self.assertEqual(mapping.get(full_name_label), "Повне найменування")

        # Кожна видима мітка поля має переклад
        for fieldname, field in fields.items():
            if field.get("label") and field.get("fieldtype") not in ("Section Break", "Column Break"):
                with self.subTest(label_of=fieldname):
                    self.assertTrue(mapping.get(field["label"]), f"No uk translation for label '{field['label']}'")

        # Усі рядки company/translations/uk.csv мають контекст «company» (контракт KOM-001),
        # тому runtime-переклад шукається з цим контекстом.
        previous = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        try:
            self.assertEqual(frappe._("Organization", context="company"), "Організація")
            self.assertEqual(frappe._(full_name_label, context="company"), "Повне найменування")
            self.assertEqual(frappe._("individual_entrepreneur", context="company"), "ФОП")
        finally:
            if previous:
                frappe.local.lang = previous
