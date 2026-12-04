# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""FIN-002: Month Closing structure.

Source of truth is docs/фінанси/закриття-місяця.md. The task spec uses older field names
(period, status, step_id, ...); the tests follow the docs (period_month, closing_state,
step, step_state, severity, document, message).
"""

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.finance import enums
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPES = {
    "Month Closing": "month_closing",
    "Month Closing Step": "month_closing_step",
    "Month Closing Issue": "month_closing_issue",
}


def _options(pairs):
    return [value for value, _label in pairs]


def _load(doctype):
    folder = DOCTYPES[doctype]
    path = Path(__file__).resolve().parents[2] / "finance" / "doctype" / folder / f"{folder}.json"
    assert path.is_file(), f"{doctype} DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _fields(doctype):
    return {f["fieldname"]: f for f in _load(doctype).get("fields", []) if f.get("fieldname")}


def _select(doctype, fieldname):
    raw = _fields(doctype)[fieldname].get("options") or ""
    return [o.strip() for o in str(raw).splitlines() if o.strip()]


class TestFin002MonthClosingStructure(HiveFirmTestCase):
    def test_doctype_exists_submittable(self):
        meta = _load("Month Closing")
        self.assertEqual(meta.get("name"), "Month Closing")
        self.assertEqual(str(meta.get("module")).strip().lower(), "finance")
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "ЗМ-.YYYY.-.#####")
        self.assertTrue(frappe.db.exists("DocType", "Month Closing"))

    def test_base_class(self):
        module = importlib.import_module("beeone_app.finance.doctype.month_closing.month_closing")
        self.assertTrue(issubclass(module.MonthClosing, HiveFirmDocument))

    def test_child_tables_are_child_doctypes_with_controllers(self):
        for doctype, folder in (
            ("Month Closing Step", "month_closing_step"),
            ("Month Closing Issue", "month_closing_issue"),
        ):
            with self.subTest(doctype=doctype):
                self.assertEqual(int(_load(doctype).get("istable") or 0), 1)
                self.assertEqual(str(_load(doctype).get("module")).strip().lower(), "finance")
                importlib.import_module(f"beeone_app.finance.doctype.{folder}.{folder}")
                self.assertTrue(frappe.db.exists("DocType", doctype))

    def test_header_fields_and_types(self):
        fields = _fields("Month Closing")
        expected = {
            "posting_date": "Date",
            "posting_time": "Time",
            "period_month": "Date",
            "organization": "Link",
            "cost_method": "Select",
            "closing_state": "Select",
            "lock_after": "Check",
            "lock_date_target": "Date",
            "transfer_to_ledger": "Check",
            "responsible": "Link",
            "comment": "Text",
            "deletion_mark": "Check",
            "steps": "Table",
            "issues": "Table",
        }
        for fieldname, fieldtype in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertEqual(fields["responsible"].get("options"), "User")
        self.assertEqual(fields["steps"].get("options"), "Month Closing Step")
        self.assertEqual(fields["issues"].get("options"), "Month Closing Issue")

    def test_header_select_options_from_enums(self):
        from beeone_app.company import enums as company_enums

        self.assertEqual(_select("Month Closing", "closing_state"), _options(enums.CLOSING_STATE))
        self.assertEqual(
            _select("Month Closing", "cost_method"),
            _options(company_enums.ENUMS["cost_method"]),
        )

    def test_header_read_only_and_required_flags_in_metadata(self):
        fields = _fields("Month Closing")
        for fieldname in ("organization", "period_month"):
            with self.subTest(required=fieldname):
                self.assertEqual(int(fields[fieldname].get("reqd") or 0), 1)
        for fieldname in (
            "posting_date", "cost_method", "closing_state", "lock_date_target", "responsible",
        ):
            with self.subTest(read_only=fieldname):
                self.assertEqual(int(fields[fieldname].get("read_only") or 0), 1)
        for fieldname in ("comment", "responsible"):
            with self.subTest(optional=fieldname):
                self.assertEqual(int(fields[fieldname].get("reqd") or 0), 0)

    def test_required_fields(self):
        """organization and period_month are mandatory when a document is saved."""
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        for omitted, values in (
            ("organization", {"period_month": "2026-01-01"}),
            ("period_month", {"organization": organization}),
        ):
            with self.subTest(omitted=omitted):
                doc = frappe.get_doc({"doctype": "Month Closing", **values})
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_steps_table_fields(self):
        fields = _fields("Month Closing Step")
        expected = {
            "step": "Select",
            "enabled": "Check",
            "mandatory": "Check",
            "step_state": "Select",
            "started_at": "Datetime",
            "finished_at": "Datetime",
            "message": "Text",
        }
        for fieldname, fieldtype in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        self.assertEqual(_select("Month Closing Step", "step"), _options(enums.CLOSING_STEP))
        self.assertEqual(_select("Month Closing Step", "step_state"), _options(enums.STEP_STATE))
        self.assertEqual(int(fields["step"].get("reqd") or 0), 1)
        for fieldname in ("step", "mandatory", "step_state", "started_at", "finished_at", "message"):
            with self.subTest(read_only=fieldname):
                self.assertEqual(int(fields[fieldname].get("read_only") or 0), 1)

    def test_issues_table_fields(self):
        fields = _fields("Month Closing Issue")
        self.assertEqual(fields["severity"].get("fieldtype"), "Select")
        self.assertEqual(_select("Month Closing Issue", "severity"), ["error", "warning"])
        self.assertEqual(int(fields["severity"].get("reqd") or 0), 1)
        self.assertEqual(fields["message"].get("fieldtype"), "Text")
        self.assertEqual(int(fields["message"].get("reqd") or 0), 1)
        self.assertEqual(fields["document"].get("fieldtype"), "Dynamic Link")
        self.assertEqual(int(fields["document"].get("reqd") or 0), 0)
        # the Dynamic Link points to a sibling field that holds the document type
        type_field = fields["document"].get("options")
        self.assertIn(type_field, fields)
        self.assertIn(fields[type_field].get("fieldtype"), ("Link", "Data"))

    def test_platform_registration(self):
        from beeone_app.finance.platform import DESK, POSTED_EDITABLE

        self.assertIn("Month Closing", POSTED_EDITABLE)
        self.assertIn("Month Closing", desk_names(DESK["finance"]))
        for existing in ("Business Line", "Income Expense Item", "Management Account"):
            self.assertIn(existing, desk_names(DESK["finance"]))

    def test_translations(self):
        path = Path(__file__).resolve().parents[2] / "finance" / "translations" / "uk.csv"
        text = path.read_text(encoding="utf-8")
        rows = {line.split(",", 1)[0] for line in text.splitlines() if line}
        for key in ("Month Closing", "Month Closing Step", "Month Closing Issue"):
            with self.subTest(key=key):
                self.assertIn(key, rows)
        self.assertIn("expense_class", rows)

    def test_factory_make_month_closing(self):
        from beeone_app.tests.factories.finance import make_month_closing

        doc = make_month_closing()
        self.assertEqual(doc.doctype, "Month Closing")
        self.assertTrue(frappe.db.exists("Month Closing", doc.name))
        self.assertTrue(doc.name.startswith("ЗМ-"))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertTrue(doc.organization)
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertEqual(str(doc.period_month)[8:10], "01")
        other = make_month_closing()
        self.assertNotEqual(doc.name, other.name)

    def test_factory_accepts_overrides(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.finance import make_month_closing

        organization = make_organization().name
        doc = make_month_closing(organization=organization, period_month="2026-03-01", comment="x")
        self.assertEqual(doc.organization, organization)
        self.assertEqual(str(doc.period_month), "2026-03-01")
        self.assertEqual(frappe.db.get_value("Month Closing", doc.name, "comment"), "x")

    def test_accountant_full_rights(self):
        from beeone_app.tests.factories.finance import make_month_closing

        doc = make_month_closing()
        with self.as_user(["Бухгалтер-обліковець"]):
            for ptype in ("read", "write", "create", "submit"):
                with self.subTest(ptype=ptype):
                    self.assertTrue(frappe.has_permission("Month Closing", ptype))
            frappe.get_doc("Month Closing", doc.name).check_permission("write")

    def test_manager_full_rights(self):
        from beeone_app.tests.factories.finance import make_month_closing

        doc = make_month_closing()
        with self.as_user(["Керівник"]):
            for ptype in ("read", "write", "create", "submit", "cancel"):
                with self.subTest(ptype=ptype):
                    self.assertTrue(frappe.has_permission("Month Closing", ptype))
            frappe.get_doc("Month Closing", doc.name).check_permission("write")

    def test_other_roles_cannot_write(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.finance import make_month_closing

        make_month_closing()
        organization = make_organization().name
        with self.as_user(["Закупівельник"]):
            self.assertFalse(frappe.has_permission("Month Closing", "write"))
            self.assertFalse(frappe.has_permission("Month Closing", "create"))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Month Closing",
                    "organization": organization,
                    "period_month": "2026-02-01",
                }).insert()
