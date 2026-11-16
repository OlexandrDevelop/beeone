# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for DocType POS Register and its child table «Касири» (ROZ-003).

Single source of truth: docs/роздріб/каси-рро.md
Sections: Призначення; Структура; Поля; Табличні частини; Права.

Task specification vs docs:
- the specification and the docs both name the role «Бухгалтер»; the application role of an
  accountant is «Бухгалтер-обліковець», so the reading right is checked for that role.
- `disabled` is the docs identifier of «Позначка на видалення»; the specification adds
  `deletion_mark` and keeps `disabled` as its mirror (as in ROZ-002): both are checked.
- the docs give the display in the select form as «магазин і провайдер» and search by `title`;
  the specification gives search by `title` only: search fields are checked to contain `title`.
"""

import importlib
import json
from pathlib import Path

import frappe

from hivefirm.tests.base import HiveFirmTestCase


DOCTYPE = "POS Register"
CHILD = "POS Register Cashier"
ACCOUNTANT = "Бухгалтер-обліковець"

# fieldname -> (fieldtype, options or None, length or None)
EXPECTED_FIELDS = {
    "code": ("Data", None, 9),
    "title": ("Data", None, 100),
    "organization": ("Link", "Organization", None),
    "store": ("Link", "Business Unit", None),
    "warehouse": ("Link", "Business Unit", None),
    "fiscal_device": ("Link", "Fiscal Device Setting", None),
    "cash_box": ("Link", "Cash Box", None),
    "currency": ("Link", "Currency", None),
    "price_type": ("Link", "Price Type", None),
    "acquiring_contract": ("Link", "Acquiring Terminal", None),
    "retail_customer": ("Link", "Counterparty", None),
    "retail_contract": ("Link", "Counterparty Contract", None),
    "business_line": ("Link", "Business Line", None),
    "allow_negative_stock": ("Check", None, None),
    "print_receipt": ("Check", None, None),
    "deletion_mark": ("Check", None, None),
    "disabled": ("Check", None, None),
    "cashiers": ("Table", CHILD, None),
}

REQUIRED = [
    "title", "organization", "store", "warehouse", "fiscal_device", "cash_box", "currency",
    "price_type", "retail_customer", "retail_contract", "business_line",
]
READONLY = ["code", "currency", "disabled"]

CHILD_FIELDS = {
    "user": ("Link", "User"),
    "employee": ("Link", "Employee"),
    "can_close_shift": ("Check", None),
    "can_refund": ("Check", None),
}


class TestRoz003PosRegisterStructure(HiveFirmTestCase):
    """POS Register: structure, child table, rights, factory, desk."""

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _meta(self, doctype=DOCTYPE):
        self.assertTrue(frappe.db.exists("DocType", doctype), f"DocType '{doctype}' must exist")
        return frappe.get_meta(doctype)

    def _make(self, **values):
        try:
            module = importlib.import_module("hivefirm.tests.factories.retail")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"hivefirm.tests.factories.retail is not importable: {exc}")
        factory = getattr(module, "make_pos_register", None)
        if factory is None:
            self.fail("Factory make_pos_register is not implemented in hivefirm.tests.factories.retail")
        return factory(**values)

    def _ensure_role(self, role: str):
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)

    def _load_json(self) -> dict:
        path = self._app_root() / "retail" / "doctype" / "pos_register" / "pos_register.json"
        self.assertTrue(path.is_file(), f"{path} must exist")
        return json.loads(path.read_text(encoding="utf-8"))

    # ---------------------------------------------------------------- structure

    def test_header_fields(self):
        meta = self._meta()
        self.assertEqual(str(meta.module).strip().lower(), "retail")
        self.assertEqual(meta.title_field, "title")
        self.assertFalse(meta.is_submittable)
        self.assertFalse(meta.istable)
        self.assertFalse(meta.issingle)
        self.assertEqual(meta.autoname, "field:code")
        for fieldname, (fieldtype, _options, length) in EXPECTED_FIELDS.items():
            field = meta.get_field(fieldname)
            self.assertIsNotNone(field, f"Field '{fieldname}' must exist")
            self.assertEqual(field.fieldtype, fieldtype, f"Field '{fieldname}' must be {fieldtype}")
            if length is not None:
                self.assertEqual(int(field.length or 0), length, f"Field '{fieldname}' length must be {length}")
        for fieldname in REQUIRED:
            self.assertTrue(meta.get_field(fieldname).reqd, f"Field '{fieldname}' must be mandatory")
        for fieldname in ("acquiring_contract", "allow_negative_stock", "print_receipt", "deletion_mark"):
            self.assertFalse(meta.get_field(fieldname).reqd, f"Field '{fieldname}' is optional")
        for fieldname in READONLY:
            self.assertTrue(meta.get_field(fieldname).read_only, f"Field '{fieldname}' must be read-only")
        self.assertTrue(meta.get_field("disabled").hidden, "disabled is hidden (mirror of deletion_mark)")
        self.assertIn("title", [s.strip() for s in (meta.search_fields or "").split(",")])

    def test_link_targets(self):
        meta = self._meta()
        for fieldname, (fieldtype, options, _length) in EXPECTED_FIELDS.items():
            if fieldtype == "Link":
                self.assertEqual(meta.get_field(fieldname).options, options, f"{fieldname} must link to {options}")
        self.assertEqual(meta.get_field("cashiers").options, CHILD)

    def test_cashiers_child_table(self):
        child = self._meta(CHILD)
        self.assertTrue(child.istable, f"{CHILD} must be a child table")
        for fieldname, (fieldtype, options) in CHILD_FIELDS.items():
            field = child.get_field(fieldname)
            self.assertIsNotNone(field, f"Column '{fieldname}' must exist")
            self.assertEqual(field.fieldtype, fieldtype, f"Column '{fieldname}' must be {fieldtype}")
            if options:
                self.assertEqual(field.options, options)
        self.assertTrue(child.get_field("user").reqd, "user is mandatory")
        for fieldname in ("employee", "can_close_shift", "can_refund"):
            self.assertFalse(child.get_field(fieldname).reqd, fieldname)

    def test_permissions_configuration(self):
        perms = [p for p in self._load_json().get("permissions", []) if p.get("role") and not int(p.get("permlevel") or 0)]
        by_role = {p["role"]: p for p in perms}
        for role in ("Касир", ACCOUNTANT, "Керівник"):
            self.assertTrue(by_role.get(role, {}).get("read"), f"{role} must read")
        for role in ("Касир", ACCOUNTANT):
            self.assertFalse(by_role[role].get("write"), f"{role} must not write")
            self.assertFalse(by_role[role].get("create"), f"{role} must not create")
        for role in ("Адміністратор", "Керівник"):
            self.assertTrue(by_role.get(role, {}).get("create"), f"{role} must create")
            self.assertTrue(by_role.get(role, {}).get("write"), f"{role} must write")

    def test_controller_class(self):
        from hivefirm.core.catalog import HiveFirmCatalog

        try:
            module = importlib.import_module("hivefirm.retail.doctype.pos_register.pos_register")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"controller module is not implemented: {exc}")
        controller = getattr(module, "POSRegister", None)
        self.assertIsNotNone(controller, "class POSRegister must exist")
        self.assertTrue(issubclass(controller, HiveFirmCatalog))

    # ---------------------------------------------------------------- behavior in practice

    def test_cashier_roles_can_read_not_write(self):
        self._ensure_role("Касир")
        register = self._make()
        with self.as_user(["Касир"]):
            doc = frappe.get_doc(DOCTYPE, register.name)
            doc.check_permission("read")
            rows = frappe.get_list(DOCTYPE, filters={"name": register.name}, fields=["name", "title"])
            self.assertEqual([r["name"] for r in rows], [register.name])
            doc.title = "Змінена " + frappe.generate_hash(length=6)
            with self.assertRaises(frappe.PermissionError):
                doc.save()

    def test_accountant_read_only(self):
        self._ensure_role(ACCOUNTANT)
        register = self._make()
        with self.as_user([ACCOUNTANT]):
            doc = frappe.get_doc(DOCTYPE, register.name)
            doc.check_permission("read")
            doc.title = "Змінена " + frappe.generate_hash(length=6)
            with self.assertRaises(frappe.PermissionError):
                doc.save()

    def test_manager_can_write(self):
        from hivefirm.tests.factories import make_tag
        from hivefirm.tests.factories.company import make_user

        self._ensure_role("Керівник")
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' must exist")
        source = self._make()
        user = make_user()
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc({
                "doctype": DOCTYPE,
                "title": f"Каса {make_tag()}",
                "organization": source.organization,
                "store": source.store,
                "warehouse": source.warehouse,
                "fiscal_device": source.fiscal_device,
                "cash_box": source.cash_box,
                "currency": source.currency,
                "price_type": source.price_type,
                "retail_customer": source.retail_customer,
                "retail_contract": source.retail_contract,
                "business_line": source.business_line,
            })
            doc.append("cashiers", {"user": user.name, "can_close_shift": 1})
            doc.insert()
            self.assertTrue(doc.code)
            self.assertLessEqual(len(doc.code), 9)
            self.assertEqual(doc.name, doc.code)
            doc.print_receipt = 1
            doc.save()
        doc.reload()
        self.assertEqual(int(doc.print_receipt), 1)
        self.assertEqual([r.user for r in doc.cashiers], [user.name])
        self.assertEqual(int(doc.cashiers[0].can_close_shift), 1)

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

    def test_factory(self):
        first = self._make()
        self.assertTrue(frappe.db.exists(DOCTYPE, first.name))
        self.assertLessEqual(len(first.code), 9)
        self.assertEqual(first.currency, "UAH")
        self.assertEqual(first.warehouse, first.store)
        self.assertEqual(frappe.db.get_value("Business Unit", first.store, "unit_type"), "retail_store")
        self.assertEqual(frappe.db.get_value("Business Unit", first.store, "retail_point_kind"), "automated")
        self.assertTrue(frappe.db.exists("Fiscal Device Setting", first.fiscal_device))
        second = self._make()
        self.assertNotEqual(first.name, second.name)
        self.assertNotEqual(first.fiscal_device, second.fiscal_device)
        overridden = self._make(print_receipt=1, allow_negative_stock=1)
        self.assertEqual(int(overridden.print_receipt), 1)
        self.assertEqual(int(overridden.allow_negative_stock), 1)

    # ---------------------------------------------------------------- platform and translations

    def test_desk_registered(self):
        platform = importlib.import_module("hivefirm.retail.platform")
        desk = getattr(platform, "DESK", None)
        self.assertIsInstance(desk, dict, "hivefirm.retail.platform.DESK must be a dict")
        self.assertIn(DOCTYPE, desk.get("Роздріб", []))

    def test_translations(self):
        import csv

        path = self._app_root() / "retail" / "translations" / "uk.csv"
        with open(path, encoding="utf-8", newline="") as f:
            translations = {row[0].strip(): row[1].strip() for row in csv.reader(f) if len(row) >= 2 and row[0].strip()}
        missing = []
        for doctype in (DOCTYPE, CHILD):
            meta = self._meta(doctype)
            if not translations.get(doctype):
                missing.append(doctype)
            for field in meta.fields:
                if field.fieldname == "disabled" or not field.label:
                    continue
                if not translations.get(field.label):
                    missing.append(field.label)
        self.assertEqual(missing, [], f"uk.csv must translate: {missing}")
