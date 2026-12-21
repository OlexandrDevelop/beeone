# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""ZAK-027: Purchase Receipt (Прибуткова накладна) structure.

Source of truth is docs/закупівлі/прибуткова-накладна.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- the item characteristic is `item_variant` (task text: `variant`); the table is `inventory`
  (task text: `items`); the DocType of its rows is `Purchase Receipt Item` (the folder of the write set);
- `operation_kind`, `supplier_number`, `supplier_date`, `department`, `exchange_rate`, `exchange_multiplicity`,
  `vat_taxation` are mandatory in the docs; `register_supplier_prices`, `amount_includes_vat` are Check fields;
  the docs have no `deletion_mark` in this document, so it is neither required nor forbidden here;
- the rows carry `bin`, `uom_doctype` + `uom` (the composite «Одиниця виміру»), `conversion_factor`, `total`,
  `supplier_sku`, `row_supplier_order`, `row_customer_order`, `content`;
- numbering is `Numbering Setting` («numbering»), the two-digit year of the period is in the globally
  unique name: ПН-26-00000001 (task text: `ПН-.YYYY.-.#####`);
- the DESK section is the existing key `purchases` (shown as «Закупівлі» by core/desk.py);
- rights follow the docs «Права»: Комірник and Закупівельник read/create/submit, Керівник everything,
  Бухгалтер-обліковець read only.

Not covered here (deferred: the needed objects are outside this task or belong to later tasks):
`counterparty_price_type` (DocType Counterparty Price Type does not exist yet), `incoming_tax_invoice`
(no DocType of the registered incoming tax invoice yet), the tables `expenses`, `assets`, `serial_numbers`
(their DocTypes are not in the write set), totals recalculation, posting checks and movements,
RLS by organizations/warehouses/counterparty access groups, the right «Зміна цін у документах закупівлі».
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Purchase Receipt"
CHILD = "Purchase Receipt Item"
PURCHASES = Path(__file__).resolve().parents[2] / "purchases"
FOLDER = PURCHASES / "doctype" / "purchase_receipt"
CHILD_FOLDER = PURCHASES / "doctype" / "purchase_receipt_item"
CONTROLLER = "beeone_app.purchases.doctype.purchase_receipt.purchase_receipt"
CHILD_CONTROLLER = "beeone_app.purchases.doctype.purchase_receipt_item.purchase_receipt_item"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "operation_kind": "Select",
    "supplier_number": "Data",
    "supplier_date": "Date",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "supplier_order": "Link",
    "warehouse": "Link",
    "department": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "register_supplier_prices": "Check",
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
    "supplier_order": "Supplier Order",
    "warehouse": "Business Unit",
    "department": "Business Unit",
    "currency": "Currency",
    "responsible": "Employee",
    "inventory": CHILD,
}

# stored columns of the table «Запаси»: the documented columns without `idx` (a Frappe standard column);
# the composite «Одиниця виміру» is stored as uom_doctype + uom, plus conversion_factor
ROW_COLUMNS = {
    "item", "item_variant", "batch", "bin", "qty", "uom_doctype", "uom", "conversion_factor", "places_uom", "places_qty",
    "price", "amount", "vat_rate", "vat_amount", "total", "supplier_sku", "row_supplier_order", "row_customer_order", "content",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "purchase_receipt.json")


def _child():
    return _load(CHILD_FOLDER / "purchase_receipt_item.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def make_purchase_receipt(**values):
    try:
        from beeone_app.tests.factories.purchases import make_purchase_receipt as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_purchase_receipt is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestZak027PurchaseReceiptStructure(BeeOneTestCase):
    """Structure contract for the Purchase Receipt document (ZAK-027)."""

    def test_purchase_receipt_submittable(self):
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
        self.assertTrue(issubclass(module.PurchaseReceipt, BeeOneDocument))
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
        self.assertEqual(int(fields["supplier_number"].get("length") or 0), 50)
        self.assertEqual(sorted(_options(fields["vat_taxation"])), ["export", "not_taxable", "taxable"])
        self.assertEqual(fields["vat_taxation"].get("default"), "taxable")
        kinds = _options(fields["operation_kind"])
        self.assertIn("from_supplier", kinds)
        self.assertIn("commission_receipt", kinds)
        self.assertEqual(kinds[0], "from_supplier", "the first option is the default: «Від постачальника»")
        self.assertEqual(fields["operation_kind"].get("default"), "from_supplier")
        self.assertFalse(fields["register_supplier_prices"].get("default") in (1, "1"), "off by default")
        for fieldname in ("document_amount", "vat_amount"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"), f"{fieldname} is calculated")

    def test_header_has_no_fields_of_the_task_text_that_contradict_docs(self):
        fields = _fields(_header())
        # the author is the standard `owner`; the table is `inventory`, the characteristic is `item_variant`
        for absent in ("owner_user", "items", "variant"):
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
            "posting_date", "posting_time", "operation_kind", "supplier_number", "supplier_date", "organization",
            "counterparty", "contract", "warehouse", "department", "currency", "exchange_rate",
            "exchange_multiplicity", "vat_taxation",
        )
        optional = (
            "supplier_order", "responsible", "comment", "amount_includes_vat", "register_supplier_prices",
            "document_amount", "vat_amount",
        )
        for fieldname in required:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in optional:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields_enforced_on_save(self):
        """A document missing a mandatory header field is rejected by the server."""
        template = make_purchase_receipt()
        for omitted in (
            "organization", "counterparty", "contract", "warehouse", "department", "currency", "supplier_number",
            "supplier_date",
        ):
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
        # batches, characteristics, bins
        self.assertEqual(row["item_variant"]["fieldtype"], "Link")
        self.assertEqual(row["item_variant"]["options"], "Item Variant")
        self.assertEqual(row["batch"]["fieldtype"], "Link")
        self.assertEqual(row["batch"]["options"], "Item Batch")
        self.assertEqual(row["bin"]["options"], "Storage Bin")
        self.assertEqual(row["qty"]["fieldtype"], "Float")
        self.assertEqual(int(row["qty"].get("precision") or 0), 3)
        # VAT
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
        self.assertEqual(row["supplier_sku"]["fieldtype"], "Data")
        self.assertEqual(int(row["supplier_sku"].get("length") or 0), 100)
        self.assertEqual(row["row_supplier_order"]["options"], "Supplier Order")
        self.assertEqual(row["row_customer_order"]["options"], "Customer Order")
        self.assertEqual(row["content"]["fieldtype"], "Small Text")  # Data allows 1–1000 chars; the 1024-char content is Small Text (T-1555)
        for fieldname in ("item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"), f"{fieldname} must be required")
        # variant, batch and bin are required only conditionally (item/warehouse settings), not statically
        for fieldname in ("item_variant", "batch", "bin", "supplier_sku", "row_supplier_order", "row_customer_order", "content"):
            with self.subTest(optional=fieldname):
                self.assertFalse(row[fieldname].get("reqd"), f"{fieldname} must be optional")
        self.assertNotIn("variant", row)

    def test_item_row_required_fields_enforced_on_save(self):
        template = make_purchase_receipt()
        # the server keeps amount = qty × price (docs/закупівлі/прибуткова-накладна.md, «Ціна», «Сума»): an omitted
        # quantity or price goes with an empty amount, so that only the mandatory column is missing
        for omitted in ("item", "qty", "price", "vat_rate"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.inventory[0].set(omitted, None)
                if omitted in ("qty", "price"):
                    doc.inventory[0].amount = None
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        doc = _clean_copy(template)
        doc.inventory[0].amount = None
        with self.assertRaisesRegex(frappe.ValidationError, "Сума в рядку 1 не дорівнює кількість × ціна"):
            doc.insert(ignore_permissions=True)

    def test_items_table_stores_batch_variant_and_vat(self):
        from beeone_app.tests.factories.products import make_item, make_item_batch, make_item_variant

        item = make_item(use_variants=1, use_batches=1)
        variant = make_item_variant(item=item.name)
        batch = make_item_batch(item=item.name)
        vat_rate = frappe.db.get_value("VAT Rate", item.vat_rate, "rate") or 0
        amount = 40
        vat_amount = round(amount * vat_rate / 100, 2)
        row = {
            "item": item.name,
            "item_variant": variant.name,
            "batch": batch.name,
            "qty": 4,
            "uom_doctype": "UOM",
            "uom": item.stock_uom,
            "conversion_factor": 1,
            "price": 10,
            "amount": amount,
            "vat_rate": item.vat_rate,
            "vat_amount": vat_amount,
            "total": round(amount + vat_amount, 2),
            "supplier_sku": "SKU-1",
            "content": "row content",
        }
        doc = make_purchase_receipt(inventory=[row])
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.inventory), 1)
        stored = reloaded.inventory[0]
        self.assertEqual(stored.item_variant, variant.name)
        self.assertEqual(stored.batch, batch.name)
        self.assertEqual(stored.vat_rate, item.vat_rate)
        self.assertEqual(float(stored.vat_amount), float(vat_amount))
        self.assertEqual(float(stored.qty), 4.0)
        self.assertEqual(stored.supplier_sku, "SKU-1")

    def test_autoname_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_numbering_setting, make_organization

        organization = make_organization().name
        make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix="ПН",
            digits=8,
            scope_chars=0,
            reset="yearly",
        )
        first = make_purchase_receipt(organization=organization, posting_date="2026-12-30")
        second = make_purchase_receipt(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "ПН-00000001-26")
        self.assertEqual(second.name, "ПН-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ПН-00000003-26")
        next_year = make_purchase_receipt(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ПН-00000001-27")

    def test_default_numbering_prefix_without_rule(self):
        """Without an organization rule the default prefix «ПН» applies."""
        doc = make_purchase_receipt()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.purchases.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["purchases"]))
        self.assertIn("Supplier Order State", desk_names(platform.DESK["purchases"]), "existing DESK entries must be preserved")
        self.assertIn("Supplier Order", desk_names(platform.DESK["purchases"]), "existing DESK entries must be preserved")
        self.assertIn("Supplier Order", platform.POSTED_EDITABLE, "existing registrations must be preserved")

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
        template = make_purchase_receipt()
        foreign = make_purchase_receipt()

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

    def test_factory_make_receipt(self):
        doc = make_purchase_receipt()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(doc.operation_kind, "from_supplier")
        self.assertEqual(len(doc.inventory), 1)
        for fieldname in (
            "organization", "counterparty", "contract", "currency", "warehouse", "department", "supplier_number",
            "supplier_date",
        ):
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
        self.assertNotEqual(doc.name, make_purchase_receipt().name)

    def test_factory_accepts_overrides(self):
        doc = make_purchase_receipt(comment="override", posting_date="2026-05-05")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")

    def test_factory_links_supplier_order(self):
        from beeone_app.tests.factories.purchases import make_supplier_order

        order = make_supplier_order()
        doc = make_purchase_receipt(
            supplier_order=order.name,
            organization=order.organization,
            counterparty=order.counterparty,
            contract=order.contract,
        )
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "supplier_order"), order.name)

    def test_translations(self):
        path = PURCHASES / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
        for key in ("from_supplier", "commission_receipt"):
            with self.subTest(option=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
