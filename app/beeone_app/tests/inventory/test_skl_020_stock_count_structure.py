# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-020: Stock Count (Інвентаризація запасів) structure.

Source of truth is docs/склад/інвентаризація-запасів.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs or the repository conventions, the tests follow those:
- the composite «Одиниця виміру» is stored as `uom_doctype` (Select UOM | Item UOM) + `uom` (Dynamic Link),
  as in every existing document (the task text says `uom_type`);
- `owner` is the standard author field, declared read-only in the DocType.

Not covered here (deferred: belongs to later tasks SKL-021..SKL-024): header behavior, row calculation,
checks on save and post, posting without movements, states, totals recalculation.
"""

import csv
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Stock Count"
CHILD = "Stock Count Item"
POSTER_ROLE = "Stock Count Poster"
INVENTORY = Path(__file__).resolve().parents[2] / "inventory"
FOLDER = INVENTORY / "doctype" / "stock_count"
CHILD_FOLDER = INVENTORY / "doctype" / "stock_count_item"
CONTROLLER = "beeone_app.inventory.doctype.stock_count.stock_count"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "warehouse": "Link",
    "department": "Link",
    "count_start": "Date",
    "count_end": "Date",
    "responsible": "Link",
    "owner": "Link",
    "comment": "Text",
    "surplus_amount": "Currency",
    "shortage_amount": "Currency",
    "inventory": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "warehouse": "Business Unit",
    "department": "Business Unit",
    "responsible": "Employee",
    "owner": "User",
    "inventory": CHILD,
}

ROW_COLUMNS = {
    "idx", "item", "item_variant", "batch", "bin", "uom_doctype", "uom", "conversion_factor", "accounting_qty",
    "actual_qty", "deviation_qty", "unit_cost", "deviation_amount",
}

PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "stock_count.json")


def _child():
    return _load(CHILD_FOLDER / "stock_count_item.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def make_stock_count(**values):
    try:
        from beeone_app.tests.factories.inventory import make_stock_count as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_stock_count is missing") from exc
    return factory(**values)


def _clean_copy(source):
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestSkl020StockCountStructure(HiveFirmTestCase):
    def _user(self, roles, warehouses=(), organizations=()):
        """Create a user with the roles and User Permissions; the caller activates it with frappe.set_user."""
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        for allow, values in (("Business Unit", warehouses), ("Organization", organizations)):
            for value in values:
                frappe.get_doc(
                    {"doctype": "User Permission", "user": user.name, "allow": allow, "for_value": value}
                ).insert(ignore_permissions=True)
        return user.name

    def _as(self, user):
        class _Ctx:
            def __enter__(ctx):
                ctx.previous = frappe.session.user
                frappe.set_user(user)

            def __exit__(ctx, *exc):
                frappe.set_user(ctx.previous)

        return _Ctx()

    # ------------------------------------------------------------------ structure

    def test_doctype_submittable_posting_class(self):
        meta = _header()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(str(meta.get("module")).strip().lower(), "inventory")
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE))
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.StockCount, HiveFirmDocument))
        self.assertIsNotNone(frappe.get_meta(DOCTYPE).get_field("deletion_mark"))
        importlib.import_module("beeone_app.inventory.doctype.stock_count_item.stock_count_item")

    def test_header_fields_and_types(self):
        fields = _fields(_header())
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].get("options"), target)
        self.assertEqual(fields["posting_date"].get("default"), "Today")
        self.assertEqual(fields["posting_time"].get("default"), "Now")
        for fieldname in ("surplus_amount", "shortage_amount"):
            self.assertEqual(int(fields[fieldname].get("precision") or 2), 2)
        for fieldname in HEADER_TYPES:
            with self.subTest(runtime=fieldname):
                self.assertIsNotNone(frappe.get_meta(DOCTYPE).get_field(fieldname))
        for fieldname in ("posting_date", "organization", "warehouse", "department"):
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in ("count_start", "count_end", "responsible", "comment", "surplus_amount", "shortage_amount"):
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields_enforced_on_save(self):
        template = make_stock_count()
        for omitted in ("organization", "warehouse", "department"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_calculated_header_fields_read_only(self):
        fields = _fields(_header())
        for fieldname in ("surplus_amount", "shortage_amount", "owner"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"), f"{fieldname} must be read-only")

    def test_inventory_columns(self):
        meta = _child()
        self.assertEqual(meta.get("name"), CHILD)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "inventory")
        self.assertTrue(frappe.db.exists("DocType", CHILD))
        row = _fields(meta)
        stored = {name for name in row if row[name].get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")}
        self.assertEqual(stored - {"idx"}, ROW_COLUMNS - {"idx"})
        runtime = frappe.get_meta(CHILD)
        for fieldname in ROW_COLUMNS - {"idx"}:
            with self.subTest(runtime=fieldname):
                self.assertIsNotNone(runtime.get_field(fieldname))
        for fieldname, target in (
            ("item", "Item"), ("item_variant", "Item Variant"), ("batch", "Item Batch"), ("bin", "Storage Bin"),
        ):
            with self.subTest(link=fieldname):
                self.assertEqual(row[fieldname]["fieldtype"], "Link")
                self.assertEqual(row[fieldname]["options"], target)
        self.assertEqual(row["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(row["uom"]["options"], "uom_doctype")
        self.assertEqual(row["uom_doctype"]["fieldtype"], "Select")
        self.assertEqual([v for v in row["uom_doctype"]["options"].splitlines() if v], ["UOM", "Item UOM"])
        self.assertEqual(row["conversion_factor"]["fieldtype"], "Float")
        for fieldname in ("accounting_qty", "actual_qty", "deviation_qty"):
            with self.subTest(qty=fieldname):
                self.assertEqual(row[fieldname]["fieldtype"], "Float")
                self.assertEqual(int(row[fieldname].get("precision") or 0), 3)
        for fieldname in ("unit_cost", "deviation_amount"):
            with self.subTest(currency=fieldname):
                self.assertEqual(row[fieldname]["fieldtype"], "Currency")
        for fieldname in ("item", "uom", "accounting_qty", "actual_qty", "unit_cost"):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"), f"{fieldname} must be required")
        # variant, batch and bin are required conditionally (checked by SKL-023), not statically
        for fieldname in ("item_variant", "batch", "bin", "deviation_qty", "deviation_amount"):
            with self.subTest(optional=fieldname):
                self.assertFalse(row[fieldname].get("reqd"), f"{fieldname} must be optional")
        for fieldname in ("accounting_qty", "deviation_qty", "unit_cost", "deviation_amount"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(row[fieldname].get("read_only"), f"{fieldname} must be read-only")
        self.assertFalse(row["actual_qty"].get("read_only"), "the counted quantity is entered by the user")

    def test_item_row_required_fields_enforced_on_save(self):
        template = make_stock_count()
        for omitted in ("item", "accounting_qty", "actual_qty", "unit_cost"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.inventory[0].set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_no_operation_kind_field(self):
        self.assertNotIn("operation_kind", _fields(_header()))
        self.assertIsNone(frappe.get_meta(DOCTYPE).get_field("operation_kind"))

    # ------------------------------------------------------------------ numbering

    def _numbering(self, organization, prefix):
        from beeone_app.tests.factories.company import make_numbering_setting

        make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix=prefix,
            digits=8,
            scope_chars=0,
            reset="yearly",
        )

    def test_numbering_unique_per_org_and_year(self):
        from beeone_app.tests.factories.company import make_organization

        org_a = make_organization().name
        org_b = make_organization().name
        # different prefixes: the document name is unique in the whole database
        self._numbering(org_a, "ІНА")
        self._numbering(org_b, "ІНБ")
        first_a = make_stock_count(organization=org_a, posting_date="2026-12-30")
        first_b = make_stock_count(organization=org_b, posting_date="2026-12-30")
        second_a = make_stock_count(organization=org_a, posting_date="2026-12-30")
        self.assertEqual(first_a.name, "ІНА-26-00000001")
        self.assertEqual(first_b.name, "ІНБ-26-00000001")
        self.assertEqual(first_a.name.rsplit("-", 1)[1], first_b.name.rsplit("-", 1)[1], "the same number in two organizations")
        self.assertEqual(second_a.name, "ІНА-26-00000002")
        copy = _clean_copy(second_a)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ІНА-26-00000003", "a copy gets a new number")
        next_year = make_stock_count(organization=org_a, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ІНА-27-00000001")

    # ------------------------------------------------------------------ rights

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        storekeeper = permissions["Комірник"]
        for ptype in ("read", "create", "write"):
            with self.subTest(storekeeper=ptype):
                self.assertTrue(storekeeper.get(ptype))
        for ptype in ("submit", "cancel", "delete"):
            with self.subTest(storekeeper_no=ptype):
                self.assertFalse(storekeeper.get(ptype))
        poster = permissions[POSTER_ROLE]
        self.assertTrue(poster.get("read") and poster.get("submit"))
        head = permissions["Керівник"]
        for ptype in ("read", "create", "write"):
            with self.subTest(head=ptype):
                self.assertTrue(head.get(ptype))
        accountant = permissions["Бухгалтер-обліковець"]
        self.assertTrue(accountant.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(accountant=ptype):
                self.assertFalse(accountant.get(ptype))

    def test_permissions_storekeeper_cannot_submit_without_right(self):
        template = make_stock_count()
        self.assertTrue(frappe.db.exists("Role", POSTER_ROLE), "the role «Проведення інвентаризацій» is missing")
        storekeeper = self._user(["Комірник"])
        with self._as(storekeeper):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            own = _clean_copy(template)
            own.insert()
            own.comment = "facts entered"
            own.save()
            with self.assertRaises(PERMISSION_ERRORS):
                own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 0)
        poster = self._user(["Комірник", POSTER_ROLE])
        with self._as(poster):
            own = _clean_copy(template)
            own.insert()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)

    def test_permissions_accountant_read_only(self):
        template = make_stock_count()
        foreign = make_stock_count()
        accountant = self._user(["Бухгалтер-обліковець"])
        with self._as(accountant):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, filters={"name": foreign.name}, pluck="name"))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(ptype=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(PERMISSION_ERRORS):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "accountant edit"
            with self.assertRaises(PERMISSION_ERRORS):
                doc.save()
        outsider = self._user(["Менеджер з продажу"])
        with self._as(outsider):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))

    def test_rls_by_warehouse_and_organization(self):
        from beeone_app.tests.factories.company import make_business_unit, make_organization

        organization_a = make_organization().name
        organization_b = make_organization().name
        warehouse_a = make_business_unit(unit_type="warehouse").name
        warehouse_b = make_business_unit(unit_type="warehouse").name
        doc_a = make_stock_count(organization=organization_a, warehouse=warehouse_a)
        doc_b = make_stock_count(organization=organization_b, warehouse=warehouse_b)
        names = ["in", [doc_a.name, doc_b.name]]

        by_warehouse = self._user(["Комірник"], warehouses=[warehouse_a])
        with self._as(by_warehouse):
            self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": names}, pluck="name"), [doc_a.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc_a.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name))

        by_organization = self._user(["Бухгалтер-обліковець"], organizations=[organization_a])
        with self._as(by_organization):
            self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": names}, pluck="name"), [doc_a.name])
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name))

        both = self._user(["Комірник"], warehouses=[warehouse_a, warehouse_b])
        with self._as(both):
            self.assertEqual(
                sorted(frappe.get_list(DOCTYPE, filters={"name": names}, pluck="name")), sorted([doc_a.name, doc_b.name])
            )

    # ------------------------------------------------------------------ platform, factory, translations

    def test_in_posted_editable_and_desk(self):
        platform = importlib.import_module("beeone_app.inventory.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, [entry["doctype"] for entry in platform.DESK["inventory"]])
        self.assertIn(
            "Storage Bin", [entry["doctype"] for entry in platform.DESK["inventory"]], "existing DESK entries are preserved"
        )
        # docs/адміністрування/журнал-змін.md: the change log covers every posted document (ADM-02-4)
        self.assertIn(DOCTYPE, getattr(platform, "CHANGE_LOG", []), "a posted document is in the change log")

    def test_factory_make_stock_count(self):
        doc = make_stock_count()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        for fieldname in ("organization", "warehouse", "department"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        self.assertEqual(frappe.db.get_value("Business Unit", doc.department, "unit_type"), "department")
        self.assertEqual(frappe.db.get_value("Business Unit", doc.warehouse, "unit_type"), "warehouse")
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.inventory), 1)
        row = reloaded.inventory[0]
        self.assertTrue(row.item)
        self.assertEqual(float(row.accounting_qty), 1.0)
        self.assertEqual(float(row.actual_qty), 1.0)
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertNotEqual(doc.name, make_stock_count().name)
        override = make_stock_count(comment="override")
        self.assertEqual(frappe.db.get_value(DOCTYPE, override.name, "comment"), "override")

    def test_translations(self):
        path = INVENTORY / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, CHILD):
            with self.subTest(key=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
        labels = {f["label"] for f in _header()["fields"] if f.get("label")}
        labels |= {f["label"] for f in _child()["fields"] if f.get("label")}
        missing = sorted(label for label in labels if label not in rows or not rows[label][1].strip())
        self.assertFalse(missing, f"labels without a Ukrainian translation: {missing}")
