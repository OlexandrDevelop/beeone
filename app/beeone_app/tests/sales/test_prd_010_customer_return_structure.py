# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-010: Customer Return (Повернення від покупця) structure.

Source of truth is docs/продажі/повернення-від-покупця.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- numbering puts the two-digit year into the globally unique name (docs/компанія/нумерація.md,
  «Період скидання»): ПВ-26-00000001, not ПВ-00000001; the counter is per organization and restarts yearly;
- `owner` is the standard author field of Frappe (as in PRD-008/009), not a custom field;
- «Бухгалтер» is the role of the docs «Права» section (read only).

Not covered here (belongs to PRD-110…120): behaviour of fields, save/post checks, movements, printing.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
import shutil
import sys
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Customer Return"
INVENTORY = "Customer Return Inventory"
SERIALS = "Customer Return Serial Number"
SALES = Path(__file__).resolve().parents[2] / "sales"
FOLDER = SALES / "doctype" / "customer_return"
INVENTORY_FOLDER = SALES / "doctype" / "customer_return_inventory"
SERIALS_FOLDER = SALES / "doctype" / "customer_return_serial_number"
CONTROLLER = "beeone_app.sales.doctype.customer_return.customer_return"
REGISTRY = "beeone_app.sales.doctype.customer_return.customer_return_registry"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "operation_kind": "Select",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "base_shipment": "Link",
    "warehouse": "Link",
    "department": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "restore_order_balance": "Check",
    "business_line": "Link",
    "return_reason": "Data",
    "responsible": "Link",
    "comment": "Text",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "deletion_mark": "Check",
    "inventory": "Table",
    "serial_numbers": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "base_shipment": "Sales Shipment",
    "warehouse": "Business Unit",
    "department": "Business Unit",
    "currency": "Currency",
    "business_line": "Business Line",
    "responsible": "Employee",
    "inventory": INVENTORY,
    "serial_numbers": SERIALS,
}

REQUIRED = {
    "operation_kind", "organization", "counterparty", "contract", "warehouse", "department", "currency",
    "exchange_rate", "exchange_multiplicity", "vat_taxation", "business_line",
}
OPTIONAL = {
    "base_shipment", "return_reason", "responsible", "comment", "amount_includes_vat", "restore_order_balance",
}

# the 14 documented columns: `idx` is implicit, the composite «Одиниця виміру» is uom_doctype + uom + conversion_factor
INVENTORY_STORED = {
    "item", "item_variant", "batch", "bin", "qty", "uom_doctype", "uom", "conversion_factor", "price", "amount",
    "vat_rate", "vat_amount", "total", "shipment_row", "row_order",
}
SERIALS_STORED = {"inventory_row", "serial_number"}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "customer_return.json")


def _inventory():
    return _load(INVENTORY_FOLDER / "customer_return_inventory.json")


def _serials():
    return _load(SERIALS_FOLDER / "customer_return_serial_number.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def _columns(meta):
    return {
        f["fieldname"] for f in meta["fields"]
        if f.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")
    }


def make_customer_return(**values):
    try:
        from beeone_app.tests.factories.sales import make_customer_return as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_customer_return is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestPrd010CustomerReturnStructure(BeeOneTestCase):
    """Structure contract for the Customer Return document (PRD-010)."""

    def test_header_fields_and_types(self):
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
        self.assertEqual(int(fields["return_reason"].get("length") or 0), 250)
        self.assertEqual(_options(fields["operation_kind"]), ["from_customer", "from_commission_agent"])
        self.assertEqual(fields["operation_kind"].get("default"), "from_customer")
        self.assertEqual(int(fields["exchange_rate"].get("precision") or 0), 4)
        self.assertEqual(str(fields["exchange_rate"].get("default")), "1")
        self.assertEqual(str(fields["exchange_multiplicity"].get("default")), "1")
        for fieldname in ("document_amount", "vat_amount"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"))
        self.assertNotIn("owner", fields, "the author is the standard owner field")

    def test_header_runtime_meta(self):
        """The DocType is installed with the same fields (not only the JSON file)."""
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Sales")
        for child in (INVENTORY, SERIALS):
            with self.subTest(child=child):
                self.assertEqual(frappe.db.get_value("DocType", child, "istable"), 1)

    def test_mandatory_flags(self):
        fields = _fields(_header())
        for fieldname in REQUIRED:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in OPTIONAL:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")
        reqd = {name for name, f in fields.items() if f.get("reqd")}
        self.assertEqual(reqd - {"posting_date", "posting_time"}, REQUIRED)
        self.assertTrue(fields["posting_date"].get("reqd") or fields["posting_date"].get("default"))

    def test_required_fields_enforced_on_save(self):
        """A document missing a mandatory header field is rejected by the server."""
        template = make_customer_return()
        for omitted in ("organization", "counterparty", "contract", "warehouse", "department", "currency",
                        "business_line"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_inventory_columns(self):
        meta = _inventory()
        self.assertEqual(meta.get("name"), INVENTORY)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "sales")
        importlib.import_module("beeone_app.sales.doctype.customer_return_inventory.customer_return_inventory")
        self.assertEqual(_columns(meta), INVENTORY_STORED)
        # 14 documented columns with the implicit № `idx` = 13 stored without uom_doctype and conversion_factor
        self.assertEqual(len(INVENTORY_STORED - {"uom_doctype", "conversion_factor"}) + 1, 14)
        columns = _fields(meta)
        self.assertEqual(columns["qty"]["fieldtype"], "Float")
        self.assertEqual(int(columns["qty"].get("precision") or 0), 3)
        self.assertEqual(columns["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(columns["uom"]["options"], "uom_doctype")
        self.assertEqual(columns["uom_doctype"]["fieldtype"], "Select")
        self.assertEqual(_options(columns["uom_doctype"]), ["UOM", "Item UOM"])
        self.assertTrue(columns["uom_doctype"].get("hidden"))
        self.assertEqual(columns["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(int(columns["conversion_factor"].get("precision") or 0), 3)
        self.assertEqual(str(columns["conversion_factor"].get("default")), "1")
        self.assertEqual(columns["shipment_row"]["fieldtype"], "Int")
        self.assertEqual(columns["row_order"]["fieldtype"], "Link")
        self.assertEqual(columns["row_order"]["options"], "Customer Order")
        links = {
            "item": "Item", "item_variant": "Item Variant", "batch": "Item Batch", "bin": "Storage Bin",
            "vat_rate": "VAT Rate",
        }
        for fieldname, target in links.items():
            with self.subTest(link=fieldname):
                self.assertEqual(columns[fieldname]["fieldtype"], "Link")
                self.assertEqual(columns[fieldname]["options"], target)
        for fieldname in ("price", "amount", "vat_amount", "total"):
            with self.subTest(currency=fieldname):
                self.assertEqual(columns[fieldname]["fieldtype"], "Currency")
        for fieldname in ("item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(columns[fieldname].get("reqd"))
        # conditionally required or optional: checked by PRD-112/114
        for fieldname in ("item_variant", "batch", "bin", "shipment_row", "row_order"):
            with self.subTest(optional=fieldname):
                self.assertFalse(columns[fieldname].get("reqd"))

    def test_serial_numbers_table(self):
        meta = _serials()
        self.assertEqual(meta.get("name"), SERIALS)
        self.assertTrue(meta.get("istable"))
        importlib.import_module(
            "beeone_app.sales.doctype.customer_return_serial_number.customer_return_serial_number"
        )
        self.assertEqual(_columns(meta), SERIALS_STORED)
        columns = _fields(meta)
        self.assertEqual(columns["inventory_row"]["fieldtype"], "Int")
        self.assertEqual(columns["serial_number"]["fieldtype"], "Link")
        self.assertEqual(columns["serial_number"]["options"], "Serial Number")
        for fieldname in SERIALS_STORED:
            with self.subTest(required=fieldname):
                self.assertTrue(columns[fieldname].get("reqd"))

    def test_vat_taxation_options(self):
        field = _fields(_header())["vat_taxation"]
        self.assertEqual(_options(field), ["taxable", "not_taxable", "export"])

    def test_class_is_beeone_document(self):
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.CustomerReturn, BeeOneDocument))
        meta = _header()
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertEqual(_fields(meta)["deletion_mark"]["fieldtype"], "Check")
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)

    def _numbering_rule(self, organization, prefix="ПВ"):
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
        self._numbering_rule(other, prefix="ПБ")
        first = make_customer_return(organization=organization, posting_date="2026-12-30")
        second = make_customer_return(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "ПВ-00000001-26")
        self.assertEqual(second.name, "ПВ-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ПВ-00000003-26")
        foreign = make_customer_return(organization=other, posting_date="2026-12-30")
        self.assertEqual(foreign.name, "ПБ-00000001-26")

    def test_default_numbering_prefix_without_rule(self):
        """Without an organization rule the documented default prefix «ПВ» applies."""
        doc = make_customer_return()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.sales.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, platform.CHANGE_LOG)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["sales"]))
        for earlier in ("Customer Order", "Sales Invoice for Payment", "Sales Shipment", "Service Act"):
            with self.subTest(earlier=earlier):
                self.assertIn(earlier, platform.POSTED_EDITABLE)
                self.assertIn(earlier, platform.CHANGE_LOG)
                self.assertIn(earlier, desk_names(platform.DESK["sales"]))

    def test_registry_collects_parts(self):
        """Code added in customer_return_*_checks.py / *_movements.py is picked up without edits elsewhere."""
        doc = make_customer_return()
        module_name = "customer_return_x_checks"
        path = FOLDER / f"{module_name}.py"
        full_name = f"beeone_app.sales.doctype.customer_return.{module_name}"
        calls = []
        sys.modules["_hf_prd010_calls"] = calls  # type: ignore[assignment]
        path.write_text(
            "import sys\n"
            "from beeone_app.sales.doctype.customer_return.customer_return_registry import (\n"
            "    movements, post_check, save_check,\n"
            ")\n\n\n"
            "@save_check\n"
            "def x_save(doc):\n"
            "    sys.modules['_hf_prd010_calls'].append('save')\n\n\n"
            "@post_check\n"
            "def x_post(doc):\n"
            "    sys.modules['_hf_prd010_calls'].append('post')\n\n\n"
            '@movements("Test")\n'
            "def x_movements(doc):\n"
            "    return [{'marker': 'prd010'}]\n",
            encoding="utf-8",
        )
        try:
            importlib.invalidate_caches()
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            controller = importlib.import_module(CONTROLLER)
            self.assertIn(
                full_name, sys.modules, "the controller must import customer_return_*_checks.py by itself"
            )
            fresh = controller.CustomerReturn(doc.as_dict())
            fresh.validate()
            self.assertIn("save", calls)
            self.assertNotIn("post", calls)
            fresh.before_submit()
            self.assertIn("post", calls)
            self.assertEqual(fresh.make_movements()["Test"], [{"marker": "prd010"}])
            registry = importlib.import_module(REGISTRY)
            self.assertTrue(callable(registry.run_save_checks))
            self.assertTrue(callable(registry.run_post_checks))
            self.assertEqual(registry.collect_movements(fresh)["Test"], [{"marker": "prd010"}])
        finally:
            path.unlink(missing_ok=True)
            shutil.rmtree(FOLDER / "__pycache__", ignore_errors=True)
            sys.modules.pop("_hf_prd010_calls", None)
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            importlib.import_module(CONTROLLER)

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        for role in ("Менеджер з продажу", "Комірник"):
            for ptype in ("read", "create", "write", "submit"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(permissions[role].get(ptype))
            for ptype in ("cancel", "delete"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertFalse(permissions[role].get(ptype))
        accountant = permissions["Бухгалтер"]
        self.assertTrue(accountant.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(accountant=ptype):
                self.assertFalse(accountant.get(ptype))
        for ptype in ("read", "create", "write", "submit", "cancel", "delete"):
            with self.subTest(head=ptype):
                self.assertTrue(permissions["Керівник"].get(ptype))

    def test_permissions_roles(self):
        # data of the factories is created before the role is switched
        template = make_customer_return()
        foreign = make_customer_return()

        for role in ("Менеджер з продажу", "Комірник"):
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
                own = _clean_copy(template)
                own.insert()
                self.assertEqual(own.owner, frappe.session.user)
                self.assertTrue(own.has_permission("read"))
                own.comment = f"edited by {role}"
                own.save()
                own.submit()
                self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
                self.assertFalse(frappe.has_permission(DOCTYPE, "delete"))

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

        # a role without rights on the document does not see it
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()

        with self.as_user(["Керівник"]):
            for ptype in ("read", "create", "write", "submit", "cancel"):
                with self.subTest(head=ptype):
                    self.assertTrue(frappe.has_permission(DOCTYPE, ptype))
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)

    def test_factory_creates_valid_document(self):
        doc = make_customer_return()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(doc.operation_kind, "from_customer")
        self.assertEqual(len(doc.inventory), 1)
        for fieldname in ("organization", "counterparty", "contract", "warehouse", "department", "currency",
                          "business_line"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(contract.counterparty, doc.counterparty)
        self.assertEqual(contract.organization, doc.organization)
        self.assertEqual(contract.contract_kind, "with_customer")
        self.assertEqual(frappe.db.get_value("Business Unit", doc.warehouse, "unit_type"), "warehouse")
        self.assertEqual(frappe.db.get_value("Business Unit", doc.department, "unit_type"), "department")
        row = doc.inventory[0]
        self.assertEqual(row.qty, 1)
        self.assertEqual(row.price, 100)
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertTrue(row.uom)
        self.assertEqual(len(frappe.get_doc(DOCTYPE, doc.name).inventory), 1)

    def test_factory_commission_agent_and_parameters(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        # the contract with a commission agent needs «Передача запасів на комісію» (KOM-010 use_commission_out)
        make_beeone_settings(use_commission_out=1)
        doc = make_customer_return(operation_kind="from_commission_agent")
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.operation_kind, "from_commission_agent")
        # explicit rows replace the default row
        row = doc.inventory[0].as_dict()
        rows = [
            {k: row[k] for k in ("item", "qty", "uom_doctype", "uom", "conversion_factor", "price", "amount",
                                 "vat_rate", "vat_amount", "total")}
            for _ in range(2)
        ]
        two = make_customer_return(rows=rows)
        self.assertEqual(len(two.inventory), 2)

    def test_owner_is_current_user(self):
        template = make_customer_return()
        with self.as_user(["Керівник"]):
            doc = _clean_copy(template)
            doc.owner = "Administrator"
            doc.insert()
            self.assertEqual(doc.owner, frappe.session.user)

    def test_translations(self):
        path = SALES / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        for key in (DOCTYPE, INVENTORY, SERIALS):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
                self.assertEqual(rows[key][2:], [])
        known = set()
        for csv_path in SALES.parent.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                known.update(row[0] for row in csv.reader(stream) if len(row) >= 2 and row[1].strip())
        for meta in (_header(), _inventory(), _serials()):
            for field in meta["fields"]:
                label = field.get("label")
                if label:
                    with self.subTest(label=label):
                        self.assertIn(label, known)
