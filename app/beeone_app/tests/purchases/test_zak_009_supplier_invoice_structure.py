# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""ZAK-009: Supplier Invoice for Payment (Рахунок постачальника) structure.

Source of truth is docs/закупівлі/рахунок-постачальника.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- the document is posted («Проводиться: так», it only writes the payment calendar), so `is_submittable == 1`
  (task text: 0); numbering is `Numbering Setting` («numbering»), the default prefix «РП» and the two-digit year
  are in the globally unique name: РП-26-00000001 (task text: `РП-.YYYY.-.#####`);
- the header has `posting_time`, `supplier_number`, `supplier_date`, `currency`, `exchange_rate`,
  `exchange_multiplicity`, `amount_includes_vat`, `vat_taxation`, `supplier_order`, `counterparty_bank_account`,
  `responsible`, `vat_amount`; `contract` and `due_date` are mandatory; `document_amount` is read-only (task text
  lists only a part of them);
- the table «Запаси» is `inventory`, its DocType is `Supplier Invoice for Payment Item` (folder of the write set);
- rights: Закупівельник — read, create, write, submit; Бухгалтер-обліковець, Керівник — read; Комірник — none.

Not covered here (deferred: needed objects or behaviour belong to later tasks): `counterparty_price_type`
(DocType Counterparty Price Type does not exist yet), totals recalculation, date/ownership checks, payment calendar
movements, RLS by organizations and counterparty access groups, the payment status.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Supplier Invoice for Payment"
CHILD = "Supplier Invoice for Payment Item"
PURCHASES = Path(__file__).resolve().parents[2] / "purchases"
FOLDER = PURCHASES / "doctype" / "supplier_invoice_for_payment"
CHILD_FOLDER = PURCHASES / "doctype" / "supplier_invoice_for_payment_item"
CONTROLLER = "beeone_app.purchases.doctype.supplier_invoice_for_payment.supplier_invoice_for_payment"
CHILD_CONTROLLER = (
    "beeone_app.purchases.doctype.supplier_invoice_for_payment_item.supplier_invoice_for_payment_item"
)

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "supplier_number": "Data",
    "supplier_date": "Date",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "supplier_order": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "due_date": "Date",
    "counterparty_bank_account": "Link",
    "responsible": "Link",
    "comment": "Text",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "deletion_mark": "Check",
    "inventory": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "supplier_order": "Supplier Order",
    "currency": "Currency",
    "counterparty_bank_account": "Bank Account",
    "responsible": "Employee",
    "inventory": CHILD,
}

ROW_COLUMNS = {
    "item", "item_variant", "qty", "uom_doctype", "uom", "conversion_factor", "price", "amount",
    "vat_rate", "vat_amount", "total", "content",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "supplier_invoice_for_payment.json")


def _child():
    return _load(CHILD_FOLDER / "supplier_invoice_for_payment_item.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def make_supplier_invoice_for_payment(**values):
    try:
        from beeone_app.tests.factories.purchases import make_supplier_invoice_for_payment as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_supplier_invoice_for_payment is missing") from exc
    return factory(**values)


def _clean_copy(source):
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestZak009SupplierInvoiceStructure(BeeOneTestCase):
    """Structure contract for the Supplier Invoice for Payment document (ZAK-009)."""

    def test_invoice_is_posted_document(self):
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
        self.assertTrue(issubclass(module.SupplierInvoiceForPayment, BeeOneDocument))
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
        self.assertEqual(int(fields["supplier_number"].get("length") or 0), 50)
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

    def test_header_has_no_absent_fields(self):
        fields = _fields(_header())
        # one operation kind: the field is absent (docs «Види операцій»); the author is the standard `owner`
        for absent in ("operation_kind", "owner_user", "items", "variant"):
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
            "posting_date", "posting_time", "supplier_number", "supplier_date", "organization", "counterparty",
            "contract", "currency", "exchange_rate", "exchange_multiplicity", "vat_taxation", "due_date",
        )
        optional = (
            "supplier_order", "counterparty_bank_account", "responsible", "comment", "amount_includes_vat",
            "document_amount", "vat_amount",
        )
        for fieldname in required:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in optional:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields_enforced_on_save(self):
        template = make_supplier_invoice_for_payment()
        for omitted in (
            "organization", "counterparty", "contract", "currency", "supplier_number", "supplier_date", "due_date",
        ):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_inventory_table_fields(self):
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
        self.assertEqual(str(row["conversion_factor"].get("default")), "1")
        self.assertEqual(row["content"]["fieldtype"], "Small Text")  # Data allows 1–1000 chars; the 1024-char content is Small Text (T-1555)
        for fieldname in ("item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(row[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in ("item_variant", "content"):
            with self.subTest(optional=fieldname):
                self.assertFalse(row[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_row_required_fields_enforced_on_save(self):
        template = make_supplier_invoice_for_payment()
        for omitted in ("item", "qty", "price", "amount"):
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
            prefix="РП",
            digits=8,
            scope_chars=0,
            reset="yearly",
        )
        first = make_supplier_invoice_for_payment(organization=organization, posting_date="2026-12-30")
        second = make_supplier_invoice_for_payment(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "РП-00000001-26")
        self.assertEqual(second.name, "РП-00000002-26")
        next_year = make_supplier_invoice_for_payment(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "РП-00000001-27")

    def test_default_numbering_prefix_without_rule(self):
        doc = make_supplier_invoice_for_payment()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.purchases.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["purchases"]))
        for existing in ("Supplier Order State", "Supplier Order", "Purchase Receipt"):
            with self.subTest(existing=existing):
                self.assertIn(existing, desk_names(platform.DESK["purchases"]), "existing DESK entries must be preserved")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        for existing in ("Supplier Order", "Purchase Receipt"):
            self.assertIn(existing, platform.POSTED_EDITABLE)

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        buyer = permissions["Закупівельник"]
        for ptype in ("read", "create", "write", "submit"):
            with self.subTest(buyer=ptype):
                self.assertTrue(buyer.get(ptype))
        for role in ("Бухгалтер-обліковець", "Керівник"):
            for ptype in ("read",):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(permissions[role].get(ptype))
            for ptype in ("create", "write", "submit", "delete"):
                with self.subTest(role=role, no=ptype):
                    self.assertFalse(permissions[role].get(ptype))
        self.assertNotIn("Комірник", permissions)

    def test_permissions_roles(self):
        template = make_supplier_invoice_for_payment()
        foreign = make_supplier_invoice_for_payment()

        with self.as_user(["Закупівельник"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            own = _clean_copy(template)
            own.insert()
            own.comment = "edited by buyer"
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))

        for role in ("Бухгалтер-обліковець", "Керівник"):
            with self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
                self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
                for ptype in ("create", "write", "submit"):
                    with self.subTest(role=role, ptype=ptype):
                        self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
                with self.assertRaises(frappe.PermissionError):
                    _clean_copy(template).insert()

        with self.as_user(["Комірник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()

    def test_factory_make_invoice(self):
        doc = make_supplier_invoice_for_payment()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(len(doc.inventory), 1)
        for fieldname in ("organization", "counterparty", "contract", "currency", "supplier_number", "supplier_date", "due_date"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(contract.counterparty, doc.counterparty)
        self.assertEqual(contract.organization, doc.organization)
        self.assertEqual(contract.contract_kind, "with_supplier")
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.inventory), 1)
        self.assertEqual(reloaded.inventory[0].item, doc.inventory[0].item)
        other = make_supplier_invoice_for_payment()
        self.assertNotEqual(doc.name, other.name)
        self.assertNotEqual(doc.supplier_number, other.supplier_number)

    def test_factory_accepts_overrides(self):
        doc = make_supplier_invoice_for_payment(comment="override", due_date="2026-07-20")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "due_date")), "2026-07-20")

    def test_translations(self):
        path = PURCHASES / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
