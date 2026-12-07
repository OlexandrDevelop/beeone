# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""ZAK-039: Supplier Return (Повернення постачальнику) structure.

Source of truth is docs/закупівлі/повернення-постачальнику.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- the table is `inventory` (task text: `items`); the DocType of its rows is `Supplier Return Item`
  (the folder of the write set);
- the basis document is `base_receipt` (task text: `purchase_receipt`);
- `operation_kind` (enum supplier_return_operation_kind: to_supplier, to_consignor), `contract`, `department`,
  `currency`, `exchange_rate`, `exchange_multiplicity`, `vat_taxation` are mandatory in the docs
  (task text: `contract` optional); `amount_includes_vat`, `restore_order_balance` are Check fields;
  `return_reason` is Data(250); `deletion_mark` is not in the docs, so it is neither required nor forbidden;
- the rows carry `item_variant`, `batch`, `bin`, `uom_doctype` + `uom` (the composite «Одиниця виміру»),
  `conversion_factor`, `vat_rate`, `total`, `receipt_row`, `row_supplier_order`;
- numbering is `Numbering Setting` («numbering»), the two-digit year of the period is in the globally
  unique name: ВП-26-00000001 (task text: `ВП-.YYYY.-.#####`);
- the DESK section is the existing key `purchases` (shown as «Закупівлі» by core/desk.py);
- rights follow the docs «Права»: Комірник and Закупівельник read/create/submit, Керівник everything,
  Бухгалтер-обліковець read only.

Not covered here (deferred: the needed objects are outside this task or belong to later tasks):
the table `serial_numbers` (its DocType is not in the write set), totals recalculation, posting checks
and movements (ZAK-040), RLS by organizations/warehouses, filling by the basis (А9з).
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Supplier Return"
CHILD = "Supplier Return Item"
PURCHASES = Path(__file__).resolve().parents[2] / "purchases"
FOLDER = PURCHASES / "doctype" / "supplier_return"
CHILD_FOLDER = PURCHASES / "doctype" / "supplier_return_item"
CONTROLLER = "beeone_app.purchases.doctype.supplier_return.supplier_return"
CHILD_CONTROLLER = "beeone_app.purchases.doctype.supplier_return_item.supplier_return_item"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "operation_kind": "Select",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "base_receipt": "Link",
    "warehouse": "Link",
    "department": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "restore_order_balance": "Check",
    "return_reason": "Data",
    "responsible": "Link",
    "comment": "Text",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "inventory": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "base_receipt": "Purchase Receipt",
    "warehouse": "Business Unit",
    "department": "Business Unit",
    "currency": "Currency",
    "responsible": "Employee",
    "inventory": CHILD,
}

# stored columns of the table «Запаси»: the documented columns without `idx` (a Frappe standard column);
# the composite «Одиниця виміру» is stored as uom_doctype + uom, plus conversion_factor
ROW_COLUMNS = {
    "item", "item_variant", "batch", "bin", "qty", "uom_doctype", "uom", "conversion_factor", "price", "amount",
    "vat_rate", "vat_amount", "total", "receipt_row", "row_supplier_order",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "supplier_return.json")


def _child():
    return _load(CHILD_FOLDER / "supplier_return_item.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def make_supplier_return(**values):
    try:
        from beeone_app.tests.factories.purchases import make_supplier_return as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_supplier_return is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestZak039SupplierReturnStructure(BeeOneTestCase):
    """Structure contract for the Supplier Return document (ZAK-039)."""

    def test_supplier_return_submittable(self):
        meta = _header()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(str(meta.get("module")).strip().lower(), "purchases")
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertEqual(meta.get("title_field"), "number")  # T-2739
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE))
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Purchases")

    def test_class_is_beeone_document(self):
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.SupplierReturn, BeeOneDocument))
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
        self.assertEqual(int(fields["return_reason"].get("length") or 0), 250)
        self.assertEqual(sorted(_options(fields["vat_taxation"])), ["export", "not_taxable", "taxable"])
        self.assertEqual(fields["vat_taxation"].get("default"), "taxable")
        kinds = _options(fields["operation_kind"])
        self.assertEqual(sorted(kinds), ["to_consignor", "to_supplier"])
        self.assertEqual(kinds[0], "to_supplier", "the first option is the default: «Повернення постачальнику»")
        self.assertEqual(fields["operation_kind"].get("default"), "to_supplier")
        for fieldname in ("restore_order_balance", "amount_includes_vat"):
            with self.subTest(default=fieldname):
                self.assertFalse(fields[fieldname].get("default") in (1, "1"), "off by default")
        for fieldname in ("document_amount", "vat_amount"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"), f"{fieldname} is calculated")

    def test_header_has_no_fields_of_the_task_text_that_contradict_docs(self):
        fields = _fields(_header())
        # the basis is `base_receipt`, the table is `inventory`, the author is the standard `owner`
        for absent in ("purchase_receipt", "items", "owner_user"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)

    def test_header_runtime_meta(self):
        """The DocType is installed with the same fields (not only the JSON file)."""
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        self.assertEqual(meta.get_field("inventory").options, CHILD)

    def test_mandatory_flags(self):
        fields = _fields(_header())
        required = (
            "posting_date", "posting_time", "operation_kind", "organization", "counterparty", "contract",
            "warehouse", "department", "currency", "exchange_rate", "exchange_multiplicity", "vat_taxation",
        )
        optional = (
            "base_receipt", "restore_order_balance", "return_reason", "responsible", "comment",
            "amount_includes_vat", "document_amount", "vat_amount",
        )
        for fieldname in required:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in optional:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields(self):
        """A document missing a mandatory header field is rejected by the server."""
        template = make_supplier_return()
        for omitted in ("organization", "counterparty", "contract", "warehouse", "department", "currency"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_items_table(self):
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
        self.assertEqual(row["bin"]["options"], "Storage Bin")
        self.assertEqual(row["qty"]["fieldtype"], "Float")
        self.assertEqual(int(row["qty"].get("precision") or 0), 3)
        for fieldname in ("price", "amount", "vat_amount", "total"):
            with self.subTest(currency=fieldname):
                self.assertEqual(row[fieldname]["fieldtype"], "Currency")
        self.assertEqual(row["vat_rate"]["fieldtype"], "Link")
        self.assertEqual(row["vat_rate"]["options"], "VAT Rate")
        self.assertEqual(row["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(row["uom"]["options"], "uom_doctype")
        self.assertEqual(row["uom_doctype"]["fieldtype"], "Select")
        self.assertEqual(_options(row["uom_doctype"]), ["UOM", "Item UOM"])
        self.assertEqual(row["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(int(row["conversion_factor"].get("precision") or 0), 3)
        self.assertEqual(str(row["conversion_factor"].get("default")), "1")
        self.assertEqual(row["receipt_row"]["fieldtype"], "Int")
        self.assertEqual(row["row_supplier_order"]["fieldtype"], "Link")
        self.assertEqual(row["row_supplier_order"]["options"], "Supplier Order")
        for fieldname in ("item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"), f"{fieldname} must be required")
        # variant, batch and bin are required only conditionally (item/warehouse settings), not statically
        for fieldname in ("item_variant", "batch", "bin", "receipt_row", "row_supplier_order"):
            with self.subTest(optional=fieldname):
                self.assertFalse(row[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_item_row_required_fields_enforced_on_save(self):
        template = make_supplier_return()
        for omitted in ("item", "qty", "price", "amount", "vat_rate"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.inventory[0].set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_autoname_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_numbering_setting, make_organization

        organization = make_organization().name
        make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix="ВП",
            digits=8,
            scope_chars=0,
            reset="yearly",
        )
        first = make_supplier_return(organization=organization, posting_date="2026-12-30")
        second = make_supplier_return(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "ВП-00000001-26")
        self.assertEqual(second.name, "ВП-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ВП-00000003-26")
        next_year = make_supplier_return(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ВП-00000001-27")

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.purchases.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["purchases"]))
        for existing in ("Supplier Order State", "Supplier Order", "Purchase Receipt"):
            with self.subTest(existing=existing):
                self.assertIn(existing, desk_names(platform.DESK["purchases"]), "existing DESK entries must be preserved")
        for existing in ("Supplier Order", "Purchase Receipt"):
            with self.subTest(existing=existing):
                self.assertIn(existing, platform.POSTED_EDITABLE, "existing registrations must be preserved")

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        for role in ("Комірник", "Закупівельник"):
            entry = permissions[role]
            for ptype in ("read", "create", "write", "submit"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(entry.get(ptype))
            for ptype in ("cancel", "delete"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertFalse(entry.get(ptype))
        head = permissions["Керівник"]
        for ptype in ("read", "create", "write", "submit", "cancel", "amend", "delete"):
            with self.subTest(head=ptype):
                self.assertTrue(head.get(ptype))
        accountant = permissions["Бухгалтер-обліковець"]
        self.assertTrue(accountant.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(accountant=ptype):
                self.assertFalse(accountant.get(ptype))

    def test_permissions_roles(self):
        template = make_supplier_return()
        foreign = make_supplier_return()
        # the goods returned are on the warehouse before the date of the return (balance control in time)
        from datetime import date, timedelta

        from frappe.beeone.registers.posting import Moment
        from beeone_app.tests.factories.inventory import put_bin_stock, put_stock

        early = Moment(date(2026, 1, 1), timedelta(0), frappe.utils.now_datetime(), "zak039")
        for doc in (template, foreign):
            for row in doc.inventory:
                put_stock(doc.organization, doc.warehouse, row.item, 10, amount=100, moment=early)
                put_bin_stock(doc.organization, doc.warehouse, row.item, 10, moment=early)

        for role in ("Закупівельник", "Комірник"):
            with self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
                own = _clean_copy(template)
                own.insert()
                self.assertTrue(own.has_permission("read"))
                own.comment = f"edited by {role}"
                own.save()
                own.submit()
                self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
                self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
                self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
                for ptype in ("cancel", "delete"):
                    with self.subTest(role=role, ptype=ptype):
                        self.assertFalse(frappe.has_permission(DOCTYPE, ptype))

        with self.as_user(["Бухгалтер-обліковець"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(accountant=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "accountant edit"
            with self.assertRaises(frappe.PermissionError):
                doc.save()

        with self.as_user(["Менеджер з продажу"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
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

    def test_factory_make_return(self):
        doc = make_supplier_return()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(doc.operation_kind, "to_supplier")
        self.assertEqual(len(doc.inventory), 1)
        for fieldname in ("organization", "counterparty", "contract", "currency", "warehouse", "department"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(contract.counterparty, doc.counterparty)
        self.assertEqual(contract.organization, doc.organization)
        self.assertEqual(contract.contract_kind, "with_supplier")
        row = doc.inventory[0]
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertTrue(row.item)
        self.assertGreater(row.qty, 0)
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.inventory), 1)
        self.assertEqual(reloaded.inventory[0].item, row.item)
        self.assertNotEqual(doc.name, make_supplier_return().name)

    def test_factory_accepts_overrides(self):
        doc = make_supplier_return(comment="override", posting_date="2026-05-05", return_reason="defect")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "return_reason"), "defect")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")

    def test_factory_links_base_receipt(self):
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        receipt = make_purchase_receipt()
        doc = make_supplier_return(
            base_receipt=receipt.name,
            organization=receipt.organization,
            counterparty=receipt.counterparty,
            contract=receipt.contract,
        )
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "base_receipt"), receipt.name)

    def test_translations(self):
        path = PURCHASES / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, CHILD, "to_supplier", "to_consignor"):
            with self.subTest(key=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
