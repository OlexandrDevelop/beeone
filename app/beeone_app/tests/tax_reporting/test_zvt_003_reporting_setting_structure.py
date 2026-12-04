# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for DocType Reporting Setting structure (ZVT-003).

Single source of truth:
- docs/звітність/налаштування-подання.md
- docs/звітність/перерахування.md
Sections: Призначення; Структура; Поля; Табличні частини; Поведінка полів; Права.

The task specification lists other field names (dps_code, key_provider, certificate_path,
is_test_mode); docs/ wins, so the tests follow the docs (tax_office_code, provider, ...).
"""

import csv
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase


DOCTYPE = "Reporting Setting"

# docs fieldname -> (fieldtype, length or None)
EXPECTED_FIELDS = {
    "code": ("Data", 9),
    "title": ("Data", 100),
    "organization": ("Link", None),
    "tax_office_code": ("Data", 4),
    "tax_office_name": ("Data", 250),
    "provider": ("Select", None),
    "certificate_holder": ("Data", 250),
    "certificate_code": ("Data", 10),
    "certificate_valid_from": ("Date", None),
    "certificate_valid_to": ("Date", None),
    "certificate_issuer": ("Data", 250),
    "key_file_name": ("Data", 250),
    "key_data": ("Password", None),
    "key_password": ("Password", None),
    "sign_level": ("Select", None),
    "ca_mode": ("Select", None),
    "dps_environment": ("Select", None),
    "api_url": ("Data", 250),
    "dps_encrypt": ("Check", None),
    "dps_certificate": ("Text", None),
    "api_key": ("Password", None),
    "contact_email": ("Data", 100),
    "contact_phone": ("Data", 20),
    "eusign_available": ("Check", None),
    "last_key_check": ("Datetime", None),
    "disabled": ("Check", None),
    "signers": ("Table", None),
}

REQUIRED = ["code", "title", "organization", "tax_office_code", "provider", "sign_level", "ca_mode", "dps_environment"]
SECRETS = ["key_data", "key_password", "api_key"]
READONLY = [
    "code", "title", "certificate_holder", "certificate_code", "certificate_valid_from",
    "certificate_valid_to", "certificate_issuer", "key_file_name", "eusign_available", "last_key_check",
]

ENUM_OPTIONS = {
    "provider": ["iit_eusign", "test", "other", "dstu_server"],
    "sign_level": ["cades_bes", "cades_t"],
    "ca_mode": ["online", "offline"],
    "dps_environment": ["production", "staging", "sandbox"],
}


def _options(field) -> list[str]:
    return [o.strip() for o in (field.options or "").splitlines() if o.strip()]


class TestZvt003ReportingSettingStructure(HiveFirmTestCase):
    """Reporting Setting: structure, validations, rights, factory."""

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _factory_module(self):
        try:
            return importlib.import_module("beeone_app.tests.factories.tax_reporting")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"beeone_app.tests.factories.tax_reporting is not importable: {exc}")

    def _make(self, **values):
        module = self._factory_module()
        factory = getattr(module, "make_reporting_setting", None)
        if factory is None:
            self.fail("Factory make_reporting_setting is not implemented in beeone_app.tests.factories.tax_reporting")
        return factory(**values)

    def _make_org(self):
        from beeone_app.tests.factories.company import make_organization

        return make_organization()

    def _load_json(self) -> dict:
        path = self._app_root() / "tax_reporting" / "doctype" / "reporting_setting" / "reporting_setting.json"
        self.assertTrue(path.is_file(), f"{path} must exist")
        return json.loads(path.read_text(encoding="utf-8"))

    def _uk_translations(self) -> dict[str, str]:
        csv_path = self._app_root() / "tax_reporting" / "translations" / "uk.csv"
        translations = {}
        with open(csv_path, encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _meta(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' must exist")
        return frappe.get_meta(DOCTYPE)

    # ---------------------------------------------------------------- structure

    def test_reporting_setting_fields(self):
        """Поля: ідентифікатори, типи, довжини, обов'язковість — за docs/звітність/налаштування-подання.md."""
        meta = self._meta()
        self.assertEqual(str(meta.module).strip().lower().replace(" ", "_"), "tax_reporting")
        self.assertEqual(meta.title_field, "title")
        self.assertFalse(meta.issingle, "one record per organization: not a Single DocType")
        self.assertFalse(meta.istable)
        self.assertFalse(meta.is_submittable)

        for fieldname, (fieldtype, length) in EXPECTED_FIELDS.items():
            field = meta.get_field(fieldname)
            self.assertIsNotNone(field, f"Field '{fieldname}' must exist")
            self.assertEqual(field.fieldtype, fieldtype, f"Field '{fieldname}' must be {fieldtype}")
            if length is not None:
                self.assertEqual(int(field.length or 0), length, f"Field '{fieldname}' length must be {length}")

        for fieldname in REQUIRED:
            self.assertTrue(meta.get_field(fieldname).reqd, f"Field '{fieldname}' must be mandatory")

        org = meta.get_field("organization")
        self.assertEqual(org.options, "Organization")
        self.assertTrue(org.unique, "organization must be unique (one setting per organization)")
        self.assertEqual(meta.get_field("signers").options, "Reporting Setting Signer")

        # names from the task specification that docs do not know must not appear
        for stale in ("dps_code", "key_provider", "certificate_path", "is_test_mode", "deletion_mark"):
            self.assertIsNone(meta.get_field(stale), f"Field '{stale}' is not in the docs and must not exist")

    def test_reporting_setting_enums(self):
        """Select-поля мають значення перерахувань ZVT-001 (ідентифікатори)."""
        meta = self._meta()
        for fieldname, expected in ENUM_OPTIONS.items():
            options = _options(meta.get_field(fieldname))
            self.assertEqual(sorted(options), sorted(expected), f"{fieldname} options must be {expected}, got {options}")

    def test_reporting_setting_signers_table(self):
        """ТЧ «Уповноважені підписанти»: employee, role, certificate_code — обов'язкові."""
        self.assertTrue(frappe.db.exists("DocType", "Reporting Setting Signer"), "child DocType must exist")
        meta = frappe.get_meta("Reporting Setting Signer")
        self.assertTrue(meta.istable)
        employee = meta.get_field("employee")
        role = meta.get_field("role")
        code = meta.get_field("certificate_code")
        self.assertIsNotNone(employee, "Field 'employee' must exist")
        self.assertIsNotNone(role, "Field 'role' must exist")
        self.assertIsNotNone(code, "Field 'certificate_code' must exist")
        self.assertEqual(employee.fieldtype, "Link")
        self.assertEqual(role.fieldtype, "Select")
        self.assertEqual(sorted(_options(role)), sorted(["Керівник", "Головний бухгалтер", "ФОП"]))
        self.assertEqual(code.fieldtype, "Data")
        self.assertEqual(int(code.length or 0), 10)
        for field in (employee, role, code):
            self.assertTrue(field.reqd, f"Field '{field.fieldname}' must be mandatory")

    def test_reporting_setting_secrets_and_readonly(self):
        """Секрети — Password з рівнем прав 1; службові поля й дані з ключа — лише читання."""
        meta = self._meta()
        for fieldname in SECRETS:
            field = meta.get_field(fieldname)
            self.assertEqual(field.fieldtype, "Password", f"{fieldname} must be Password")
            self.assertEqual(int(field.permlevel or 0), 1, f"{fieldname} must have permlevel 1")
        for fieldname in READONLY:
            self.assertTrue(meta.get_field(fieldname).read_only, f"{fieldname} must be read-only")

    def test_reporting_setting_permissions_configuration(self):
        """Права в JSON: читання — Бухгалтер, Керівник; створення — Адміністратор, Керівник, Головний бухгалтер."""
        perms = [p for p in self._load_json().get("permissions", []) if p.get("role")]
        level0 = {p["role"]: p for p in perms if int(p.get("permlevel") or 0) == 0}
        for role in ("Бухгалтер", "Керівник"):
            self.assertTrue(level0.get(role, {}).get("read"), f"{role} must read")
        self.assertFalse(level0.get("Бухгалтер", {}).get("write"), "Бухгалтер must not write")
        self.assertFalse(level0.get("Бухгалтер", {}).get("create"), "Бухгалтер must not create")
        for role in ("Адміністратор", "Керівник", "Головний бухгалтер"):
            self.assertTrue(level0.get(role, {}).get("create"), f"{role} must create")
            self.assertTrue(level0.get(role, {}).get("write"), f"{role} must write")
        self.assertFalse(level0.get("Касир", {}).get("read"), "Касир must not read")
        # secrets: nobody of the plain readers has permlevel 1 read
        level1_readers = {p["role"] for p in perms if int(p.get("permlevel") or 0) == 1 and p.get("read")}
        self.assertNotIn("Бухгалтер", level1_readers, "Бухгалтер must not read secrets (permlevel 1)")

    def test_reporting_setting_platform_desk_and_translations(self):
        """DESK підсистеми й переклади нових рядків."""
        from beeone_app.tests.base import desk_names
        platform = importlib.import_module("beeone_app.tax_reporting.platform")
        for section in ("vat",):
            self.assertIn(DOCTYPE, desk_names(platform.DESK.get(section, [])), f"{DOCTYPE} must be in DESK['{section}']")
        translations = self._uk_translations()
        for source in (DOCTYPE, "Reporting Setting Signer"):
            self.assertTrue(translations.get(source), f"uk.csv must translate '{source}'")

    def test_reporting_setting_controller(self):
        """Клас контролера ReportingSetting існує й успадковує Document."""
        from frappe.model.document import Document

        try:
            module = importlib.import_module(
                "beeone_app.tax_reporting.doctype.reporting_setting.reporting_setting"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"controller module not importable: {exc}")
        controller = getattr(module, "ReportingSetting", None)
        self.assertIsNotNone(controller, "class ReportingSetting must exist")
        self.assertTrue(issubclass(controller, Document))

    # ---------------------------------------------------------------- factory & behavior

    def test_factory_make_setting(self):
        """Фабрика створює налаштування; код ≤ 9 символів і найменування генеруються."""
        org = self._make_org()
        doc = self._make(organization=org.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.organization, org.name)
        self.assertTrue(doc.code, "code is generated automatically")
        self.assertLessEqual(len(doc.code), 9)
        self.assertTrue((doc.title or "").startswith("Подання"), f"title must be 'Подання {{організація}}', got {doc.title!r}")
        self.assertLessEqual(len(doc.title), 100)

        # idempotent on a shared stack: the second call gets another organization and another code
        other = self._make()
        self.assertNotEqual(other.organization, doc.organization)
        self.assertNotEqual(other.code, doc.code)

    def test_one_setting_per_organization(self):
        """Одна організація — одне налаштування."""
        org = self._make_org()
        self._make(organization=org.name)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._make(organization=org.name)
        self.assertIn("налаштування подання вже існує", str(ctx.exception))

    def test_tax_office_code_four_digits(self):
        """«Код контролюючого органу має містити 4 цифри»."""
        for bad in ("123", "12345", "12a4"):
            with self.assertRaises(frappe.ValidationError, msg=f"tax_office_code {bad!r} must be rejected"):
                self._make(tax_office_code=bad)
        doc = self._make(tax_office_code="2600")
        self.assertEqual(doc.tax_office_code, "2600")

    def test_api_url_rules(self):
        """api_url: обов'язкова для «Тестове»; https і домен .gov.ua."""
        with self.assertRaises(frappe.ValidationError, msg="staging requires api_url"):
            self._make(dps_environment="staging", api_url="")
        for bad in ("http://test.tax.gov.ua", "https://example.com", "https://gov.ua.evil.com"):
            with self.assertRaises(frappe.ValidationError, msg=f"api_url {bad!r} must be rejected"):
                self._make(dps_environment="staging", api_url=bad)
        doc = self._make(dps_environment="staging", api_url="https://test.tax.gov.ua")
        self.assertEqual(doc.api_url, "https://test.tax.gov.ua")

    def test_contact_email_format(self):
        """Формат e-mail контактної особи перевіряється."""
        with self.assertRaises(frappe.ValidationError):
            self._make(contact_email="not-an-email")
        doc = self._make(contact_email="report@example.com")
        self.assertEqual(doc.contact_email, "report@example.com")

    def test_organization_readonly_after_first_save(self):
        """Організацію після першого запису змінити не можна."""
        doc = self._make()
        doc.organization = self._make_org().name
        with self.assertRaises(frappe.ValidationError):
            doc.save()

    # ---------------------------------------------------------------- rights in practice

    def test_role_actions_in_practice(self):
        """Реальні дії: Головний бухгалтер і Керівник створюють, Бухгалтер лише читає, Касир без доступу."""
        self._factory_module()._ensure_roles()
        existing = self._make()

        with self.as_user(["Бухгалтер"]):
            fetched = frappe.get_doc(DOCTYPE, existing.name)
            self.assertEqual(fetched.organization, existing.organization)
            fetched.contact_phone = "0441234567"
            with self.assertRaises(frappe.PermissionError, msg="Бухгалтер must not write"):
                fetched.save()
            # secrets are stripped for a reader without permlevel 1
            readable = frappe.get_doc(DOCTYPE, existing.name)
            readable.apply_fieldlevel_read_permissions()
            for fieldname in SECRETS:
                self.assertFalse(readable.get(fieldname), f"{fieldname} must not be readable for Бухгалтер")

        for role in ("Головний бухгалтер", "Керівник"):
            org = self._make_org()
            with self.as_user([role]):
                doc = frappe.get_doc({
                    "doctype": DOCTYPE,
                    "organization": org.name,
                    "tax_office_code": "2600",
                    "provider": "iit_eusign",
                    "sign_level": "cades_t",
                    "ca_mode": "online",
                    "dps_environment": "production",
                })
                doc.insert()
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

        with self.as_user(["Бухгалтер"]):
            doc = frappe.get_doc({
                "doctype": DOCTYPE,
                "organization": existing.organization,
                "tax_office_code": "2600",
                "provider": "iit_eusign",
                "sign_level": "cades_t",
                "ca_mode": "online",
                "dps_environment": "production",
            })
            with self.assertRaises(frappe.PermissionError):
                doc.insert()

        with self.as_user(["Касир"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, existing.name)
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list(DOCTYPE)
