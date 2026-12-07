# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Contract tests for DocType POS Shift (ROZ-004).

Single source of truth: docs/роздріб/зміна.md
Sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права.

Task specification vs docs:
- the specification and the docs both name the role «Бухгалтер»; the application role of an accountant is
  «Бухгалтер-обліковець», so the reading right is checked for that role.
- names are unique in the whole database: the numbering rule is made for a fresh organization and the check is
  on the prefix «ЗМ», not on a fixed counter.
- the formulas of `expected_cash` / `cash_difference` and the checks of the docs belong to ROZ-050…ROZ-059.
"""

import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tests.base import BeeOneTestCase, desk_names

DOCTYPE = "POS Shift"
ACCOUNTANT = "Бухгалтер-обліковець"
CASHIER = "Касир"
HEAD = "Керівник"
ADMIN = "Адміністратор"
MONEY = ("sell_cash", "sell_card", "return_cash", "return_card", "service_in", "service_out",
         "expected_cash", "counted_cash", "cash_difference")

# fieldname -> (fieldtype, options or None, length or None, reqd)
EXPECTED_FIELDS = {
    "posting_date": ("Date", None, None, True),
    "posting_time": ("Time", None, None, True),
    "organization": ("Link", "Organization", None, True),
    "pos_register": ("Link", "POS Register", None, True),
    "store": ("Link", "Business Unit", None, True),
    "cashier": ("Link", "User", None, True),
    "shift_state": ("Select", None, None, True),
    "shift_id": ("Data", None, 40, False),
    "closed_at": ("Datetime", None, None, False),
    "z_report_no": ("Data", None, 40, False),
    "opening_cash": ("Currency", None, None, True),
    "sell_cash": ("Currency", None, None, False),
    "sell_card": ("Currency", None, None, False),
    "return_cash": ("Currency", None, None, False),
    "return_card": ("Currency", None, None, False),
    "service_in": ("Currency", None, None, False),
    "service_out": ("Currency", None, None, False),
    "receipts_count": ("Int", None, None, False),
    "returns_count": ("Int", None, None, False),
    "expected_cash": ("Currency", None, None, False),
    "counted_cash": ("Currency", None, None, False),
    "cash_difference": ("Currency", None, None, False),
    "fiscal_mode": ("Select", None, None, True),
    "retail_report": ("Data", None, 140, False),
    "provider_message": ("Text", None, None, False),
    "comment": ("Text", None, None, False),
    "deletion_mark": ("Check", None, None, False),
}


class TestRoz004PosShiftStructure(BeeOneTestCase):
    """POS Shift: structure, numbering, rights, factories, desk."""

    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_beeone_settings

        # a register needs retail; its contract factory takes a foreign settlement currency
        make_beeone_settings(use_retail=1, use_multi_currency=1)

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _meta(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' must exist")
        return frappe.get_meta(DOCTYPE)

    def _factory(self, name, **values):
        try:
            module = importlib.import_module("beeone_app.tests.factories.retail")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"beeone_app.tests.factories.retail is not importable: {exc}")
        factory = getattr(module, name, None)
        if factory is None:
            self.fail(f"Factory {name} is not implemented in beeone_app.tests.factories.retail")
        return factory(**values)

    def _ensure_role(self, role: str):
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)

    def _closed_source(self):
        """One open shift per register (docs/роздріб/зміна.md «На касі уже відкрито зміну»): the source shift is closed, and
        closed (08:30) before the new one opens (09:00) — «Дата відкриття раніше за закриття попередньої зміни»."""
        return self._factory("make_closed_pos_shift", closed_at=f"{frappe.utils.today()} 08:30:00")

    def _values(self, source) -> dict:
        return {
            "doctype": DOCTYPE,
            "posting_date": frappe.utils.today(),
            "posting_time": "09:00:00",
            "organization": source.organization,
            "pos_register": source.pos_register,
            "store": source.store,
            "cashier": source.cashier,
            "opening_cash": 0,
        }

    # ---------------------------------------------------------------- structure

    def test_header_fields(self):
        meta = self._meta()
        self.assertEqual(str(meta.module).strip().lower(), "retail")
        # the shift is shown by its number (docs «Номер» `name`); the platform takes `name` when title_field is empty
        self.assertEqual(meta.get_title_field(), "number")  # T-2739
        self.assertFalse(meta.istable)
        self.assertFalse(meta.issingle)
        for fieldname, (fieldtype, options, length, reqd) in EXPECTED_FIELDS.items():
            field = meta.get_field(fieldname)
            self.assertIsNotNone(field, f"Field '{fieldname}' must exist")
            self.assertEqual(field.fieldtype, fieldtype, f"Field '{fieldname}' must be {fieldtype}")
            self.assertEqual(bool(field.reqd), reqd, f"Field '{fieldname}' reqd must be {reqd}")
            if options:
                self.assertEqual(field.options, options, f"Field '{fieldname}' must link to {options}")
            if length is not None:
                self.assertEqual(int(field.length or 0), length, f"Field '{fieldname}' length must be {length}")

    def test_select_options(self):
        from beeone_app.retail.enums import FISCAL_MODE, SHIFT_STATE

        meta = self._meta()
        for fieldname, enum in (("shift_state", SHIFT_STATE), ("fiscal_mode", FISCAL_MODE)):
            options = [o.strip() for o in (meta.get_field(fieldname).options or "").split("\n") if o.strip()]
            self.assertEqual(options, [key for key, _label in enum], f"{fieldname} options")

    def test_calculated_fields_read_only(self):
        meta = self._meta()
        for fieldname in ("expected_cash", "cash_difference"):
            self.assertTrue(meta.get_field(fieldname).read_only, f"{fieldname} is calculated: read-only")

    def test_not_submittable(self):
        self.assertEqual(int(self._meta().is_submittable or 0), 0)

    def test_controller_class(self):
        from beeone_app.core.document import BeeOneDocument

        try:
            module = importlib.import_module("beeone_app.retail.doctype.pos_shift.pos_shift")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"controller module is not implemented: {exc}")
        controller = getattr(module, "POSShift", None)
        self.assertIsNotNone(controller, "class POSShift must exist")
        self.assertTrue(issubclass(controller, BeeOneDocument))

    def test_permissions_configuration(self):
        path = self._app_root() / "retail" / "doctype" / "pos_shift" / "pos_shift.json"
        self.assertTrue(path.is_file(), f"{path} must exist")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data.get("autoname"), "numbering")
        by_role = {p["role"]: p for p in data.get("permissions", []) if p.get("role") and not int(p.get("permlevel") or 0)}
        for role in (CASHIER, HEAD):
            for right in ("read", "create", "write"):
                self.assertTrue(by_role.get(role, {}).get(right), f"{role} must have {right}")
        self.assertTrue(by_role.get(ACCOUNTANT, {}).get("read"), f"{ACCOUNTANT} must read")
        for right in ("write", "create"):
            self.assertFalse(by_role[ACCOUNTANT].get(right), f"{ACCOUNTANT} must not {right}")
        for right in ("read", "write"):
            self.assertTrue(by_role.get(ADMIN, {}).get(right), f"{ADMIN} must have {right}")

    # ---------------------------------------------------------------- behavior in practice

    def test_default_state_open_and_mode_online(self):
        source = self._closed_source()
        doc = frappe.get_doc(self._values(source))
        doc.insert(ignore_permissions=True)
        doc.reload()
        self.assertEqual(doc.shift_state, "open")
        self.assertEqual(doc.fiscal_mode, "online")
        self.assertEqual(int(doc.deletion_mark or 0), 0)

    def test_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_numbering_setting, make_organization, make_user
        from beeone_app.tests.factories.retail import make_pos_register

        organization = make_organization().name
        make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix="ЗМ",
            digits=8,
            scope_chars=0,
            reset="yearly",
        )
        user = make_user(roles=[CASHIER]).name
        register = make_pos_register(organization=organization, cashiers=[{"user": user}])
        shift = self._factory("make_pos_shift", pos_register=register.name)
        self.assertEqual(shift.organization, organization)
        self.assertTrue(shift.name.startswith(f"{shift.number}-") and len(shift.number) == 11, shift.name)  # T-2739: як у 1С
        self.assertLessEqual(len(shift.name), 20)

    def test_roles(self):
        self._ensure_role(CASHIER)
        self._ensure_role(ACCOUNTANT)
        source = self._closed_source()
        with self.as_user([CASHIER]):
            doc = frappe.get_doc(self._values(source))
            doc.insert()
            self.assertTrue(doc.name)
            created = doc.name
        self.assertTrue(frappe.db.exists(DOCTYPE, created))
        with self.as_user([ACCOUNTANT]):
            doc = frappe.get_doc(DOCTYPE, source.name)
            doc.check_permission("read")
            doc.comment = "Зміна " + frappe.generate_hash(length=6)
            with self.assertRaises(frappe.PermissionError):
                doc.save()

    def test_head_can_create(self):
        self._ensure_role(HEAD)
        source = self._closed_source()
        with self.as_user([HEAD]):
            doc = frappe.get_doc(self._values(source))
            doc.insert()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    # ---------------------------------------------------------------- factories

    def test_factory_open_shift(self):
        shift = self._factory("make_pos_shift")
        self.assertTrue(frappe.db.exists(DOCTYPE, shift.name))
        self.assertEqual(shift.shift_state, "open")
        self.assertEqual(float(shift.opening_cash or 0), 0)
        register = frappe.get_doc("POS Register", shift.pos_register)
        self.assertEqual(shift.store, register.store)
        self.assertEqual(shift.organization, register.organization)
        self.assertIn(shift.cashier, [row.user for row in register.cashiers])
        other = self._factory("make_pos_shift")
        self.assertNotEqual(shift.name, other.name)
        overridden = self._factory("make_pos_shift", opening_cash=100)
        self.assertEqual(float(overridden.opening_cash), 100)

    def test_factory_closed_shift(self):
        shift = self._factory("make_closed_pos_shift")
        shift.reload()
        self.assertEqual(shift.shift_state, "closed")
        self.assertTrue(shift.z_report_no)
        self.assertLessEqual(len(shift.z_report_no), 40)

    # ---------------------------------------------------------------- platform and translations

    def test_desk_but_not_posted_editable(self):
        platform = importlib.import_module("beeone_app.retail.platform")
        desk = getattr(platform, "DESK", None)
        self.assertIsInstance(desk, dict)
        self.assertIn(DOCTYPE, desk_names(desk.get("retail", [])))
        self.assertIn("POS Register", desk_names(desk.get("retail", [])), "the earlier registration stays")
        self.assertNotIn(DOCTYPE, getattr(platform, "POSTED_EDITABLE", []))
        from beeone_app.core.platform import get_posted_editable

        self.assertNotIn(DOCTYPE, get_posted_editable())

    def test_translations(self):
        import csv

        path = self._app_root() / "retail" / "translations" / "uk.csv"
        with open(path, encoding="utf-8", newline="") as f:
            translations = {row[0].strip(): row[1].strip() for row in csv.reader(f) if len(row) >= 2 and row[0].strip()}
        meta = self._meta()
        missing = [] if translations.get(DOCTYPE) else [DOCTYPE]
        for field in meta.fields:
            if field.label and not translations.get(field.label):
                missing.append(field.label)
        self.assertEqual(missing, [], f"uk.csv must translate: {missing}")
