# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for BUH-003: information register «Ledger Account Mapping» (Рахунки обліку).

Source: tasks/бухоблік/BUH-003-account-mapping-structure.md, docs/бухоблік/рахунки-обліку.md.
The field behavior and checks (BUH-043, BUH-044), the defaults and the A2 search (BUH-045, BUH-046)
and the list (BUH-047) are out of scope: the tests here do not depend on them.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.ledger import enums
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "Ledger Account Mapping"
APP_ROOT = Path(__file__).resolve().parents[2]
JSON_PATH = APP_ROOT / "ledger" / "doctype" / "ledger_account_mapping" / "ledger_account_mapping.json"


def _load():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _load()["fields"]}


def _account(code):
    from beeone_app.tests.factories.ledger import make_ledger_account

    if frappe.db.exists("Ledger Account", code):
        return frappe.get_doc("Ledger Account", code)
    return make_ledger_account(code=code)


def _mapping(**values):
    """Insert a mapping directly (not through the factory) with a valid 'stock' account by default."""
    row = {"doctype": DOCTYPE, "account_purpose": "stock", "account": _account("281").name}
    row.update(values)
    return frappe.get_doc(row).insert(ignore_permissions=True)


class TestBuh003AccountMappingStructure(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # sync the DocType of the working tree into the test site: table, indexes, on_doctype_update
        if JSON_PATH.is_file():
            frappe.reload_doc("ledger", "doctype", "ledger_account_mapping", force=True)
            frappe.db.commit()

    def _register(self):
        from beeone_app.ledger.chart import ensure_chart_of_accounts

        ensure_chart_of_accounts()
        self.assertTrue(frappe.db.exists("Register", DOCTYPE), f"Register '{DOCTYPE}' is missing")
        return frappe.get_doc("Register", DOCTYPE)

    def _index_defs(self):
        self.assertTrue(frappe.db.table_exists(DOCTYPE), f"table of {DOCTYPE} is missing")
        rows = frappe.db.sql("select indexdef from pg_indexes where tablename = %s", (f"tab{DOCTYPE}",))
        return [r[0].lower() for r in rows]

    # ---- AC: register kind -------------------------------------------------------------

    def test_register_kind_plain(self):
        data = _load()
        self.assertEqual(data["name"], DOCTYPE)
        self.assertEqual(data["module"].lower(), "ledger")
        for flag in ("istable", "issingle", "is_submittable", "is_tree"):
            self.assertFalse(data.get(flag), flag)
        reg = self._register()
        self.assertEqual(reg.register_kind, "Information: Plain")
        for key in ("registrar_type_field", "registrar_field", "line_no_field", "date_field", "time_field"):
            self.assertFalse(reg.get(key), f"{key} must be empty: the register has no registrar")
        self.assertIn(reg.totals or "None", ("None",))
        self.assertFalse(reg.get("totals_doctype"))
        self.assertFalse(reg.get("control_negative"), "no negative-value control")
        fieldnames = set(_fields())
        self.assertFalse(fieldnames & {"registrar", "registrar_type", "posting_date", "line_no"})

    def test_dimensions_and_resources(self):
        reg = self._register()
        roles = {row.fieldname: (row.role, bool(row.restrict_rows)) for row in reg.fields}
        self.assertEqual(roles.get("organization"), ("Dimension", True))
        for name in ("account_purpose", "object_type", "object", "warehouse"):
            self.assertEqual(roles.get(name), ("Dimension", False), name)
        for name in ("account", "currency_account", "expense_element"):
            self.assertEqual(roles.get(name, (None,))[0], "Resource", name)
        self.assertEqual(len(roles), 8)

        f = _fields()
        expected = {
            "account_purpose": ("Select", None),
            "organization": ("Link", "Organization"),
            "object_type": ("Link", "DocType"),
            "object": ("Dynamic Link", "object_type"),
            "warehouse": ("Link", "Business Unit"),
            "account": ("Link", "Ledger Account"),
            "currency_account": ("Link", "Ledger Account"),
            "expense_element": ("Select", None),
        }
        for name, (ftype, options) in expected.items():
            self.assertIn(name, f)
            self.assertEqual(f[name]["fieldtype"], ftype, name)
            if options:
                self.assertEqual(f[name].get("options"), options, name)
        self.assertEqual(f["account_purpose"].get("options"), enums.ACCOUNT_PURPOSE_OPTIONS)
        self.assertEqual(f["expense_element"].get("options"), enums.EXPENSE_ELEMENT_OPTIONS)
        self.assertTrue(f["account_purpose"].get("reqd"))
        self.assertTrue(f["account"].get("reqd"))
        for name in ("organization", "object_type", "object", "warehouse", "currency_account", "expense_element"):
            self.assertFalse(f[name].get("reqd"), f"{name} must not be mandatory")
        # the rows of the register must be restricted by organization only; no other dimension may ignore rights
        self.assertFalse(f["organization"].get("ignore_user_permissions"))

    def test_account_purpose_is_required(self):
        with self.assertRaises(frappe.MandatoryError):
            frappe.get_doc({"doctype": DOCTYPE, "account": _account("281").name}).insert(ignore_permissions=True)

    def test_account_is_required(self):
        with self.assertRaises(frappe.MandatoryError):
            frappe.get_doc({"doctype": DOCTYPE, "account_purpose": "stock"}).insert(ignore_permissions=True)

    # ---- AC: dynamic link --------------------------------------------------------------

    def test_dynamic_object_link(self):
        from beeone_app.tests.factories.products import make_item, make_item_category

        item = make_item()
        doc = _mapping(object_type="Item", object=item.name)
        saved = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual((saved.object_type, saved.object), ("Item", item.name))

        category = make_item_category()
        doc = _mapping(account_purpose="revenue", account=_account("702").name,
                       object_type="Item Category", object=category.name)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "object"), category.name)

    def test_dynamic_object_link_rejects_missing_object(self):
        with self.assertRaises(frappe.LinkValidationError):
            _mapping(object_type="Item", object="NO-SUCH-ITEM-" + make_tag())

    def test_warehouse_is_a_business_unit(self):
        from beeone_app.tests.factories.company import make_business_unit

        unit = make_business_unit()
        doc = _mapping(warehouse=unit.name)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "warehouse"), unit.name)
        with self.assertRaises(frappe.LinkValidationError):
            _mapping(account_purpose="consigned_stock", account=_account("283").name,
                     warehouse="NO-SUCH-UNIT-" + make_tag())

    # ---- AC: unique key and indexes ----------------------------------------------------

    def test_unique_key_in_db(self):
        _mapping()
        # empty organization, object and warehouse: stored as NULL, still the same key
        with self.assertRaises((frappe.UniqueValidationError, frappe.DuplicateEntryError)):
            _mapping()
        self.assertEqual(frappe.db.count(DOCTYPE, {"account_purpose": "stock", "organization": ["is", "not set"]}), 1)

    def test_unique_index_definition(self):
        defs = [d for d in self._index_defs() if "unique" in d]
        self.assertTrue(defs, f"no unique index on {DOCTYPE}")
        key = ("account_purpose", "organization", "object_type", "object", "warehouse")
        matching = [d for d in defs if all(c in d for c in key)]
        self.assertTrue(matching, f"unique index on the key {key} is missing; found {defs}")
        self.assertTrue(any("coalesce" in d for d in matching), "empty key parts must be coalesced into ''")

    def test_unique_key_object_distinguishes(self):
        from beeone_app.tests.factories.products import make_item

        _mapping()
        a = _mapping(object_type="Item", object=make_item().name)
        b = _mapping(object_type="Item", object=make_item().name)
        self.assertNotEqual(a.name, b.name)
        with self.assertRaises((frappe.UniqueValidationError, frappe.DuplicateEntryError)):
            _mapping(object_type="Item", object=a.object)

    def test_unique_key_warehouse_distinguishes(self):
        from beeone_app.tests.factories.company import make_business_unit

        _mapping()
        w1, w2 = make_business_unit(), make_business_unit()
        _mapping(warehouse=w1.name)
        _mapping(warehouse=w2.name)
        with self.assertRaises((frappe.UniqueValidationError, frappe.DuplicateEntryError)):
            _mapping(warehouse=w1.name)

    def test_unique_key_purpose_distinguishes(self):
        _mapping()
        other = _mapping(account_purpose="consigned_stock", account=_account("283").name)
        self.assertTrue(frappe.db.exists(DOCTYPE, other.name))

    def test_same_purpose_different_org_allowed(self):
        from beeone_app.tests.factories.company import make_organization

        org_a, org_b = make_organization(), make_organization()
        for_all = _mapping()
        a = _mapping(organization=org_a.name)
        b = _mapping(organization=org_b.name)
        self.assertEqual(len({for_all.name, a.name, b.name}), 3)
        self.assertEqual(frappe.db.count(DOCTYPE, {"account_purpose": "stock"}), 3)
        with self.assertRaises((frappe.UniqueValidationError, frappe.DuplicateEntryError)):
            _mapping(organization=org_a.name)

    def test_lookup_index(self):
        wanted = ("account_purpose", "object", "organization", "warehouse")
        plain = "(" + ", ".join(wanted) + ")"
        quoted = "(" + ", ".join(f'"{c}"' for c in wanted) + ")"
        defs = self._index_defs()
        self.assertTrue(
            any((plain in d or quoted in d) and "unique" not in d for d in defs),
            f"non-unique index on {wanted} is missing; found {defs}",
        )

    # ---- AC: row-level rights by organization ------------------------------------------

    def _user_with_role(self, role, organization=None):
        email = f"buh003_{make_tag()}@example.com"
        frappe.get_doc({
            "doctype": "User", "email": email, "first_name": "Buh003", "last_name": "Test", "send_welcome_email": 0,
            "roles": [{"role": role}],
        }).insert(ignore_permissions=True)
        if organization:
            frappe.get_doc({
                "doctype": "User Permission", "user": email, "allow": "Organization", "for_value": organization,
            }).insert(ignore_permissions=True)
        return email

    def test_rls_organization(self):
        from beeone_app.tests.factories.company import make_organization

        self._register()
        org_a, org_b = make_organization(), make_organization()
        for_all = _mapping()
        own = _mapping(organization=org_a.name)
        foreign = _mapping(organization=org_b.name)
        email = self._user_with_role("Бухгалтер", org_a.name)

        previous = frappe.session.user
        frappe.set_user(email)
        try:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(own.name, names)
            self.assertIn(for_all.name, names, "a record for all organizations stays visible")
            self.assertNotIn(foreign.name, names)
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=own.name))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=for_all.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
        finally:
            frappe.set_user(previous)

    def test_unrestricted_user_sees_all_organizations(self):
        from beeone_app.tests.factories.company import make_organization

        self._register()
        org_a, org_b = make_organization(), make_organization()
        a = _mapping(organization=org_a.name)
        b = _mapping(organization=org_b.name)
        email = self._user_with_role("Бухгалтер")
        previous = frappe.session.user
        frappe.set_user(email)
        try:
            names = frappe.get_list(DOCTYPE, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertIn(a.name, names)
        self.assertIn(b.name, names)

    # ---- AC: permissions ---------------------------------------------------------------

    def test_permissions(self):
        perms = {}
        for row in _load().get("permissions", []):
            if not row.get("permlevel"):
                perms.setdefault(row["role"], {}).update({k: v for k, v in row.items() if k != "role"})
        for role in ("Бухгалтер", "Адміністратор"):
            for right in ("read", "write", "create"):
                self.assertTrue(perms[role].get(right), f"{role}: {right}")
        self.assertTrue(perms["Керівник"].get("read"))
        for role, rights in perms.items():
            if role not in ("Бухгалтер", "Адміністратор"):
                for right in ("write", "create", "delete"):
                    self.assertFalse(rights.get(right), f"{role} must not have {right}")
        self.assertNotIn("Комірник", perms)
        self.assertNotIn("Касир", perms)

    def test_accountant_and_admin_can_write(self):
        from beeone_app.tests.factories.company import make_organization

        org = make_organization()
        with self.as_user(["Бухгалтер"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            doc = frappe.get_doc({"doctype": DOCTYPE, "account_purpose": "stock",
                                  "account": _account("281").name, "organization": org.name}).insert()
            doc.expense_element = "other"
            doc.save()
            self.assertEqual(frappe.get_doc(DOCTYPE, doc.name).organization, org.name)
        with self.as_user(["Адміністратор"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            doc = frappe.get_doc({"doctype": DOCTYPE, "account_purpose": "consigned_stock",
                                  "account": _account("283").name}).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_manager_reads_but_cannot_write(self):
        existing = _mapping()
        with self.as_user(["Керівник"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read"))
            self.assertEqual(frappe.get_doc(DOCTYPE, existing.name).name, existing.name)
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write"))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({"doctype": DOCTYPE, "account_purpose": "consigned_stock",
                                "account": _account("283").name}).insert()
            doc = frappe.get_doc(DOCTYPE, existing.name)
            doc.expense_element = "materials"
            with self.assertRaises(frappe.PermissionError):
                doc.save()

    def test_storekeeper_and_cashier_have_no_access(self):
        existing = _mapping()
        for role in ("Комірник", "Касир"):
            with self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"), role)
                self.assertFalse(frappe.has_permission(DOCTYPE, "create"), role)
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(DOCTYPE, existing.name).check_permission("read")
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc({"doctype": DOCTYPE, "account_purpose": "consigned_stock",
                                    "account": _account("283").name}).insert()

    # ---- AC: desk, factory, controller, translations -----------------------------------

    def test_desk_registration(self):
        from beeone_app.ledger.platform import DESK

        self.assertIn(DOCTYPE, desk_names(DESK["ledger"]))
        for name in ("Subconto Kind", "Ledger Account"):
            self.assertIn(name, desk_names(DESK["ledger"]), "existing registrations must stay")

    def test_controller_class(self):
        from frappe.model.document import Document

        module = importlib.import_module(
            "beeone_app.ledger.doctype.ledger_account_mapping.ledger_account_mapping"
        )
        cls = getattr(module, "LedgerAccountMapping", None)
        self.assertIsNotNone(cls, "class LedgerAccountMapping is missing")
        self.assertTrue(issubclass(cls, Document))

    def test_factory(self):
        factory_module = importlib.import_module("beeone_app.tests.factories.ledger")
        factory = getattr(factory_module, "make_ledger_account_mapping", None)
        self.assertTrue(callable(factory), "factory make_ledger_account_mapping is missing")
        first = factory()
        second = factory()
        self.assertEqual(first.doctype, DOCTYPE)
        self.assertNotEqual(first.name, second.name, "default calls must not collide on the unique key")
        self.assertTrue(frappe.db.exists(DOCTYPE, first.name))
        self.assertTrue(first.account_purpose)
        self.assertTrue(frappe.db.exists("Ledger Account", first.account))

        custom = factory(account_purpose="consigned_stock", account=_account("283").name, expense_element="other")
        self.assertEqual(custom.account_purpose, "consigned_stock")
        self.assertEqual(custom.account, "283")
        self.assertEqual(custom.expense_element, "other")

    def test_translations(self):
        translations = {}
        for csv_path in APP_ROOT.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as handle:
                for row in csv.reader(handle):
                    if len(row) >= 2 and row[1].strip():
                        translations.setdefault(row[0], row[1])
        ledger_csv = APP_ROOT / "ledger" / "translations" / "uk.csv"
        with ledger_csv.open(encoding="utf-8", newline="") as handle:
            ledger_rows = {row[0]: row[1] for row in csv.reader(handle) if len(row) >= 2}
        self.assertEqual(ledger_rows.get(DOCTYPE), "Рахунки обліку")
        data = _load()
        missing = [f["label"] for f in data["fields"]
                   if f.get("label") and f["fieldtype"] not in ("Section Break", "Column Break")
                   and f["label"] not in translations]
        self.assertEqual(missing, [], f"labels without a uk translation: {missing}")
