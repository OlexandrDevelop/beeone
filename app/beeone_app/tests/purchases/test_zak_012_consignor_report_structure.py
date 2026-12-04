# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ZAK-012: Consignor Report (Звіт комітенту) structure.

Source of truth is docs/закупівлі/звіт-комітенту.md. Where the task text differs from the docs, the tests follow
the docs:
- the table is `inventory` (task text: `items`); its rows are `Consignor Report Item`; the row columns are
  `row_commission_percent` / `row_commission_amount` (task text: `commission_rate` / `commission_amount`);
- the totals are `document_amount` (task text: `sales_amount`), `vat_amount`, `commission_amount`, `payable_amount`;
- `contract`, `department`, `currency`, `exchange_rate`, `exchange_multiplicity`, `vat_taxation`, `period_from`,
  `period_to`, `commission_percent` are mandatory (the task text makes only organization and counterparty so);
- numbering is `Numbering Setting` («numbering»), not `ЗКМ-.YYYY.-.#####`; the docs give no prefix, so none is tested;
- rights: Закупівельник and Бухгалтер-обліковець read/create/submit, Керівник everything.

Not covered here (deferred: objects or behaviour of later tasks): `incoming_tax_invoice` (no registered incoming
tax invoice DocType yet), А11з/А12з, totals recalculation, posting checks and movements, RLS.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Consignor Report"
CHILD = "Consignor Report Item"
PURCHASES = Path(__file__).resolve().parents[2] / "purchases"
FOLDER = PURCHASES / "doctype" / "consignor_report"
CHILD_FOLDER = PURCHASES / "doctype" / "consignor_report_item"
CONTROLLER = "beeone_app.purchases.doctype.consignor_report.consignor_report"
CHILD_CONTROLLER = "beeone_app.purchases.doctype.consignor_report_item.consignor_report_item"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "period_from": "Date",
    "period_to": "Date",
    "department": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "commission_percent": "Percent",
    "responsible": "Link",
    "comment": "Text",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "commission_amount": "Currency",
    "payable_amount": "Currency",
    "deletion_mark": "Check",
    "inventory": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "department": "Business Unit",
    "currency": "Currency",
    "responsible": "Employee",
    "inventory": CHILD,
}

ROW_COLUMNS = {
    "item", "item_variant", "batch", "qty", "uom_doctype", "uom", "conversion_factor", "price", "amount",
    "vat_rate", "vat_amount", "total", "row_commission_percent", "row_commission_amount",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "consignor_report.json")


def _child():
    return _load(CHILD_FOLDER / "consignor_report_item.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def make_consignor_report(**values):
    try:
        from beeone_app.tests.factories.purchases import make_consignor_report as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_consignor_report is missing") from exc
    return factory(**values)


def _clean_copy(source):
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestZak012ConsignorReportStructure(HiveFirmTestCase):
    """Structure contract for the Consignor Report document (ZAK-012)."""

    def test_consignor_report_submittable(self):
        meta = _header()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(str(meta.get("module")).strip().lower(), "purchases")
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE))
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Purchases")

    def test_class_is_beeone_document(self):
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.ConsignorReport, HiveFirmDocument))
        importlib.import_module(CHILD_CONTROLLER)

    def test_header_fields(self):
        fields = _fields(_header())
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].get("options"), target)
        self.assertEqual(int(fields["exchange_rate"].get("precision") or 0), 4)
        self.assertEqual(str(fields["exchange_rate"].get("default")), "1")
        self.assertEqual(str(fields["exchange_multiplicity"].get("default")), "1")
        self.assertEqual(fields["posting_date"].get("default"), "Today")
        self.assertEqual(fields["posting_time"].get("default"), "Now")
        self.assertEqual(sorted(_options(fields["vat_taxation"])), ["export", "not_taxable", "taxable"])
        self.assertEqual(fields["vat_taxation"].get("default"), "taxable")
        for fieldname in ("document_amount", "vat_amount", "commission_amount", "payable_amount"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"), f"{fieldname} is calculated")

    def test_header_has_no_fields_of_the_task_text_that_contradict_docs(self):
        fields = _fields(_header())
        for absent in ("operation_kind", "items", "sales_amount", "owner_user"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)

    def test_header_runtime_meta(self):
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        self.assertEqual(meta.get_field("inventory").options, CHILD)

    def test_mandatory_flags(self):
        fields = _fields(_header())
        required = (
            "posting_date", "posting_time", "organization", "counterparty", "contract", "period_from", "period_to",
            "department", "currency", "exchange_rate", "exchange_multiplicity", "vat_taxation", "commission_percent",
        )
        optional = (
            "amount_includes_vat", "responsible", "comment", "document_amount", "vat_amount", "commission_amount",
            "payable_amount",
        )
        for fieldname in required:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in optional:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields_enforced_on_save(self):
        template = make_consignor_report()
        for omitted in (
            "organization", "counterparty", "contract", "period_from", "period_to", "department", "currency",
        ):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_items_table_fields(self):
        meta = _child()
        self.assertEqual(meta.get("name"), CHILD)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "purchases")
        self.assertTrue(frappe.db.exists("DocType", CHILD))
        columns = {
            f["fieldname"] for f in meta["fields"]
            if f.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")
        }
        self.assertEqual(columns, ROW_COLUMNS)

        row = _fields(meta)
        self.assertEqual(row["item"]["fieldtype"], "Link")
        self.assertEqual(row["item"]["options"], "Item")
        self.assertEqual(row["item_variant"]["options"], "Item Variant")
        self.assertEqual(row["batch"]["options"], "Item Batch")
        self.assertEqual(row["qty"]["fieldtype"], "Float")
        self.assertEqual(int(row["qty"].get("precision") or 0), 3)
        for fieldname in ("price", "amount", "vat_amount", "total", "row_commission_amount"):
            with self.subTest(currency=fieldname):
                self.assertEqual(row[fieldname]["fieldtype"], "Currency")
        self.assertEqual(row["row_commission_percent"]["fieldtype"], "Percent")
        self.assertEqual(row["vat_rate"]["options"], "VAT Rate")
        self.assertEqual(row["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(row["uom"]["options"], "uom_doctype")
        self.assertEqual(_options(row["uom_doctype"]), ["UOM", "Item UOM"])
        self.assertEqual(row["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(str(row["conversion_factor"].get("default")), "1")
        for fieldname in (
            "item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total",
            "row_commission_percent", "row_commission_amount",
        ):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in ("item_variant", "batch"):
            with self.subTest(optional=fieldname):
                self.assertFalse(row[fieldname].get("reqd"), f"{fieldname} must be optional")
        for absent in ("commission_rate", "commission_amount", "variant"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, row)

    def test_items_table_holds_sold_goods_amounts_and_commission(self):
        doc = make_consignor_report()
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.inventory), 1)
        row = reloaded.inventory[0]
        self.assertTrue(row.item)
        self.assertEqual(row.qty, 2)
        self.assertEqual(row.price, 10)
        self.assertEqual(row.amount, 20)
        self.assertEqual(row.row_commission_percent, 10)
        self.assertAlmostEqual(row.row_commission_amount, round(row.total * 0.1, 2), places=2)
        self.assertAlmostEqual(reloaded.commission_amount, row.row_commission_amount, places=2)
        self.assertAlmostEqual(reloaded.payable_amount, reloaded.document_amount - reloaded.commission_amount, places=2)

    def test_item_row_required_fields_enforced_on_save(self):
        template = make_consignor_report()
        for omitted in ("item", "qty", "price", "amount", "row_commission_percent"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.inventory[0].set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_numbering_unique_names(self):
        first = make_consignor_report()
        second = make_consignor_report()
        self.assertTrue(frappe.db.exists(DOCTYPE, first.name))
        self.assertNotEqual(first.name, second.name)
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertNotIn(copy.name, (first.name, second.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.purchases.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["purchases"]))
        self.assertIn("Supplier Order", desk_names(platform.DESK["purchases"]), "existing DESK entries must be preserved")
        self.assertIn("Purchase Receipt", platform.POSTED_EDITABLE, "existing entries must be preserved")

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        for role in ("Закупівельник", "Бухгалтер-обліковець"):
            for ptype in ("read", "create", "write", "submit"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(permissions[role].get(ptype))
            for ptype in ("cancel", "delete"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertFalse(permissions[role].get(ptype))
        for ptype in ("read", "create", "write", "submit", "cancel", "amend", "delete"):
            with self.subTest(head=ptype):
                self.assertTrue(permissions["Керівник"].get(ptype))

    def test_permissions_roles(self):
        template = make_consignor_report()
        foreign = make_consignor_report()

        for role in ("Закупівельник", "Бухгалтер-обліковець"):
            with self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
                own = _clean_copy(template)
                own.insert()
                self.assertTrue(own.has_permission("read"))
                own.comment = f"edited by {role}"
                own.save()
                own.submit()
                self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
                self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
                for ptype in ("cancel", "delete"):
                    with self.subTest(role=role, ptype=ptype):
                        self.assertFalse(frappe.has_permission(DOCTYPE, ptype))

        for role in ("Менеджер з продажу", "Комірник", "Касир"):
            with self.as_user([role]):
                with self.subTest(denied=role):
                    self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                    with self.assertRaises(frappe.PermissionError):
                        frappe.get_list(DOCTYPE, pluck="name")
                    with self.assertRaises(frappe.PermissionError):
                        _clean_copy(template).insert()

        with self.as_user(["Керівник"]):
            for ptype in ("read", "create", "write", "submit", "cancel", "delete"):
                with self.subTest(head=ptype):
                    self.assertTrue(frappe.has_permission(DOCTYPE, ptype))
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)

    def test_factory_make_report(self):
        doc = make_consignor_report()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(len(doc.inventory), 1)
        for fieldname in ("organization", "counterparty", "contract", "currency", "department"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(contract.counterparty, doc.counterparty)
        self.assertEqual(contract.organization, doc.organization)
        self.assertEqual(contract.contract_kind, "with_consignor")
        self.assertNotEqual(doc.name, make_consignor_report().name)

    def test_factory_accepts_overrides(self):
        doc = make_consignor_report(comment="override", period_to="2026-05-20")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "period_to")), "2026-05-20")

    def test_translations(self):
        path = PURCHASES / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
