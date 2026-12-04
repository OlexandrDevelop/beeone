# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for CRM-006: Ліди — структура: DocType Lead.

Source of truth: docs/crm/ліди.md (sections «Структура», «Поля», «Табличні частини», «Права»)
and docs/crm/перерахування.md (lead_status).

Differences between tasks/crm/CRM-006 and docs (docs win, see handoff):
- the task says `status` is a Select "за CRM-001": the docs say lead_status = new, in_progress,
  qualified, converted, lost; default `new`, read-only, mandatory.
- the task says `main_phone`/`main_email` are "derived"; the docs: Data(100), not mandatory,
  computed from the contact register (read-only is NOT asserted: docs say they are editable in the card).
- the task says `lead_name`/`code` as a catalog; docs: `code` Data(11) automatic, read-only.
- docs «Права»: read — «Менеджер з продажу», «Керівник»; create/write — the same two roles;
  RLS by responsible is CRM-015 (out of scope), no delete for the sales manager.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

HEADER_FIELDS = [
    "code", "lead_name", "is_company", "contact_name", "position", "main_phone", "main_email",
    "source", "stage", "status", "responsible", "expected_amount", "expected_close_date",
    "interest", "lost_reason", "counterparty", "converted_on", "created_on", "last_activity",
    "comment", "deletion_mark",
]


class TestCrm006LeadStructure(HiveFirmTestCase):
    """DocType Lead according to docs/crm/ліди.md."""

    module = "crm"

    def _json(self) -> dict:
        path = Path(__file__).resolve().parents[2] / "crm" / "doctype" / "lead" / "lead.json"
        self.assertTrue(path.is_file(), f"DocType 'Lead' JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._json().get("fields", []) if f.get("fieldname")}

    def _ok(self, exists: bool, msg: str):
        self.assertTrue(exists, msg)

    # 1
    def test_lead_exact_header_identifiers(self):
        data = self._json()
        self.assertEqual(data.get("name"), "Lead")
        fields = self._fields()
        for fname in HEADER_FIELDS:
            self.assertIn(fname, fields, f"Field '{fname}' must exist per docs/crm/ліди.md")
        for bad in ("title", "contact_person", "phone", "email"):
            self.assertNotIn(bad, fields, f"Surrogate field '{bad}' must not exist")

        types = {
            "code": "Data", "lead_name": "Data", "is_company": "Check", "contact_name": "Data",
            "position": "Data", "main_phone": "Data", "main_email": "Data", "source": "Link",
            "stage": "Link", "status": "Select", "responsible": "Link", "expected_amount": None,
            "expected_close_date": "Date", "interest": "Text", "lost_reason": "Data",
            "counterparty": "Link", "converted_on": "Datetime", "created_on": "Datetime",
            "last_activity": "Datetime", "comment": "Text", "deletion_mark": "Check",
        }
        for fname, ftype in types.items():
            if ftype:
                self.assertEqual(fields[fname].get("fieldtype"), ftype, f"{fname} type")
        lengths = {"code": 11, "lead_name": 150, "contact_name": 150, "position": 100,
                   "main_phone": 100, "main_email": 100, "lost_reason": 250}
        for fname, length in lengths.items():
            self.assertEqual(int(fields[fname].get("length") or 0), length, f"{fname} length")

        # mandatory / conditional
        for fname in ("code", "lead_name", "source", "stage", "status", "responsible", "created_on"):
            self.assertTrue(fields[fname].get("reqd"), f"{fname} must be mandatory")
        for fname in ("is_company", "position", "main_phone", "main_email", "expected_amount",
                      "expected_close_date", "interest", "converted_on", "last_activity",
                      "comment", "deletion_mark"):
            self.assertFalse(fields[fname].get("reqd"), f"{fname} must not be unconditionally mandatory")
        for fname in ("contact_name", "lost_reason", "counterparty"):
            self.assertFalse(fields[fname].get("reqd"), f"{fname} is only conditionally mandatory")
            self.assertTrue(
                fields[fname].get("mandatory_depends_on"),
                f"{fname} must carry mandatory_depends_on (conditional mandatory per docs)",
            )
        self.assertIn("is_company", fields["contact_name"]["mandatory_depends_on"])
        self.assertIn("lost", fields["lost_reason"]["mandatory_depends_on"])
        self.assertIn("converted", fields["counterparty"]["mandatory_depends_on"])

        # read-only per «Доступність»
        for fname in ("code", "status", "converted_on", "created_on", "last_activity", "counterparty"):
            self.assertTrue(fields[fname].get("read_only"), f"{fname} must be read-only")
        for fname in ("lead_name", "source", "responsible"):
            self.assertFalse(fields[fname].get("read_only"), f"{fname} must be editable")

        # expected_amount Decimal(15,2): Currency/Float with precision 2
        amount = fields["expected_amount"]
        self.assertIn(amount.get("fieldtype"), ("Currency", "Float"))
        self.assertEqual(str(amount.get("precision")), "2")

    # 2
    def test_lead_title_and_code(self):
        data = self._json()
        self.assertEqual(data.get("title_field"), "lead_name")
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",")]
        self.assertIn("lead_name", search)
        self.assertEqual(data.get("is_submittable") or 0, 0)
        self.assertNotIn("parent_", " ".join(self._fields()))
        # name is not unique
        self.assertFalse(self._fields()["lead_name"].get("unique"), "lead_name must not be unique")
        self.assertTrue(self._fields()["code"].get("unique") or data.get("autoname") == "field:code")

        mod = importlib.import_module("beeone_app.crm.doctype.lead.lead")
        cls = getattr(mod, "Lead", None)
        self.assertIsNotNone(cls, "Controller class Lead must exist")
        from beeone_app.core.catalog import HiveFirmCatalog
        self.assertTrue(issubclass(cls, HiveFirmCatalog))

    # 3
    def test_lead_source_stage_status(self):
        fields = self._fields()
        self.assertEqual(fields["source"].get("options"), "Lead Source")
        self.assertEqual(fields["stage"].get("options"), "Lead Stage")
        from beeone_app.crm.enums import ENUMS
        expected = [k for k, _label in ENUMS["lead_status"]]
        options = [o.strip() for o in (fields["status"].get("options") or "").splitlines() if o.strip()]
        self.assertEqual(options, expected, "status options must equal CRM-001 lead_status")
        self.assertEqual(fields["status"].get("default"), "new")

    # 4
    def test_lead_employee_reference(self):
        fields = self._fields()
        self.assertEqual(fields["responsible"].get("fieldtype"), "Link")
        self.assertEqual(fields["responsible"].get("options"), "Employee")
        self.assertNotEqual(fields["responsible"].get("options"), "User")

    # 5
    def test_lead_contacts_derived(self):
        fields = self._fields()
        for fname in ("main_phone", "main_email"):
            self.assertFalse(fields[fname].get("reqd"), f"{fname} is computed, not mandatory")
        # no duplicated contact register inside the lead
        for bad in ("contacts", "contact_info", "phones", "emails", "phone_digits"):
            self.assertNotIn(bad, fields)
        self.assertFalse(
            [f for f in self._json().get("fields", []) if f.get("fieldtype") in ("Table", "Table MultiSelect")],
            "contact information is a separate register, not a child table",
        )

    # 6
    def test_lead_expected_conversion_fields(self):
        fields = self._fields()
        self.assertEqual(fields["expected_close_date"]["fieldtype"], "Date")
        self.assertEqual(fields["lost_reason"]["fieldtype"], "Data")
        self.assertEqual(int(fields["lost_reason"]["length"]), 250)
        self.assertEqual(fields["counterparty"]["fieldtype"], "Link")
        self.assertEqual(fields["counterparty"]["options"], "Counterparty")
        for fname in ("converted_on", "created_on", "last_activity"):
            self.assertEqual(fields[fname]["fieldtype"], "Datetime")
        self.assertTrue(fields["is_company"].get("default") in (None, "", "0", 0))

    # 7
    def test_lead_no_child_tables(self):
        data = self._json()
        self.assertFalse([f for f in data.get("fields", []) if f.get("fieldtype") in ("Table", "Table MultiSelect")])
        self.assertFalse(data.get("istable"), "Lead is not a child table")

    # 8
    def test_lead_factory_and_desk(self):
        from beeone_app.crm.platform import DESK
        self.assertIn("Lead", desk_names(DESK["crm"]))
        try:
            from beeone_app.tests.factories.crm import make_lead
        except ImportError as exc:
            self.fail(f"Factory make_lead is missing: {exc}")
        a = make_lead()
        b = make_lead()
        self.assertEqual(a.doctype, "Lead")
        self.assertNotEqual(a.name, b.name)
        self.assertTrue(a.code and len(a.code) <= 11)
        self.assertEqual(a.status, "new")
        self.assertTrue(frappe.db.exists("Employee", a.responsible))
        self.assertTrue(frappe.db.exists("Lead Source", a.source))
        self.assertTrue(frappe.db.exists("Lead Stage", a.stage))
        self.assertTrue(a.created_on)
        # lead_name is not unique
        c = make_lead(lead_name=a.lead_name)
        self.assertEqual(c.lead_name, a.lead_name)
        self.assertNotEqual(c.name, a.name)

    # 9 — permissions in json
    def test_lead_permissions_configuration(self):
        perms = {p["role"]: p for p in self._json().get("permissions", [])}
        for role in ("Менеджер з продажу", "Керівник"):
            self.assertIn(role, perms)
            for right in ("read", "write", "create"):
                self.assertTrue(perms[role].get(right), f"{role} must have {right}")
        for role in ("Комірник", "Закупівельник", "Бухгалтер"):
            self.assertNotIn(role, perms, f"{role} has no access to Lead per docs «Права»")
        self.assertFalse(perms["Менеджер з продажу"].get("delete"))

    # 10 — real actions under roles
    def test_lead_role_actions_runtime(self):
        from beeone_app.tests.factories.crm import make_lead
        existing = make_lead()
        foreign = make_lead()
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc("Lead", existing.name)
            doc.comment = f"head {make_tag()}"
            doc.save()
            self.assertTrue(frappe.get_list("Lead", filters={"name": existing.name}))
        with self.as_user(["Менеджер з продажу"]):
            # RLS by «Відповідальний» (docs/crm/ліди.md, «Права»): the manager is the employee responsible for the lead
            frappe.db.set_value("Employee", existing.responsible, "user", frappe.session.user)
            self.assertTrue(frappe.has_permission("Lead", "read", doc=existing.name))
            self.assertTrue(frappe.has_permission("Lead", "create"))
            self.assertTrue(frappe.has_permission("Lead", "write", doc=existing.name))
            self.assertFalse(frappe.has_permission("Lead", "read", doc=foreign.name))
        with self.as_user(["Комірник"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list("Lead", limit_page_length=1)
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Lead", existing.name).check_permission("read")
            self.assertFalse(frappe.has_permission("Lead", "create"))

    # 11
    def test_lead_translations_uk(self):
        path = Path(__file__).resolve().parents[2] / "crm" / "translations" / "uk.csv"
        with path.open(encoding="utf-8") as stream:
            tr = {r[0].strip(): r[1].strip() for r in csv.reader(stream) if len(r) >= 2 and r[0].strip()}
        for key in ("Lead Name", "Is Company", "Contact Name", "Main Phone", "Main Email",
                    "Expected Amount", "Expected Close Date", "Interest", "Lost Reason",
                    "Converted On", "Created On", "Last Activity"):
            self.assertIn(key, tr, f"uk.csv must translate '{key}'")
