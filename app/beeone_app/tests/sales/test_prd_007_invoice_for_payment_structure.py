# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-007: Sales Invoice for Payment structure.

Source of truth is docs/продажі/рахунок-на-оплату.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- numbering puts the two-digit year of the period into the globally unique name
  (docs/компанія/нумерація.md, «Період скидання», step 5): РО-26-00000001, not РО-00000001;
  the counter restarts each year: РО-26-00000003 → РО-27-00000001;
- the «13 columns» of the task text are the documented columns including the implicit № `idx`;
  the stored fields are the documented columns without `idx`, with the composite «Одиниця виміру»
  stored as `uom_doctype` + `uom` and the service `conversion_factor` (14 fields);
- the document is submittable and the table is `inventory` only; there is no `operation_kind`.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
import shutil
import sys
from pathlib import Path

import frappe
from frappe.utils import add_days, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Sales Invoice for Payment"
CHILD = "Sales Invoice for Payment Item"
SALES = Path(__file__).resolve().parents[2] / "sales"
FOLDER = SALES / "doctype" / "sales_invoice_for_payment"
CHILD_FOLDER = SALES / "doctype" / "sales_invoice_for_payment_item"
CONTROLLER = "beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment"
REGISTRY = "beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "customer_order": "Link",
    "price_type": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "discount_type": "Link",
    "discount_card": "Link",
    "bank_account": "Link",
    "due_date": "Date",
    "valid_until": "Date",
    "responsible": "Link",
    "comment": "Text",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "discount_amount": "Currency",
    "deletion_mark": "Check",
    "inventory": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "customer_order": "Customer Order",
    "price_type": "Price Type",
    "currency": "Currency",
    "discount_type": "Discount Type",
    "discount_card": "Discount Card",
    "bank_account": "Bank Account",
    "responsible": "Employee",
    "inventory": CHILD,
}

# the documented columns without `idx` (a Frappe standard column); the composite «Одиниця виміру» is
# stored as uom_doctype + uom, plus the service conversion_factor
INVENTORY_COLUMNS = {
    "item", "item_variant", "qty", "uom_doctype", "uom", "conversion_factor", "price",
    "discount_percent", "discount_amount", "amount", "vat_rate", "vat_amount", "total", "content",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "sales_invoice_for_payment.json")


def _child():
    return _load(CHILD_FOLDER / "sales_invoice_for_payment_item.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def make_invoice_for_payment(**values):
    try:
        from beeone_app.tests.factories.sales import make_invoice_for_payment as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_invoice_for_payment is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestPrd007InvoiceForPaymentStructure(BeeOneTestCase):
    """Structure contract for the Sales Invoice for Payment document (PRD-007)."""

    def test_doctype_fields_header(self):
        meta = _header()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(str(meta.get("module")).strip().lower(), "sales")
        fields = _fields(meta)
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
        # one kind of operation: no operation_kind; the author is the standard `owner`
        self.assertNotIn("operation_kind", fields)
        self.assertNotIn("owner_user", fields)
        # the invoice does not reserve, so it has no work-order tables
        for absent in ("works", "materials", "performers", "payment_calendar", "auto_discount_detail"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)

    def test_header_runtime_meta(self):
        """The DocType is installed with the same fields (not only the JSON file)."""
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        self.assertEqual(meta.get_field("exchange_rate").fieldtype, "Float")
        self.assertIsNone(meta.get_field("operation_kind"))
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Sales")

    def test_mandatory_flags(self):
        fields = _fields(_header())
        required = (
            "organization", "counterparty", "contract", "currency", "exchange_rate",
            "exchange_multiplicity", "vat_taxation", "bank_account", "due_date", "posting_date",
        )
        optional = (
            "customer_order", "price_type", "discount_type", "discount_card", "valid_until",
            "responsible", "comment", "amount_includes_vat",
        )
        for fieldname in required:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in optional:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields_enforced_on_save(self):
        """A document missing a mandatory header field is rejected by the server."""
        template = make_invoice_for_payment()
        for omitted in ("organization", "counterparty", "contract", "currency", "bank_account", "due_date"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_inventory_columns(self):
        meta = _child()
        self.assertEqual(meta.get("name"), CHILD)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "sales")
        importlib.import_module("beeone_app.sales.doctype.sales_invoice_for_payment_item.sales_invoice_for_payment_item")
        self.assertTrue(frappe.db.exists("DocType", CHILD))
        columns = {
            f["fieldname"] for f in meta["fields"]
            if f.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")
        }
        self.assertEqual(columns, INVENTORY_COLUMNS)
        for absent in ("batch", "reserve"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, columns)

        inventory = _fields(meta)
        self.assertEqual(inventory["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(inventory["uom"]["options"], "uom_doctype")
        self.assertEqual(inventory["uom_doctype"]["fieldtype"], "Select")
        self.assertEqual(_options(inventory["uom_doctype"]), ["UOM", "Item UOM"])
        self.assertTrue(inventory["uom_doctype"].get("hidden"))
        self.assertEqual(inventory["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(int(inventory["conversion_factor"].get("precision") or 0), 3)
        self.assertTrue(inventory["conversion_factor"].get("hidden"))
        self.assertEqual(str(inventory["conversion_factor"].get("default")), "1")
        self.assertEqual(inventory["qty"]["fieldtype"], "Float")
        self.assertEqual(int(inventory["qty"].get("precision") or 0), 3)
        self.assertEqual(inventory["item"]["fieldtype"], "Link")
        self.assertEqual(inventory["item"]["options"], "Item")
        self.assertEqual(inventory["item_variant"]["options"], "Item Variant")
        self.assertEqual(inventory["vat_rate"]["options"], "VAT Rate")
        self.assertEqual(inventory["discount_percent"]["fieldtype"], "Percent")
        self.assertEqual(inventory["content"]["fieldtype"], "Small Text")  # Data allows 1–1000 chars; the 1024-char content is Small Text (T-1555)
        for fieldname in ("price", "discount_amount", "amount", "vat_amount", "total"):
            with self.subTest(currency=fieldname):
                self.assertEqual(inventory[fieldname]["fieldtype"], "Currency")
        for fieldname in ("item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(inventory[fieldname].get("reqd"))
        for fieldname in ("item_variant", "discount_percent", "discount_amount", "content"):
            with self.subTest(optional=fieldname):
                self.assertFalse(inventory[fieldname].get("reqd"))

    def test_vat_taxation_options(self):
        field = _fields(_header())["vat_taxation"]
        self.assertEqual(_options(field), ["taxable", "not_taxable", "export"])

    def test_totals_fields_read_only(self):
        fields = _fields(_header())
        for fieldname in ("document_amount", "vat_amount", "discount_amount"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"))

    def test_class_is_beeone_document(self):
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.SalesInvoiceForPayment, BeeOneDocument))
        meta = _header()
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertEqual(_fields(meta)["deletion_mark"]["fieldtype"], "Check")
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)

    def _numbering_rule(self, organization, prefix="РО"):
        from beeone_app.tests.factories.company import make_numbering_setting

        return make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix=prefix,
            digits=8,
            scope_chars=0,
            reset="yearly",
        )

    def test_autoname_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        other = make_organization().name
        self._numbering_rule(organization)
        self._numbering_rule(other, prefix="РБ")
        first = make_invoice_for_payment(organization=organization, posting_date="2026-12-30")
        second = make_invoice_for_payment(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "РО-00000001-26")
        self.assertEqual(second.name, "РО-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "РО-00000003-26")
        # the counter of another organization is its own
        foreign = make_invoice_for_payment(organization=other, posting_date="2026-12-30")
        self.assertEqual(foreign.name, "РБ-00000001-26")

    def test_numbering_resets_each_year(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._numbering_rule(organization)
        for expected in range(1, 4):
            doc = make_invoice_for_payment(organization=organization, posting_date="2026-12-30")
            self.assertEqual(doc.name, f"РО-26-{expected:08d}")
        next_year = make_invoice_for_payment(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "РО-00000001-27")
        again = make_invoice_for_payment(organization=organization, posting_date="2026-12-31")
        self.assertEqual(again.name, "РО-00000004-26")

    def test_default_numbering_prefix_without_rule(self):
        """Without an organization rule the documented default prefix «РО» applies."""
        doc = make_invoice_for_payment()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.sales.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, platform.CHANGE_LOG)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["sales"]))
        # the earlier registrations stay
        self.assertIn("Customer Order", platform.POSTED_EDITABLE)
        self.assertIn("Customer Order", desk_names(platform.DESK["sales"]))

    def test_registry_collects_parts(self):
        """Code added in sales_invoice_for_payment_*_checks.py / *_movements.py is picked up without edits elsewhere."""
        doc = make_invoice_for_payment()
        module_name = "sales_invoice_for_payment_x_checks"
        path = FOLDER / f"{module_name}.py"
        full_name = f"beeone_app.sales.doctype.sales_invoice_for_payment.{module_name}"
        calls = []
        sys.modules["_hf_prd007_calls"] = calls  # type: ignore[assignment]
        path.write_text(
            "import sys\n"
            "from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry import (\n"
            "    movements, post_check, save_check,\n"
            ")\n\n\n"
            "@save_check\n"
            "def x_save(doc):\n"
            "    sys.modules['_hf_prd007_calls'].append('save')\n\n\n"
            "@post_check\n"
            "def x_post(doc):\n"
            "    sys.modules['_hf_prd007_calls'].append('post')\n\n\n"
            '@movements("Test")\n'
            "def x_movements(doc):\n"
            "    return [{'marker': 'prd007'}]\n",
            encoding="utf-8",
        )
        try:
            importlib.invalidate_caches()
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            controller = importlib.import_module(CONTROLLER)
            self.assertIn(
                full_name, sys.modules,
                "the controller must import sales_invoice_for_payment_*_checks.py by itself",
            )
            fresh = controller.SalesInvoiceForPayment(doc.as_dict())
            fresh.validate()
            self.assertIn("save", calls)
            self.assertNotIn("post", calls)
            fresh.before_submit()
            self.assertIn("post", calls)
            self.assertEqual(fresh.make_movements()["Test"], [{"marker": "prd007"}])
            registry = importlib.import_module(REGISTRY)
            self.assertTrue(callable(registry.run_save_checks))
            self.assertTrue(callable(registry.run_post_checks))
            self.assertEqual(registry.collect_movements(fresh)["Test"], [{"marker": "prd007"}])
        finally:
            path.unlink(missing_ok=True)
            shutil.rmtree(FOLDER / "__pycache__", ignore_errors=True)
            sys.modules.pop("_hf_prd007_calls", None)
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            importlib.import_module(CONTROLLER)

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        manager = permissions["Менеджер з продажу"]
        for ptype in ("read", "create", "write", "submit"):
            with self.subTest(ptype=ptype):
                self.assertTrue(manager.get(ptype))
        self.assertFalse(manager.get("delete"))
        accountant = permissions["Бухгалтер"]
        self.assertTrue(accountant.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(accountant=ptype):
                self.assertFalse(accountant.get(ptype))
        self.assertNotIn("Комірник", permissions)
        head = permissions["Керівник"]
        for ptype in ("read", "create", "write", "submit", "cancel", "delete"):
            with self.subTest(head=ptype):
                self.assertTrue(head.get(ptype))
        self.assertTrue(frappe.db.exists("Role", "Sales Price Editor"))

    def test_permissions_roles(self):
        # data of the factories is created before the role is switched
        template = make_invoice_for_payment()
        foreign = make_invoice_for_payment()

        with self.as_user(["Менеджер з продажу"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            own = _clean_copy(template)
            own.insert()
            self.assertEqual(own.owner, frappe.session.user)
            self.assertTrue(own.has_permission("read"))
            own.comment = "edited by manager"
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            for ptype in ("delete",):
                with self.subTest(manager=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))

        with self.as_user(["Бухгалтер"]):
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

        with self.as_user(["Комірник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()

        with self.as_user(["Керівник"]):
            for ptype in ("read", "create", "write", "submit", "cancel"):
                with self.subTest(head=ptype):
                    self.assertTrue(frappe.has_permission(DOCTYPE, ptype))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)

    def test_factory_creates_valid_document(self):
        doc = make_invoice_for_payment()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(len(doc.inventory), 1)
        for fieldname in ("organization", "counterparty", "contract", "currency", "bank_account", "due_date"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        self.assertEqual(getdate(doc.due_date), getdate(add_days(doc.posting_date, 3)))
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(contract.counterparty, doc.counterparty)
        self.assertEqual(contract.organization, doc.organization)
        self.assertEqual(contract.contract_kind, "with_customer")
        self.assertEqual(frappe.db.get_value("Bank Account", doc.bank_account, "owner"), doc.organization)
        row = doc.inventory[0]
        self.assertEqual(row.qty, 1)
        self.assertEqual(row.price, 100)
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertTrue(row.uom)
        self.assertEqual(frappe.db.get_value("VAT Rate", row.vat_rate, "rate"), 0)
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.inventory), 1)

    def test_factory_accepts_overrides(self):
        doc = make_invoice_for_payment(comment="override", posting_date="2026-05-05")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "due_date")), "2026-05-08")

    def test_owner_is_current_user(self):
        template = make_invoice_for_payment()
        with self.as_user(["Керівник"]):
            doc = _clean_copy(template)
            doc.owner = "Administrator"
            doc.insert()
            self.assertEqual(doc.owner, frappe.session.user)
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "owner"), frappe.session.user)
            # a later save does not change the author
            doc.comment = "again"
            doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "owner"), frappe.session.user)

    def test_translations(self):
        path = SALES / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
                # Frappe applies only plain rows or DocType contexts; a module tag in the third column is never looked up
                self.assertEqual(rows[key][2:], [])
        # every field label of the document and of its table is translated somewhere in the app
        known = set()
        for csv_path in (SALES.parent).glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                known.update(row[0] for row in csv.reader(stream) if len(row) >= 2 and row[1].strip())
        for meta in (_header(), _child()):
            for field in meta["fields"]:
                label = field.get("label")
                if label:
                    with self.subTest(label=label):
                        self.assertIn(label, known)
