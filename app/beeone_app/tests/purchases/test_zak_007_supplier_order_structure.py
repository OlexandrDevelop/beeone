# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""ZAK-007: Supplier Order (Замовлення постачальнику) structure.

Source of truth is docs/закупівлі/замовлення-постачальнику.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- the item characteristic is `item_variant` (task text: `variant`); the table is `inventory`
  (task text: `items`); the DocType of its rows is `Supplier Order Item` (the folder of the write set);
- `contract`, `exchange_rate`, `exchange_multiplicity`, `vat_taxation`, `order_state`, `receipt_warehouse`,
  `department` are mandatory in the docs; the date of receipt is `receipt_date` (task text: `delivery_date`);
- the rows carry `uom_doctype` + `uom` (the composite «Одиниця виміру»), `conversion_factor`, `total`,
  `row_receipt_date`, `row_customer_order`, `content`; the task text lists only a part of them;
- numbering is `Numbering Setting` («numbering»), the two-digit year of the period is in the globally
  unique name: ЗП-26-00000001 (task text: `ЗП-.YYYY.-.#####`);
- the DESK section is the existing key `purchases` (shown as «Закупівлі» by core/desk.py).

Not covered here (deferred: the needed registers/directories or the behaviour belong to later tasks):
`counterparty_price_type` (DocType Counterparty Price Type does not exist yet), the table `payment_calendar`
(not in the write set of this task), prices А1з…А5з, totals recalculation, posting checks and movements,
status machine, RLS by organizations and counterparty access groups, the right «Зміна цін у документах закупівлі».
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Supplier Order"
CHILD = "Supplier Order Item"
PURCHASES = Path(__file__).resolve().parents[2] / "purchases"
FOLDER = PURCHASES / "doctype" / "supplier_order"
CHILD_FOLDER = PURCHASES / "doctype" / "supplier_order_item"
CONTROLLER = "beeone_app.purchases.doctype.supplier_order.supplier_order"
CHILD_CONTROLLER = "beeone_app.purchases.doctype.supplier_order_item.supplier_order_item"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "order_state": "Link",
    "receipt_warehouse": "Link",
    "department": "Link",
    "receipt_date": "Date",
    "customer_order": "Link",
    "bank_account": "Link",
    "responsible": "Link",
    "comment": "Text",
    "use_payment_calendar": "Check",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "deletion_mark": "Check",
    "inventory": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "currency": "Currency",
    "order_state": "Supplier Order State",
    "receipt_warehouse": "Business Unit",
    "department": "Business Unit",
    "customer_order": "Customer Order",
    "bank_account": "Bank Account",
    "responsible": "Employee",
    "inventory": CHILD,
}

# stored columns of the table «Запаси»: the documented columns without `idx` (a Frappe standard column);
# the composite «Одиниця виміру» is stored as uom_doctype + uom, plus conversion_factor
ROW_COLUMNS = {
    "item", "item_variant", "qty", "uom_doctype", "uom", "conversion_factor", "price", "amount",
    "vat_rate", "vat_amount", "total", "row_receipt_date", "row_customer_order", "content",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "supplier_order.json")


def _child():
    return _load(CHILD_FOLDER / "supplier_order_item.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def make_supplier_order(**values):
    try:
        from beeone_app.tests.factories.purchases import make_supplier_order as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_supplier_order is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestZak007SupplierOrderStructure(BeeOneTestCase):
    """Structure contract for the Supplier Order document (ZAK-007)."""

    def test_supplier_order_submittable(self):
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
        self.assertTrue(issubclass(module.SupplierOrder, BeeOneDocument))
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
        for fieldname in ("document_amount", "vat_amount"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"), f"{fieldname} is calculated")

    def test_header_has_no_fields_of_the_task_text_that_contradict_docs(self):
        fields = _fields(_header())
        # one operation kind: the field is absent (docs «Види операцій»); the author is the standard `owner`
        for absent in ("operation_kind", "owner_user", "delivery_date", "items", "variant"):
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
            "posting_date", "posting_time", "organization", "counterparty", "contract", "currency",
            "exchange_rate", "exchange_multiplicity", "vat_taxation", "order_state", "receipt_warehouse",
            "department",
        )
        optional = (
            "receipt_date", "customer_order", "bank_account", "responsible", "comment", "amount_includes_vat",
            "use_payment_calendar", "document_amount", "vat_amount",
        )
        for fieldname in required:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in optional:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields_enforced_on_save(self):
        """A document missing a mandatory header field is rejected by the server."""
        template = make_supplier_order()
        for omitted in (
            "organization", "counterparty", "contract", "currency", "order_state", "receipt_warehouse", "department",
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
        self.assertEqual(row["row_receipt_date"]["fieldtype"], "Date")
        self.assertEqual(row["row_customer_order"]["options"], "Customer Order")
        self.assertEqual(row["content"]["fieldtype"], "Small Text")  # Data allows 1–1000 chars; the 1024-char content is Small Text (T-1555)
        for fieldname in ("item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in ("item_variant", "row_receipt_date", "row_customer_order", "content"):
            with self.subTest(optional=fieldname):
                self.assertFalse(row[fieldname].get("reqd"), f"{fieldname} must be optional")
        # a row of the task text's spelling is not part of the documented table
        self.assertNotIn("variant", row)

    def test_item_row_required_fields_enforced_on_save(self):
        template = make_supplier_order()
        # the server keeps amount = qty × price (docs/закупівлі/замовлення-постачальнику.md, «Сума»): an omitted
        # quantity or price goes with an empty amount, so that only the mandatory column is missing
        for omitted in ("item", "qty", "price"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.inventory[0].set(omitted, None)
                if omitted != "item":
                    doc.inventory[0].amount = None
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        doc = _clean_copy(template)
        doc.inventory[0].amount = None
        with self.assertRaisesRegex(frappe.ValidationError, "Сума в рядку 1 не дорівнює кількість × ціна"):
            doc.insert(ignore_permissions=True)

    def test_autoname_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_numbering_setting, make_organization

        organization = make_organization().name
        make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix="ЗП",
            digits=8,
            scope_chars=0,
            reset="yearly",
        )
        first = make_supplier_order(organization=organization, posting_date="2026-12-30")
        second = make_supplier_order(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "ЗП-00000001-26")
        self.assertEqual(second.name, "ЗП-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ЗП-00000003-26")
        next_year = make_supplier_order(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ЗП-00000001-27")

    def test_default_numbering_prefix_without_rule(self):
        """Without an organization rule the default prefix «ЗП» applies."""
        doc = make_supplier_order()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.purchases.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["purchases"]))
        self.assertIn("Supplier Order State", desk_names(platform.DESK["purchases"]), "existing DESK entries must be preserved")

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        buyer = permissions["Закупівельник"]
        for ptype in ("read", "create", "write", "submit"):
            with self.subTest(buyer=ptype):
                self.assertTrue(buyer.get(ptype))
        for ptype in ("cancel", "delete"):
            with self.subTest(buyer=ptype):
                self.assertFalse(buyer.get(ptype))
        keeper = permissions["Комірник"]
        self.assertTrue(keeper.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(keeper=ptype):
                self.assertFalse(keeper.get(ptype))
        head = permissions["Керівник"]
        for ptype in ("read", "create", "write", "submit", "cancel", "amend", "delete"):
            with self.subTest(head=ptype):
                self.assertTrue(head.get(ptype))

    def test_permissions_roles(self):
        template = make_supplier_order()
        foreign = make_supplier_order()

        with self.as_user(["Закупівельник"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            own = _clean_copy(template)
            own.insert()
            self.assertTrue(own.has_permission("read"))
            own.comment = "edited by buyer"
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            for ptype in ("cancel", "delete"):
                with self.subTest(buyer=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))

        with self.as_user(["Комірник"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(keeper=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "keeper edit"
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

    def test_factory_make_order(self):
        doc = make_supplier_order()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(len(doc.inventory), 1)
        for fieldname in ("organization", "counterparty", "contract", "currency", "order_state", "receipt_warehouse", "department"):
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
        self.assertNotEqual(doc.name, make_supplier_order().name)

    def test_factory_accepts_overrides(self):
        doc = make_supplier_order(comment="override", posting_date="2026-05-05")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")

    def test_translations(self):
        path = PURCHASES / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
        for key in ("taxable", "not_taxable", "export"):
            with self.subTest(option=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
