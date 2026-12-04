# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-067: Warehouse Issue Order (Видатковий ордер зі складу) structure.

Source of truth is docs/склад/видатковий-ордер.md (+ docs/компанія/нумерація.md). Where the task text differs
from the docs or the repository conventions, the tests follow those:
- the composite «Документ-підстава» is `basis_document_type` (Link DocType) + `basis_document` (Dynamic Link),
  as in Stock To Ship / Stock To Receive;
- the composite «Одиниця виміру» is `uom_doctype` (UOM | Item UOM) + `uom` (Dynamic Link), as in every document;
- «Серійні номери» link to the DocType `Serial Number`;
- the calculated `rows_count` and `total_base_qty` («під ТЧ») live in the header, read-only;
- `owner` is the standard author field, declared read-only in the DocType.

Not covered here (deferred: later tasks SKL-068..SKL-072 or objects that do not exist yet): header and row
behavior, checks on save and post, movements, filling on a basis, and an actual basis document of the types
Stock Transfer, Supplier Return and Stock Write-off (their DocTypes are not implemented yet; only the list of
allowed types is checked for them).
"""

import csv
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Warehouse Issue Order"
CHILD = "Warehouse Issue Order Item"
SERIAL = "Warehouse Issue Order Serial Number"
INVENTORY = Path(__file__).resolve().parents[2] / "inventory"
FOLDER = INVENTORY / "doctype" / "warehouse_issue_order"
CHILD_FOLDER = INVENTORY / "doctype" / "warehouse_issue_order_item"
SERIAL_FOLDER = INVENTORY / "doctype" / "warehouse_issue_order_serial_number"
CONTROLLER = "beeone_app.inventory.doctype.warehouse_issue_order.warehouse_issue_order"
BASIS_TYPES = ["Sales Shipment", "Stock Transfer", "Supplier Return", "Stock Write-off"]

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "warehouse": "Link",
    "basis_document_type": "Link",
    "basis_document": "Dynamic Link",
    "counterparty": "Link",
    "responsible": "Link",
    "owner": "Link",
    "comment": "Text",
    "rows_count": "Int",
    "total_base_qty": "Float",
    "inventory": "Table",
    "serial_numbers": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "warehouse": "Business Unit",
    "basis_document_type": "DocType",
    "basis_document": "basis_document_type",
    "counterparty": "Counterparty",
    "responsible": "Employee",
    "owner": "User",
    "inventory": CHILD,
    "serial_numbers": SERIAL,
}

ROW_COLUMNS = {
    "idx", "item", "item_variant", "batch", "bin", "qty", "uom_doctype", "uom", "conversion_factor", "expected_qty",
}

PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "warehouse_issue_order.json")


def _child():
    return _load(CHILD_FOLDER / "warehouse_issue_order_item.json")


def _serial():
    return _load(SERIAL_FOLDER / "warehouse_issue_order_serial_number.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def make_warehouse_issue_order(**values):
    try:
        from beeone_app.tests.factories.inventory import make_warehouse_issue_order as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_warehouse_issue_order is missing") from exc
    return factory(**values)


def _clean_copy(source):
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestSkl067WarehouseIssueOrderStructure(HiveFirmTestCase):
    def _user(self, roles, warehouses=()):
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        for value in warehouses:
            frappe.get_doc(
                {"doctype": "User Permission", "user": user.name, "allow": "Business Unit", "for_value": value}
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
        self.assertTrue(issubclass(module.WarehouseIssueOrder, HiveFirmDocument))
        self.assertIsNotNone(frappe.get_meta(DOCTYPE).get_field("deletion_mark"))
        importlib.import_module("beeone_app.inventory.doctype.warehouse_issue_order_item.warehouse_issue_order_item")
        importlib.import_module(
            "beeone_app.inventory.doctype.warehouse_issue_order_serial_number.warehouse_issue_order_serial_number"
        )

    def test_header_fields_and_types(self):
        fields = _fields(_header())
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                self.assertIsNotNone(frappe.get_meta(DOCTYPE).get_field(fieldname))
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].get("options"), target)
        self.assertEqual(fields["posting_date"].get("default"), "Today")
        self.assertEqual(fields["posting_time"].get("default"), "Now")
        self.assertEqual(int(fields["total_base_qty"].get("precision") or 0), 3)
        for fieldname in ("posting_date", "organization", "warehouse", "basis_document_type", "basis_document"):
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in ("counterparty", "responsible", "comment"):
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields_enforced_on_save(self):
        template = make_warehouse_issue_order()
        for omitted in ("organization", "warehouse", "basis_document"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_basis_allowed_types(self):
        module = importlib.import_module(CONTROLLER)
        self.assertEqual(list(module.BASIS_DOCUMENT_TYPES), BASIS_TYPES)
        doc = make_warehouse_issue_order()
        self.assertEqual(doc.basis_document_type, "Sales Shipment")
        self.assertTrue(frappe.db.exists("Sales Shipment", doc.basis_document))
        # a document type outside the list is rejected on save
        foreign = _clean_copy(doc)
        foreign.basis_document_type = "Item"
        foreign.basis_document = frappe.db.get_value("Item", {}, "name") or doc.inventory[0].item
        with self.assertRaises(frappe.ValidationError):
            foreign.insert(ignore_permissions=True)

    def test_no_operation_kind(self):
        self.assertNotIn("operation_kind", _fields(_header()))
        self.assertIsNone(frappe.get_meta(DOCTYPE).get_field("operation_kind"))

    def test_inventory_columns(self):
        meta = _child()
        self.assertEqual(meta.get("name"), CHILD)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "inventory")
        self.assertTrue(frappe.db.exists("DocType", CHILD))
        row = _fields(meta)
        stored = {n for n in row if row[n].get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")}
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
        self.assertEqual([v for v in row["uom_doctype"]["options"].splitlines() if v], ["UOM", "Item UOM"])
        self.assertEqual(row["conversion_factor"]["fieldtype"], "Float")
        for fieldname in ("qty", "expected_qty"):
            with self.subTest(qty=fieldname):
                self.assertEqual(row[fieldname]["fieldtype"], "Float")
                self.assertEqual(int(row[fieldname].get("precision") or 0), 3)
        for fieldname in ("item", "qty", "uom"):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in ("item_variant", "batch", "bin", "expected_qty"):
            with self.subTest(optional=fieldname):
                self.assertFalse(row[fieldname].get("reqd"), f"{fieldname} must be optional")
        self.assertTrue(row["expected_qty"].get("read_only"), "expected_qty is read-only")
        self.assertFalse(row["qty"].get("read_only"))

    def test_inventory_row_required_fields_enforced_on_save(self):
        template = make_warehouse_issue_order()
        for omitted in ("item", "uom"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.inventory[0].set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_serial_numbers_columns(self):
        meta = _serial()
        self.assertEqual(meta.get("name"), SERIAL)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "inventory")
        self.assertTrue(frappe.db.exists("DocType", SERIAL))
        row = _fields(meta)
        stored = {n for n in row if row[n].get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")}
        self.assertEqual(stored - {"idx"}, {"inventory_row", "serial_number"})
        self.assertEqual(row["inventory_row"]["fieldtype"], "Int")
        self.assertEqual(row["serial_number"]["fieldtype"], "Link")
        self.assertEqual(row["serial_number"]["options"], "Serial Number")
        for fieldname in ("inventory_row", "serial_number"):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"))
                self.assertIsNotNone(frappe.get_meta(SERIAL).get_field(fieldname))

    def test_serial_row_required_fields_enforced_on_save(self):
        from beeone_app.tests.factories.products import make_serial_number

        frappe.db.set_single_value("BeeOne Settings", "use_serial_numbers", 1)
        template = make_warehouse_issue_order()
        for omitted in ("inventory_row", "serial_number"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                row = {"inventory_row": 1, "serial_number": make_serial_number().name}
                row[omitted] = None
                doc.append("serial_numbers", row)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_summary_fields_read_only(self):
        fields = _fields(_header())
        for fieldname in ("rows_count", "total_base_qty", "owner"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"), f"{fieldname} must be read-only")

    # ------------------------------------------------------------------ numbering

    def test_numbering_unique_per_org_and_year(self):
        from beeone_app.tests.factories.company import make_numbering_setting, make_organization

        org_a = make_organization().name
        org_b = make_organization().name
        for org, prefix in ((org_a, "ВОА"), (org_b, "ВОБ")):
            make_numbering_setting(
                ref_doctype=DOCTYPE, scope=org, scope_field="organization", date_field="posting_date",
                prefix=prefix, digits=8, scope_chars=0, reset="yearly",
            )
        first_a = make_warehouse_issue_order(organization=org_a, posting_date="2026-12-30")
        first_b = make_warehouse_issue_order(organization=org_b, posting_date="2026-12-30")
        second_a = make_warehouse_issue_order(organization=org_a, posting_date="2026-12-30")
        self.assertEqual(first_a.name, "ВОА-26-00000001")
        self.assertEqual(first_b.name, "ВОБ-26-00000001")
        self.assertEqual(second_a.name, "ВОА-26-00000002")
        next_year = make_warehouse_issue_order(organization=org_a, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ВОА-27-00000001")

    # ------------------------------------------------------------------ rights

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        for ptype in ("read", "create", "submit"):
            with self.subTest(storekeeper=ptype):
                self.assertTrue(permissions["Комірник"].get(ptype))
        for ptype in ("read", "create", "write", "submit", "cancel", "delete"):
            with self.subTest(head=ptype):
                self.assertTrue(permissions["Керівник"].get(ptype))

    def test_permissions_storekeeper_posts(self):
        template = make_warehouse_issue_order()
        storekeeper = self._user(["Комірник"])
        with self._as(storekeeper):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            own = _clean_copy(template)
            own.insert()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
        outsider = self._user(["Менеджер з продажу"])
        with self._as(outsider):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with self.assertRaises(PERMISSION_ERRORS):
                _clean_copy(template).insert()
        # the storekeeper's order closed the expected shipment of the template's basis: the head issues another one
        head_template = make_warehouse_issue_order()
        head = self._user(["Керівник"])
        with self._as(head):
            doc = _clean_copy(head_template)
            doc.insert()
            doc.submit()
            doc.cancel()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 0)  # the 1C model: cancel ends in a draft

    def test_rls_by_warehouse(self):
        from beeone_app.tests.factories.company import make_business_unit

        warehouse_a = make_business_unit(unit_type="warehouse", use_order_scheme=1, order_scheme_from="2026-01-01").name
        warehouse_b = make_business_unit(unit_type="warehouse", use_order_scheme=1, order_scheme_from="2026-01-01").name
        doc_a = make_warehouse_issue_order(warehouse=warehouse_a)
        doc_b = make_warehouse_issue_order(warehouse=warehouse_b)
        names = ["in", [doc_a.name, doc_b.name]]
        by_warehouse = self._user(["Комірник"], warehouses=[warehouse_a])
        with self._as(by_warehouse):
            self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": names}, pluck="name"), [doc_a.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc_a.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name))
        both = self._user(["Комірник"], warehouses=[warehouse_a, warehouse_b])
        with self._as(both):
            self.assertEqual(
                sorted(frappe.get_list(DOCTYPE, filters={"name": names}, pluck="name")), sorted([doc_a.name, doc_b.name])
            )

    # ------------------------------------------------------------------ platform, factory, translations

    def test_posted_editable_and_desk(self):
        platform = importlib.import_module("beeone_app.inventory.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn("Stock Count", platform.POSTED_EDITABLE, "existing entries are preserved")
        entries = [entry["doctype"] for entry in platform.DESK["inventory"]]
        self.assertIn(DOCTYPE, entries)
        self.assertIn("Storage Bin", entries, "existing DESK entries are preserved")

    def test_factory_make_warehouse_issue_order(self):
        doc = make_warehouse_issue_order()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        for fieldname in ("organization", "warehouse", "basis_document_type", "basis_document"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        self.assertEqual(frappe.db.get_value("Business Unit", doc.warehouse, "unit_type"), "warehouse")
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.inventory), 1)
        row = reloaded.inventory[0]
        self.assertTrue(row.item)
        self.assertEqual(float(row.qty), 1.0)
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertNotEqual(doc.name, make_warehouse_issue_order().name)
        override = make_warehouse_issue_order(comment="override")
        self.assertEqual(frappe.db.get_value(DOCTYPE, override.name, "comment"), "override")

    def test_translations(self):
        path = INVENTORY / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, CHILD, SERIAL):
            with self.subTest(key=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
        labels = set()
        for meta in (_header(), _child(), _serial()):
            labels |= {f["label"] for f in meta["fields"] if f.get("label")}
        missing = sorted(label for label in labels if label not in rows or not rows[label][1].strip())
        self.assertFalse(missing, f"labels without a Ukrainian translation: {missing}")
