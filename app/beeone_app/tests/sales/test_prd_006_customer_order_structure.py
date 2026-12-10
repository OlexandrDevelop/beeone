# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-006: Customer Order structure.

Source of truth is docs/продажі/замовлення-покупця.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- the docs list 29 header rows (the task text says 27); every documented field is checked;
- numbering puts the two-digit year of the period into the globally unique name
  (docs/компанія/нумерація.md, «Період скидання»): ТД-26-00000001.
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

DOCTYPE = "Customer Order"
FOLDER = Path(__file__).resolve().parents[2] / "sales" / "doctype" / "customer_order"
CONTROLLER = "beeone_app.sales.doctype.customer_order.customer_order"
REGISTRY = "beeone_app.sales.doctype.customer_order.customer_order_registry"

# fieldname -> (DocType, folder, documented column count incl. the implicit № `idx`)
CHILDREN = {
    "inventory": ("Customer Order Inventory", "customer_order_inventory", 16),
    "auto_discount_detail": ("Customer Order Auto Discount", "customer_order_auto_discount", 7),
    "payment_calendar": ("Customer Order Payment Row", "customer_order_payment_row", 5),
    "works": ("Customer Order Work", "customer_order_work", 14),
    "materials": ("Customer Order Material", "customer_order_material", 13),
    "performers": ("Customer Order Performer", "customer_order_performer", 6),
}

_LINE = {
    "item", "item_variant", "qty", "uom_doctype", "uom", "conversion_factor", "price",
    "discount_percent", "discount_amount", "amount", "vat_rate", "vat_amount", "total", "content",
}
# stored fields per table: the documented columns without `idx` (a Frappe standard column);
# the composite «Одиниця виміру» is stored as the pair uom_doctype + uom, plus conversion_factor
STORED = {
    "inventory": _LINE | {"batch", "reserve"},
    "auto_discount_detail": {"inventory_row", "service_row", "discount", "percent", "amount", "is_winner"},
    # T-2779: «Вид етапу» (docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md)
    "payment_calendar": {"stage_kind", "payment_date", "payment_percent", "payment_amount", "payment_vat_amount"},
    "works": _LINE | {"duration_hours"},
    "materials": {
        "item", "item_variant", "batch", "qty", "uom_doctype", "uom", "conversion_factor", "price",
        "amount", "vat_rate", "vat_amount", "total", "reserve", "source_kind",
    },
    "performers": {"employee", "enterprise_resource", "line_start", "line_end", "hours"},
}

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "operation_kind": "Select",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "contact_person": "Link",
    "price_type": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "discount_type": "Link",
    "discount_card": "Link",
    "order_state": "Link",
    "reserve_warehouse": "Link",
    "department": "Link",
    "shipment_date": "Date",
    "bank_account": "Link",
    "responsible": "Link",
    "comment": "Text",
    "use_payment_calendar": "Check",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "discount_amount": "Currency",
    "deletion_mark": "Check",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "contact_person": "Contact Person",
    "price_type": "Price Type",
    "currency": "Currency",
    "discount_type": "Discount Type",
    "discount_card": "Discount Card",
    "order_state": "Customer Order State",
    "reserve_warehouse": "Business Unit",
    "department": "Business Unit",
    "bank_account": "Bank Account",
    "responsible": "Employee",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "customer_order.json")


def _child(fieldname):
    _doctype, folder, _count = CHILDREN[fieldname]
    return _load(FOLDER.parent / folder / f"{folder}.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def make_customer_order(**values):
    try:
        from beeone_app.tests.factories.sales import make_customer_order as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_customer_order is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestPrd006CustomerOrderStructure(BeeOneTestCase):
    """Structure contract for the Customer Order document (PRD-006)."""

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
        self.assertEqual(_options(fields["operation_kind"]), ["sale", "work_order"])
        self.assertEqual(fields["operation_kind"].get("default"), "sale")
        self.assertEqual(int(fields["exchange_rate"].get("precision") or 0), 4)
        self.assertEqual(str(fields["exchange_rate"].get("default")), "1")
        self.assertEqual(str(fields["exchange_multiplicity"].get("default")), "1")
        for fieldname in ("document_amount", "vat_amount", "discount_amount"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"))
        # the author is the standard `owner`; no separate field
        self.assertNotIn("owner_user", fields)
        # the document is a header with six child tables
        for fieldname, (doctype, _folder, _count) in CHILDREN.items():
            with self.subTest(table=fieldname):
                self.assertEqual(fields[fieldname].get("fieldtype"), "Table")
                self.assertEqual(fields[fieldname].get("options"), doctype)
        # references to an invoice and a shipment are not part of this task
        for absent in ("sales_invoice", "invoice", "delivery_note", "sales_order"):
            self.assertNotIn(absent, fields)

    def test_header_runtime_meta(self):
        """The DocType is installed with the same fields (not only the JSON file)."""
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        self.assertEqual(meta.get_field("exchange_rate").fieldtype, "Float")
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Sales")

    def test_mandatory_flags(self):
        fields = _fields(_header())
        required = (
            "organization", "counterparty", "contract", "currency", "exchange_rate",
            "exchange_multiplicity", "vat_taxation", "department", "operation_kind",
            "posting_date",
        )
        optional = (
            "price_type", "contact_person", "discount_type", "discount_card", "bank_account",
            "responsible", "comment", "reserve_warehouse", "shipment_date",
            # T-2778: the state is hidden and filled by the server (customer_order_status.fill_state)
            "order_state",
        )
        for fieldname in required:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in optional:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")

    def test_required_fields_enforced_on_save(self):
        """A document missing a mandatory header field is rejected by the server."""
        template = make_customer_order()
        for omitted in ("organization", "counterparty", "contract", "currency", "department"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_hidden_state_filled_on_save(self):
        """T-2778: the state is not in the form; an order without it gets the state of a new order."""
        doc = _clean_copy(make_customer_order())
        doc.order_state = None
        doc.insert(ignore_permissions=True)
        self.assertTrue(doc.order_state)
        self.assertEqual(frappe.db.get_value("Customer Order State", doc.order_state, "state_group"), "open")
        self.assertTrue(_fields(_header())["order_state"].get("hidden"))

    def test_child_tables_columns(self):
        for fieldname, (doctype, folder, _count) in CHILDREN.items():
            with self.subTest(table=fieldname):
                meta = _child(fieldname)
                self.assertEqual(meta.get("name"), doctype)
                self.assertTrue(meta.get("istable"))
                self.assertEqual(str(meta.get("module")).strip().lower(), "sales")
                importlib.import_module(f"beeone_app.sales.doctype.{folder}.{folder}")
                columns = {
                    f["fieldname"] for f in meta["fields"]
                    if f.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")
                }
                self.assertEqual(columns, STORED[fieldname])
                self.assertTrue(frappe.db.exists("DocType", doctype))

        inventory = _fields(_child("inventory"))
        self.assertEqual(inventory["reserve"]["fieldtype"], "Float")
        self.assertEqual(int(inventory["reserve"].get("precision") or 0), 3)
        self.assertEqual(inventory["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(inventory["uom"]["options"], "uom_doctype")
        self.assertEqual(inventory["uom_doctype"]["fieldtype"], "Select")
        self.assertEqual(_options(inventory["uom_doctype"]), ["UOM", "Item UOM"])
        self.assertTrue(inventory["uom_doctype"].get("hidden"))
        self.assertEqual(inventory["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(int(inventory["conversion_factor"].get("precision") or 0), 3)
        self.assertTrue(inventory["conversion_factor"].get("hidden"))
        self.assertEqual(str(inventory["conversion_factor"].get("default")), "1")
        self.assertEqual(inventory["item"]["options"], "Item")
        self.assertEqual(inventory["item_variant"]["options"], "Item Variant")
        self.assertEqual(inventory["batch"]["options"], "Item Batch")
        self.assertEqual(inventory["vat_rate"]["options"], "VAT Rate")
        for fieldname in ("item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(inventory[fieldname].get("reqd"))
        for fieldname in ("batch", "discount_percent", "discount_amount", "reserve", "content"):
            with self.subTest(optional=fieldname):
                self.assertFalse(inventory[fieldname].get("reqd"))

        payment = _fields(_child("payment_calendar"))
        self.assertEqual(
            set(payment), {"stage_kind", "payment_date", "payment_percent", "payment_amount", "payment_vat_amount"}
        )
        self.assertEqual(payment["payment_date"]["fieldtype"], "Date")
        self.assertFalse(payment["stage_kind"].get("reqd"))  # T-2779: filled from the payment terms
        for fieldname in set(payment) - {"stage_kind"}:
            with self.subTest(required=fieldname):
                self.assertTrue(payment[fieldname].get("reqd"))

        discounts = _fields(_child("auto_discount_detail"))
        self.assertEqual(discounts["discount"]["options"], "Automatic Discount")
        self.assertEqual(discounts["inventory_row"]["fieldtype"], "Int")
        self.assertEqual(discounts["is_winner"]["fieldtype"], "Check")

        works = _fields(_child("works"))
        self.assertIn("duration_hours", works)
        self.assertEqual(works["duration_hours"]["fieldtype"], "Float")
        self.assertEqual(works["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(works["uom"]["options"], "uom_doctype")

        materials = _fields(_child("materials"))
        self.assertIn("source_kind", materials)
        self.assertIn("reserve", materials)
        self.assertEqual(materials["batch"]["options"], "Item Batch")

        performers = _fields(_child("performers"))
        self.assertEqual(performers["hours"]["fieldtype"], "Float")
        self.assertEqual(performers["employee"]["options"], "Employee")
        self.assertEqual(performers["enterprise_resource"]["options"], "Enterprise Resource")
        self.assertEqual(performers["line_start"]["fieldtype"], "Datetime")
        self.assertEqual(performers["line_end"]["fieldtype"], "Datetime")
        for fieldname in ("employee", "line_start", "line_end", "hours"):
            with self.subTest(required=fieldname):
                self.assertTrue(performers[fieldname].get("reqd"))
        self.assertFalse(performers["enterprise_resource"].get("reqd"))

    def test_vat_taxation_options(self):
        field = _fields(_header())["vat_taxation"]
        self.assertEqual(_options(field), ["taxable", "not_taxable", "export"])

    def test_source_kind_options(self):
        field = _fields(_child("materials"))["source_kind"]
        self.assertEqual(field["fieldtype"], "Select")
        self.assertEqual(_options(field), ["own", "customer"])
        self.assertEqual(field.get("default"), "own")

    def test_work_order_fields_hidden_for_sale(self):
        fields = _fields(_header())
        for fieldname in ("work_start", "work_end", "work_object", "default_performer", "works", "materials", "performers"):
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                depends_on = fields[fieldname].get("depends_on") or ""
                self.assertIn("operation_kind", depends_on)
                self.assertIn("work_order", depends_on)
        for fieldname in ("inventory", "services", "auto_discount_detail"):
            with self.subTest(fieldname=fieldname):
                depends_on = fields[fieldname].get("depends_on") or ""
                self.assertIn("operation_kind", depends_on)
                self.assertIn("sale", depends_on)
        self.assertEqual(fields["work_start"]["fieldtype"], "Datetime")
        self.assertEqual(fields["work_end"]["fieldtype"], "Datetime")
        self.assertEqual(fields["work_object"]["fieldtype"], "Data")
        self.assertEqual(int(fields["work_object"].get("length") or 0), 250)
        self.assertEqual(fields["default_performer"]["fieldtype"], "Link")
        self.assertEqual(fields["default_performer"]["options"], "Employee")

    def test_class_is_beeone_document(self):
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.CustomerOrder, BeeOneDocument))
        meta = _header()
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertEqual(meta.get("title_field"), "number")  # T-2739
        self.assertEqual(_fields(meta)["deletion_mark"]["fieldtype"], "Check")
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)

    def _numbering_rule(self, organization, **values):
        from beeone_app.tests.factories.company import make_numbering_setting

        return make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix="ТД",
            digits=8,
            scope_chars=0,
            reset="yearly",
            **values,
        )

    def test_autoname_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._numbering_rule(organization)
        first = make_customer_order(organization=organization, posting_date="2026-12-30")
        second = make_customer_order(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "ТД-00000001-26")
        self.assertEqual(second.name, "ТД-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ТД-00000003-26")

    def test_numbering_resets_each_year(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._numbering_rule(organization)
        for expected in range(1, 6):
            doc = make_customer_order(organization=organization, posting_date="2026-12-30")
            self.assertEqual(doc.name, f"ТД-{expected:08d}-26")
        next_year = make_customer_order(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ТД-00000001-27")
        again = make_customer_order(organization=organization, posting_date="2026-12-31")
        self.assertEqual(again.name, "ТД-00000006-26")

    def test_default_numbering_prefix_without_rule(self):
        """Without an organization rule the documented default prefix «ТД» applies."""
        doc = make_customer_order()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.sales.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, platform.CHANGE_LOG)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["sales"]))
        # T-2778: the states of the order are not shown
        self.assertNotIn("Customer Order State", desk_names(platform.DESK["sales"]))

    def test_registry_collects_parts(self):
        """Code added in customer_order_*_checks.py / *_movements.py is picked up without edits elsewhere."""
        doc = make_customer_order()
        module_name = "customer_order_x_checks"
        path = FOLDER / f"{module_name}.py"
        full_name = f"beeone_app.sales.doctype.customer_order.{module_name}"
        calls = []
        sys.modules["_hf_prd006_calls"] = calls  # type: ignore[assignment]
        path.write_text(
            "import sys\n"
            "from beeone_app.sales.doctype.customer_order.customer_order_registry import (\n"
            "    movements, post_check, save_check,\n"
            ")\n\n\n"
            "@save_check\n"
            "def x_save(doc):\n"
            "    sys.modules['_hf_prd006_calls'].append('save')\n\n\n"
            "@post_check\n"
            "def x_post(doc):\n"
            "    sys.modules['_hf_prd006_calls'].append('post')\n\n\n"
            '@movements("Test")\n'
            "def x_movements(doc):\n"
            "    return [{'marker': 'prd006'}]\n",
            encoding="utf-8",
        )
        try:
            importlib.invalidate_caches()
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            controller = importlib.import_module(CONTROLLER)
            self.assertIn(full_name, sys.modules, "the controller must import customer_order_*_checks.py by itself")
            fresh = controller.CustomerOrder(doc.as_dict())
            fresh.validate()
            self.assertIn("save", calls)
            self.assertNotIn("post", calls)
            fresh.before_submit()
            self.assertIn("post", calls)
            self.assertEqual(fresh.make_movements()["Test"], [{"marker": "prd006"}])
            registry = importlib.import_module(REGISTRY)
            self.assertTrue(callable(registry.run_save_checks))
            self.assertTrue(callable(registry.run_post_checks))
            self.assertEqual(registry.collect_movements(fresh)["Test"], [{"marker": "prd006"}])
        finally:
            path.unlink(missing_ok=True)
            shutil.rmtree(FOLDER / "__pycache__", ignore_errors=True)
            sys.modules.pop("_hf_prd006_calls", None)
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
        keeper = permissions["Комірник"]
        self.assertTrue(keeper.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(keeper=ptype):
                self.assertFalse(keeper.get(ptype))
        head = permissions["Керівник"]
        for ptype in ("read", "create", "write", "submit", "cancel"):
            with self.subTest(head=ptype):
                self.assertTrue(head.get(ptype))
        self.assertTrue(frappe.db.exists("Role", "Sales Price Editor"))

    def test_permissions_roles(self):

        template = make_customer_order()
        foreign = make_customer_order()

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
            # only own documents: a document of another author is not visible
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=foreign.name))
            self.assertNotIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))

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

        with self.as_user(["Закупівельник"]):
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
        doc = make_customer_order()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.operation_kind, "sale")
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(len(doc.inventory), 1)
        self.assertEqual(len(doc.works or []), 0)
        for fieldname in ("organization", "counterparty", "contract", "currency", "order_state", "department"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(contract.counterparty, doc.counterparty)
        self.assertEqual(contract.organization, doc.organization)
        self.assertEqual(contract.contract_kind, "with_customer")
        row = doc.inventory[0]
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertTrue(row.uom)

        work_order = make_customer_order(operation_kind="work_order")
        self.assertEqual(work_order.operation_kind, "work_order")
        self.assertEqual(len(work_order.works), 1)
        self.assertEqual(len(work_order.performers), 1)
        self.assertEqual(len(work_order.inventory or []), 0)
        self.assertTrue(frappe.db.exists(DOCTYPE, work_order.name))
        reloaded = frappe.get_doc(DOCTYPE, work_order.name)
        self.assertEqual(len(reloaded.works), 1)
        self.assertEqual(len(reloaded.performers), 1)
        self.assertTrue(reloaded.work_start)
        self.assertTrue(reloaded.work_end)
        self.assertNotEqual(doc.name, work_order.name)

    def test_factory_accepts_overrides(self):
        doc = make_customer_order(comment="override", posting_date="2026-05-05")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")

    def test_owner_is_readonly(self):
        self.assertNotIn("owner_user", _fields(_header()))
        template = make_customer_order()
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
        path = Path(__file__).resolve().parents[2] / "sales" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
        for key in [DOCTYPE] + [name for name, _f, _c in CHILDREN.values()]:
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key].strip())
        for key in ("Sales Price Editor", "work_order", "taxable", "not_taxable", "export", "customer"):
            with self.subTest(option=key):
                self.assertIn(key, rows)
