# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""FIN-001: Period Lock structure.

Source of truth is docs/фінанси/заборона-редагування.md. The task spec also lists the
fields `comment` and `deletion_mark` and the `beeone_lock_date` hook; the docs have none
of them (the platform reads Period Lock records itself), so the tests do not require them.
"""

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.tests.base import HiveFirmTestCase

FINANCE = Path(__file__).resolve().parents[2] / "finance"


def _load(folder):
    path = FINANCE / "doctype" / folder / f"{folder}.json"
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


class TestFin001PeriodLockStructure(HiveFirmTestCase):
    def test_doctype_files_in_finance_module(self):
        for doctype, folder in (("Period Lock", "period_lock"), ("Period Lock Role", "period_lock_role")):
            with self.subTest(doctype=doctype):
                meta = _load(folder)
                self.assertEqual(meta.get("name"), doctype)
                self.assertEqual(str(meta.get("module")).strip().lower(), "finance")
        self.assertEqual(int(_load("period_lock_role").get("istable") or 0), 1)

    def test_controller_class(self):
        module = importlib.import_module("beeone_app.finance.doctype.period_lock.period_lock")
        self.assertTrue(issubclass(module.PeriodLock, HiveFirmCatalog))

    def test_doctype_exists_with_fields(self):
        meta = frappe.get_meta("Period Lock")
        expected = {
            "organization_type": "Link",
            "organization": "Dynamic Link",
            "lock_date": "Date",
            "roles": "Table",
        }
        for fieldname, fieldtype in expected.items():
            with self.subTest(fieldname=fieldname):
                field = meta.get_field(fieldname)
                self.assertIsNotNone(field)
                self.assertEqual(field.fieldtype, fieldtype)
        self.assertEqual(meta.get_field("organization_type").options, "DocType")
        self.assertEqual(meta.get_field("organization").options, "organization_type")
        self.assertEqual(meta.get_field("roles").options, "Period Lock Role")
        self.assertEqual(int(meta.get_field("lock_date").reqd or 0), 1)
        self.assertEqual(int(meta.get_field("organization_type").reqd or 0), 1)
        self.assertEqual(int(meta.get_field("organization").reqd or 0), 0)
        self.assertEqual(int(meta.get_field("roles").reqd or 0), 0)

    def test_organization_type_is_service_field(self):
        field = frappe.get_meta("Period Lock").get_field("organization_type")
        self.assertTrue(int(field.hidden or 0) or int(field.read_only or 0))

    def test_roles_table_structure(self):
        meta = frappe.get_meta("Period Lock Role")
        self.assertEqual(int(meta.istable or 0), 1)
        role = meta.get_field("role")
        self.assertEqual(role.fieldtype, "Link")
        self.assertEqual(role.options, "Role")
        self.assertEqual(int(role.reqd or 0), 1)

    def test_lock_date_required(self):
        from beeone_app.tests.factories.company import make_organization

        doc = frappe.get_doc({"doctype": "Period Lock", "organization": make_organization().name})
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)

    def test_factory_make_period_lock(self):
        from beeone_app.tests.factories.finance import make_period_lock

        doc = make_period_lock()
        self.assertEqual(doc.doctype, "Period Lock")
        self.assertTrue(frappe.db.exists("Period Lock", doc.name))
        self.assertTrue(doc.organization)
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertEqual(doc.organization_type, "Organization")
        self.assertTrue(doc.lock_date)
        other = make_period_lock()
        self.assertNotEqual(doc.name, other.name)
        self.assertNotEqual(doc.organization, other.organization)

    def test_factory_accepts_overrides(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.finance import make_period_lock

        organization = make_organization().name
        doc = make_period_lock(
            organization=organization,
            lock_date="2026-03-31",
            roles=[{"role": "Керівник"}],
        )
        self.assertEqual(doc.organization, organization)
        self.assertEqual(str(doc.lock_date), "2026-03-31")
        saved = frappe.get_doc("Period Lock", doc.name)
        self.assertEqual([row.role for row in saved.roles], ["Керівник"])

    def test_rights_admin_and_lead(self):
        from beeone_app.tests.factories.finance import make_period_lock

        doc = make_period_lock()
        for role in ("Керівник", "Адміністратор"):
            with self.as_user([role]):
                for ptype in ("read", "write", "create", "delete"):
                    with self.subTest(role=role, ptype=ptype):
                        self.assertTrue(frappe.has_permission("Period Lock", ptype))
                frappe.get_doc("Period Lock", doc.name).check_permission("write")

    def test_other_roles_read_only(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.finance import make_period_lock

        doc = make_period_lock()
        organization = make_organization().name
        with self.as_user(["Закупівельник"]):
            self.assertTrue(frappe.has_permission("Period Lock", "read"))
            frappe.get_doc("Period Lock", doc.name).check_permission("read")
            for ptype in ("write", "create", "delete"):
                with self.subTest(ptype=ptype):
                    self.assertFalse(frappe.has_permission("Period Lock", ptype))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Period Lock",
                    "organization": organization,
                    "lock_date": "2026-01-31",
                }).insert()

    def test_accountant_reads(self):
        from beeone_app.tests.factories.finance import make_period_lock

        doc = make_period_lock()
        with self.as_user(["Бухгалтер-обліковець"]):
            self.assertTrue(frappe.has_permission("Period Lock", "read"))
            frappe.get_doc("Period Lock", doc.name).check_permission("read")
            self.assertFalse(frappe.has_permission("Period Lock", "delete"))

    def test_platform_registration(self):
        from beeone_app.finance.platform import DESK

        self.assertIn("Period Lock", desk_names(DESK["finance"]))
        for existing in ("Business Line", "Income Expense Item", "Management Account", "Month Closing"):
            self.assertIn(existing, desk_names(DESK["finance"]))

    def test_translations(self):
        path = FINANCE / "translations" / "uk.csv"
        rows = {line.split(",", 1)[0] for line in path.read_text(encoding="utf-8").splitlines() if line}
        for key in ("Period Lock", "Period Lock Role"):
            with self.subTest(key=key):
                self.assertIn(key, rows)
