# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for DocType Fiscal Device Setting structure (ROZ-002).

Single source of truth: docs/роздріб/фіскальні-пристрої.md
Sections: Призначення; Структура; Поля; Табличні частини; Поведінка полів; Права.

Task specification vs docs:
- the specification and the docs both name the role «Бухгалтер»; the roles of the
  application for an accountant are «Бухгалтер-обліковець», so the reading right of
  the accountant is checked for that role.
- `disabled` is the docs identifier of «Позначка на видалення»; the specification adds
  `deletion_mark` and keeps `disabled` as its mirror: both are checked.
"""

import importlib
import json
from pathlib import Path

import frappe

from beeone_app.retail import enums
from beeone_app.tests.base import HiveFirmTestCase, desk_names


DOCTYPE = "Fiscal Device Setting"
ACCOUNTANT = "Бухгалтер-обліковець"

# fieldname -> (fieldtype, length or None)
EXPECTED_FIELDS = {
    "code": ("Data", 9),
    "title": ("Data", 100),
    "organization": ("Link", None),
    "provider": ("Select", None),
    "fiscal_number": ("Data", 20),
    "serial_number": ("Data", 20),
    "license_key": ("Password", None),
    "provider_login": ("Data", 100),
    "provider_password": ("Password", None),
    "kep_setting": ("Link", None),
    "api_url": ("Data", 250),
    "test_mode": ("Check", None),
    "allow_offline": ("Check", None),
    "offline_limit_hours": ("Int", None),
    "auto_close_time": ("Time", None),
    "connection_state": ("Select", None),
    "last_check": ("Datetime", None),
    "deletion_mark": ("Check", None),
    "disabled": ("Check", None),
}

REQUIRED = ["title", "organization", "provider", "fiscal_number"]
READONLY = ["code", "connection_state", "last_check", "disabled"]
SECRETS = ["license_key", "provider_login", "provider_password", "kep_setting"]


def _options(field) -> list[str]:
    return [o.strip() for o in (field.options or "").splitlines() if o.strip()]


class TestRoz002FiscalDeviceStructure(HiveFirmTestCase):
    """Fiscal Device Setting: structure, secrets, rights, factory, desk."""

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _meta(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' must exist")
        return frappe.get_meta(DOCTYPE)

    def _make(self, **values):
        try:
            module = importlib.import_module("beeone_app.tests.factories.retail")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"beeone_app.tests.factories.retail is not importable: {exc}")
        factory = getattr(module, "make_fiscal_device_setting", None)
        if factory is None:
            self.fail("Factory make_fiscal_device_setting is not implemented in beeone_app.tests.factories.retail")
        return factory(**values)

    def _ensure_role(self, role: str):
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)

    def _load_json(self) -> dict:
        path = self._app_root() / "retail" / "doctype" / "fiscal_device_setting" / "fiscal_device_setting.json"
        self.assertTrue(path.is_file(), f"{path} must exist")
        return json.loads(path.read_text(encoding="utf-8"))

    # ---------------------------------------------------------------- structure

    def test_doctype_fields(self):
        meta = self._meta()
        self.assertEqual(str(meta.module).strip().lower(), "retail")
        self.assertEqual(meta.title_field, "title")
        self.assertFalse(meta.is_submittable)
        self.assertFalse(meta.istable)
        self.assertFalse(meta.issingle)
        self.assertFalse(meta.track_changes, "change log is not enabled")
        self.assertEqual(meta.autoname, "field:code")
        for fieldname, (fieldtype, length) in EXPECTED_FIELDS.items():
            field = meta.get_field(fieldname)
            self.assertIsNotNone(field, f"Field '{fieldname}' must exist")
            self.assertEqual(field.fieldtype, fieldtype, f"Field '{fieldname}' must be {fieldtype}")
            if length is not None:
                self.assertEqual(int(field.length or 0), length, f"Field '{fieldname}' length must be {length}")
        for fieldname in REQUIRED:
            self.assertTrue(meta.get_field(fieldname).reqd, f"Field '{fieldname}' must be mandatory")
        for fieldname in READONLY:
            self.assertTrue(meta.get_field(fieldname).read_only, f"Field '{fieldname}' must be read-only")
        self.assertTrue(meta.get_field("disabled").hidden, "disabled is hidden (mirror of deletion_mark)")
        self.assertEqual(meta.get_field("organization").options, "Organization")
        self.assertEqual(meta.get_field("kep_setting").options, "Reporting Setting")
        self.assertEqual(meta.get_field("connection_state").options.split("\n"), enums.ids("FISCAL_MODE"))
        self.assertFalse([f for f in meta.fields if f.fieldtype in ("Table", "Table MultiSelect")],
                         "no child tables")
        search = [s.strip() for s in (meta.search_fields or "").split(",") if s.strip()]
        self.assertEqual(sorted(search), ["fiscal_number", "title"])

    def test_provider_options(self):
        field = self._meta().get_field("provider")
        self.assertEqual(field.options, enums.options("FISCAL_PROVIDER"))

    def test_password_fields_are_password_type(self):
        meta = self._meta()
        for fieldname in ("license_key", "provider_password"):
            self.assertEqual(meta.get_field(fieldname).fieldtype, "Password", fieldname)

    def test_secret_fields_permlevel(self):
        meta = self._meta()
        for fieldname in SECRETS:
            self.assertEqual(int(meta.get_field(fieldname).permlevel or 0), 1, f"{fieldname} must be permlevel 1")
        self.assertEqual(int(meta.get_field("api_url").permlevel or 0), 2)
        for fieldname in ("title", "organization", "provider", "fiscal_number", "serial_number"):
            self.assertEqual(int(meta.get_field(fieldname).permlevel or 0), 0, fieldname)

    def test_permissions_configuration(self):
        perms = [p for p in self._load_json().get("permissions", []) if p.get("role")]

        def at(level):
            return {p["role"]: p for p in perms if int(p.get("permlevel") or 0) == level}

        level0, level1, level2 = at(0), at(1), at(2)
        for role in (ACCOUNTANT, "Керівник", "Касир"):
            self.assertTrue(level0.get(role, {}).get("read"), f"{role} must read")
        for role in (ACCOUNTANT, "Касир"):
            self.assertFalse(level0.get(role, {}).get("write"), f"{role} must not write")
            self.assertFalse(level0.get(role, {}).get("create"), f"{role} must not create")
        for role in ("Адміністратор", "Керівник"):
            self.assertTrue(level0.get(role, {}).get("create"), f"{role} must create")
            self.assertTrue(level0.get(role, {}).get("write"), f"{role} must write")
            self.assertTrue(level1.get(role, {}).get("read") and level1.get(role, {}).get("write"),
                            f"{role} must read and write permlevel 1")
        self.assertEqual({r for r, p in level1.items() if p.get("read")} & {ACCOUNTANT, "Касир"}, set())
        self.assertTrue(level2.get("Адміністратор", {}).get("read") and level2["Адміністратор"].get("write"))
        self.assertEqual({r for r, p in level2.items() if p.get("read")} - {"Адміністратор"}, set(),
                         "only the administrator reads api_url")

    def test_controller_class(self):
        from beeone_app.core.catalog import HiveFirmCatalog

        try:
            module = importlib.import_module(
                "beeone_app.retail.doctype.fiscal_device_setting.fiscal_device_setting"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"controller module is not implemented: {exc}")
        controller = getattr(module, "FiscalDeviceSetting", None)
        self.assertIsNotNone(controller, "class FiscalDeviceSetting must exist")
        self.assertTrue(issubclass(controller, HiveFirmCatalog))

    # ---------------------------------------------------------------- behavior in practice

    def test_cashier_cannot_read_secrets(self):
        self._ensure_role("Касир")
        self._ensure_role("Керівник")
        device = self._make(license_key="lic-" + frappe.generate_hash(length=8),
                            provider_password="pwd-" + frappe.generate_hash(length=8))
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc(DOCTYPE, device.name)
            doc.check_permission("read")
            doc.apply_fieldlevel_read_permissions()
            data = doc.as_dict()
            self.assertIn("license_key", data, "the manager sees the secret fields (masked)")
            self.assertIn("provider_password", data)
        with self.as_user(["Касир"]):
            doc = frappe.get_doc(DOCTYPE, device.name)
            doc.check_permission("read")
            doc.apply_fieldlevel_read_permissions()
            data = doc.as_dict()
            self.assertEqual(data.get("name"), device.name)
            for fieldname in ("license_key", "provider_password", "provider_login", "kep_setting", "api_url"):
                self.assertNotIn(fieldname, data, f"{fieldname} must not be readable for Касир")
            rows = frappe.get_list(DOCTYPE, filters={"name": device.name}, fields=["name", "title", "provider"])
            self.assertEqual([r["name"] for r in rows], [device.name])

    def test_cashier_cannot_write(self):
        self._ensure_role("Касир")
        device = self._make()
        with self.as_user(["Касир"]):
            doc = frappe.get_doc(DOCTYPE, device.name)
            doc.serial_number = "S" + frappe.generate_hash(length=6)
            with self.assertRaises(frappe.PermissionError):
                doc.save()

    def test_accountant_reads_but_cannot_write(self):
        self._ensure_role(ACCOUNTANT)
        device = self._make()
        with self.as_user([ACCOUNTANT]):
            doc = frappe.get_doc(DOCTYPE, device.name)
            doc.check_permission("read")
            doc.serial_number = "S" + frappe.generate_hash(length=6)
            with self.assertRaises(frappe.PermissionError):
                doc.save()

    def test_manager_can_create(self):
        from beeone_app.tests.factories import make_tag
        from beeone_app.tests.factories.company import make_organization

        self._ensure_role("Керівник")
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' must exist")
        org = make_organization()
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc({
                "doctype": DOCTYPE,
                "title": f"ФП {make_tag()}",
                "organization": org.name,
                "provider": "emulator",
                "fiscal_number": "2" + make_tag(8, "0123456789"),
            })
            doc.insert()
            self.assertTrue(doc.code)
            self.assertLessEqual(len(doc.code), 9)
            self.assertEqual(doc.name, doc.code)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_disabled_mirrors_deletion_mark(self):
        doc = self._make()
        self.assertEqual(int(doc.disabled or 0), 0)
        doc.deletion_mark = 1
        doc.save()
        doc.reload()
        self.assertEqual(int(doc.disabled), 1)
        doc.deletion_mark = 0
        doc.save()
        doc.reload()
        self.assertEqual(int(doc.disabled), 0)

    def test_factory_creates_saved_doc(self):
        first = self._make()
        self.assertTrue(frappe.db.exists(DOCTYPE, first.name))
        self.assertEqual(first.provider, "emulator")
        self.assertTrue(first.fiscal_number.isdigit() and first.fiscal_number.startswith("1"))
        self.assertTrue(first.organization)
        self.assertLessEqual(len(first.code), 9)
        second = self._make()
        self.assertNotEqual(first.name, second.name)
        self.assertNotEqual(first.fiscal_number, second.fiscal_number)
        # Checkbox needs its credentials (docs/роздріб/фіскальні-пристрої.md: «Вкажіть ключ ліцензії» …)
        overridden = self._make(provider="checkbox", serial_number="SN1", license_key="license-SN1",
                                provider_login="cashier1", provider_password="pin-SN1")
        self.assertEqual(overridden.provider, "checkbox")
        self.assertEqual(overridden.serial_number, "SN1")

    # ---------------------------------------------------------------- platform and translations

    def test_desk_registered(self):
        platform = importlib.import_module("beeone_app.retail.platform")
        desk = getattr(platform, "DESK", None)
        self.assertIsInstance(desk, dict, "beeone_app.retail.platform.DESK must be a dict")
        self.assertIn(DOCTYPE, desk_names(desk.get("retail", [])))
        sections = frappe.get_hooks("beeone_sections")
        self.assertTrue(sections, "beeone_sections hook must be registered")

    def test_translations(self):
        import csv

        path = self._app_root() / "retail" / "translations" / "uk.csv"
        with open(path, encoding="utf-8", newline="") as f:
            translations = {row[0].strip(): row[1].strip() for row in csv.reader(f) if len(row) >= 2 and row[0].strip()}
        meta = self._meta()
        self.assertTrue(translations.get(DOCTYPE), "uk.csv must translate the DocType name")
        missing = []
        for field in meta.fields:
            if field.fieldname in ("disabled",) or not field.label:
                continue
            if not translations.get(field.label):
                missing.append(field.label)
        self.assertEqual(missing, [], f"uk.csv must translate labels: {missing}")
