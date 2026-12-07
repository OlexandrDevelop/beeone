# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""VYR-006: Production Order (Замовлення на виробництво) structure.

Source of truth: docs/виробництво/замовлення-на-виробництво.md
Sections: «Призначення», «Нумерація і дата», «Поля шапки», «Табличні частини» (Продукція), «Права».

Defect notice: tasks/виробництво/VYR-006-замовлення-на-виробництво-структура.md («Що зробити», пп. 2–3)
contradicts the docs. The tests follow the docs:
1. Spec `order_status` (open, in_progress, completed, cancelled) — docs: `state`, enum «Стан замовлення на
   виробництво» (production_order_state: planned, in_progress, completed, closed, canceled).
2. Spec `end_date` — docs: `finish_date`; spec has one `warehouse` — docs: `warehouse_output` and
   `warehouse_materials`, both required; docs also require `posting_time`, `business_line`, and have
   `customer_order`, `reserve_materials`, `responsible`, `planned_cost`.
3. Spec products column `product` — docs: `item`; docs add `item_variant`, `uom`, `conversion_factor`,
   `produced_qty`; `bom` is required in the docs (spec: optional).
4. Spec numbering `ЗВ-.YYYY.-.#####` — docs «Нумерація»: Numbering Setting, prefix «ЗВ».

Deferred (no tests or stubs): tables `materials` and `operations` (their child DocTypes are outside this
task's write set), planned_cost recalculation, algorithms А1–А4, reservation, state machine and commands,
posting checks and register movements, field cross-checks (bom owner, uom ownership, unit types, dates order),
RLS, the rights «Проведення планування виробництва» / «Закриття замовлень на виробництво» (roles do not exist yet).
Role mapping used here: «менеджер виробництва» = existing role «Керівник виробництва».
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Production Order"
CHILD = "Production Order Item"
MANUFACTURING = Path(__file__).resolve().parents[2] / "manufacturing"
FOLDER = MANUFACTURING / "doctype" / "production_order"
CHILD_FOLDER = MANUFACTURING / "doctype" / "production_order_item"
CONTROLLER = "beeone_app.manufacturing.doctype.production_order.production_order"
CHILD_CONTROLLER = "beeone_app.manufacturing.doctype.production_order_item.production_order_item"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "state": "Select",
    "customer_order": "Link",
    "department": "Link",
    "warehouse_output": "Link",
    "warehouse_materials": "Link",
    "start_date": "Date",
    "finish_date": "Date",
    "reserve_materials": "Check",
    "business_line": "Link",
    "responsible": "Link",
    "comment": "Text",
    "planned_cost": "Currency",
    "deletion_mark": "Check",
    "products": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "customer_order": "Customer Order",
    "department": "Business Unit",
    "warehouse_output": "Business Unit",
    "warehouse_materials": "Business Unit",
    "business_line": "Business Line",
    "responsible": "Employee",
    "products": CHILD,
}

REQUIRED = (
    "posting_date", "posting_time", "organization", "state", "department", "warehouse_output",
    "warehouse_materials", "start_date", "finish_date", "business_line",
)
OPTIONAL = ("customer_order", "reserve_materials", "responsible", "comment", "planned_cost")

# stored columns of the table «Продукція» without `idx` (a Frappe standard column); the composite
# «Одиниця виміру» is stored as uom_doctype + uom, plus conversion_factor
ROW_COLUMNS = {"item", "item_variant", "bom", "qty", "uom_doctype", "uom", "conversion_factor", "produced_qty"}

# fields of the task text that the docs do not have
DEFECTIVE_HEADER = ("order_status", "end_date", "warehouse")
DEFECTIVE_ROW = ("product",)


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "production_order.json")


def _child():
    return _load(CHILD_FOLDER / "production_order_item.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def make_production_order(**values):
    try:
        from beeone_app.tests.factories.manufacturing import make_production_order as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_production_order is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestVyr006ProductionOrderStructure(BeeOneTestCase):
    """Structure contract for the Production Order document (VYR-006)."""

    # ---------- schema ----------

    def test_production_order_submittable(self):
        meta = _header()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(str(meta.get("module")).strip().lower(), "manufacturing")
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType is not installed")
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Manufacturing")

    def test_class_is_beeone_document(self):
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.ProductionOrder, BeeOneDocument))
        importlib.import_module(CHILD_CONTROLLER)

    def test_header_fields(self):
        from beeone_app.manufacturing import enums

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
        self.assertEqual(_options(fields["state"]), enums.ids("production_order_state"))
        self.assertEqual(fields["state"].get("default"), "planned")
        self.assertEqual(int(fields["planned_cost"].get("precision") or 0), 2)
        self.assertTrue(fields["planned_cost"].get("read_only"), "planned_cost is calculated")

    def test_header_has_no_fields_of_the_task_text_that_contradict_docs(self):
        fields = _fields(_header())
        for absent in DEFECTIVE_HEADER:
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)

    def test_header_runtime_meta(self):
        """The DocType is installed with the same fields (not only the JSON file)."""
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        self.assertEqual(meta.get_field("products").options, CHILD)

    def test_mandatory_flags(self):
        fields = _fields(_header())
        for fieldname in REQUIRED:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in OPTIONAL:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields(self):
        """Organization, department and both warehouses are mandatory on save."""
        template = make_production_order()
        for omitted in ("organization", "department", "warehouse_output", "warehouse_materials", "business_line"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_products_table(self):
        meta = _child()
        self.assertEqual(meta.get("name"), CHILD)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "manufacturing")
        self.assertTrue(frappe.db.exists("DocType", CHILD), "child DocType is not installed")
        columns = {
            f["fieldname"] for f in meta["fields"]
            if f.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")
        }
        self.assertEqual(columns, ROW_COLUMNS)

        row = _fields(meta)
        self.assertEqual(row["item"]["fieldtype"], "Link")
        self.assertEqual(row["item"]["options"], "Item")
        self.assertEqual(row["item_variant"]["fieldtype"], "Link")
        self.assertEqual(row["item_variant"]["options"], "Item Variant")
        self.assertEqual(row["bom"]["fieldtype"], "Link")
        self.assertEqual(row["bom"]["options"], "Bill of Materials")
        for fieldname in ("qty", "produced_qty"):
            with self.subTest(float=fieldname):
                self.assertEqual(row[fieldname]["fieldtype"], "Float")
                self.assertEqual(int(row[fieldname].get("precision") or 0), 3)
        self.assertEqual(row["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(row["uom"]["options"], "uom_doctype")
        self.assertEqual(row["uom_doctype"]["fieldtype"], "Select")
        self.assertEqual(_options(row["uom_doctype"]), ["UOM", "Item UOM"])
        self.assertEqual(row["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(str(row["conversion_factor"].get("default")), "1")
        for fieldname in ("item", "bom", "qty", "uom"):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in ("item_variant", "produced_qty"):
            with self.subTest(optional=fieldname):
                self.assertFalse(row[fieldname].get("reqd"), f"{fieldname} must be optional")
        for absent in DEFECTIVE_ROW:
            with self.subTest(absent=absent):
                self.assertNotIn(absent, row)

    def test_product_row_required_fields_enforced_on_save(self):
        template = make_production_order()
        for omitted in ("item", "bom", "qty"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.products[0].set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_products_roundtrip(self):
        doc = make_production_order()
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.products), 1)
        row = reloaded.products[0]
        self.assertEqual(row.idx, 1)
        self.assertTrue(row.item)
        self.assertTrue(row.bom)
        self.assertEqual(frappe.db.get_value("Bill of Materials", row.bom, "item"), row.item)
        self.assertGreater(row.qty, 0)

    def test_defaults(self):
        doc = frappe.new_doc(DOCTYPE)
        self.assertEqual(doc.state, "planned")
        self.assertTrue(doc.posting_date)
        self.assertTrue(doc.posting_time)
        self.assertEqual(int(doc.deletion_mark or 0), 0)

    # ---------- numbering ----------

    def test_autoname_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_numbering_setting, make_organization

        organization = make_organization().name
        make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix="ЗВ",
            digits=8,
            scope_chars=0,
            reset="yearly",
        )
        first = make_production_order(organization=organization, posting_date="2026-12-30")
        second = make_production_order(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "ЗВ-00000001-26")
        self.assertEqual(second.name, "ЗВ-00000002-26")
        next_year = make_production_order(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ЗВ-00000001-27")

    def test_default_numbering_prefix_without_rule(self):
        doc = make_production_order()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    # ---------- platform ----------

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.manufacturing.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["manufacturing"]))
        for existing in ("Operation", "Bill of Materials"):
            with self.subTest(existing=existing):
                self.assertIn(existing, desk_names(platform.DESK["manufacturing"]), "existing DESK entries must be preserved")

    # ---------- permissions ----------

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        head = permissions["Керівник виробництва"]
        for ptype in ("read", "create", "write"):
            with self.subTest(head=ptype):
                self.assertTrue(head.get(ptype))
        self.assertNotIn("Менеджер сервісу", permissions)

    def test_permissions_roles(self):
        template = make_production_order()
        foreign = make_production_order()

        with self.as_user(["Керівник виробництва"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            own = _clean_copy(template)
            own.insert()
            self.assertTrue(own.has_permission("read"))
            own.comment = "edited by production manager"
            own.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "comment"), "edited by production manager")
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))

        with self.as_user(["Менеджер сервісу"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()

    # ---------- factory ----------

    def test_factory_make_order(self):
        doc = make_production_order()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(doc.state, "planned")
        self.assertEqual(len(doc.products), 1)
        for fieldname in ("organization", "department", "warehouse_output", "warehouse_materials", "business_line"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        self.assertEqual(frappe.db.get_value("Business Unit", doc.department, "unit_type"), "department")
        self.assertEqual(frappe.db.get_value("Business Unit", doc.warehouse_output, "unit_type"), "warehouse")
        self.assertEqual(frappe.db.get_value("Business Unit", doc.warehouse_materials, "unit_type"), "warehouse")
        self.assertGreaterEqual(str(doc.finish_date), str(doc.start_date))
        self.assertNotEqual(doc.name, make_production_order().name)

    def test_factory_accepts_overrides(self):
        doc = make_production_order(comment="override", posting_date="2026-05-05")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")

    # ---------- translations ----------

    def test_translations(self):
        path = MANUFACTURING / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        labels = {DOCTYPE, CHILD}
        for meta in (_header(), _child()):
            labels |= {f["label"] for f in meta["fields"] if f.get("label")}
        for key in sorted(labels):
            with self.subTest(source=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
