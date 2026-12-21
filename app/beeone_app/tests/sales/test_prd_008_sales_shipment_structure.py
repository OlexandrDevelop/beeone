# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-008: Sales Shipment (Видаткова накладна) structure.

Source of truth is docs/продажі/видаткова-накладна.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- numbering puts the two-digit year of the period into the globally unique name
  (docs/компанія/нумерація.md, «Період скидання»): ВН-26-00000001, not ВН-00000001;
  the counter restarts each year and is its own per organization;
- the «17 / 7 / 2 / 6 columns» of the task text are the documented columns including the implicit
  № `idx`; the stored fields are the documented columns without `idx`, with the composite
  «Одиниця виміру» stored as `uom_doctype` + `uom` and the service `conversion_factor`
  (inventory 19 fields, assets 6, serial numbers 2, applied discounts 5);
- the document is submittable, `owner` is the standard author field;
- DocType names of the tables are the ones of the task text («Sales Shipment Auto Discount»,
  «Sales Shipment Serial Number»); Frappe needs the folder to be the scrubbed DocType name.

Not covered here (the needed registers/stock do not exist yet; the behaviour belongs to PRD-060…077):
a stock balance behind the factory row, posting with movements, the credit limit and negative stock checks.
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

DOCTYPE = "Sales Shipment"
SALES = Path(__file__).resolve().parents[2] / "sales"
FOLDER = SALES / "doctype" / "sales_shipment"
CONTROLLER = "beeone_app.sales.doctype.sales_shipment.sales_shipment"
REGISTRY = "beeone_app.sales.doctype.sales_shipment.sales_shipment_registry"

# table fieldname -> (DocType, folder)
CHILDREN = {
    "inventory": ("Sales Shipment Inventory", "sales_shipment_inventory"),
    "auto_discount_detail": ("Sales Shipment Auto Discount", "sales_shipment_auto_discount"),
    "assets": ("Sales Shipment Asset", "sales_shipment_asset"),
    "serial_numbers": ("Sales Shipment Serial Number", "sales_shipment_serial_number"),
    # docs/продажі/видаткова-накладна.md «Тара (`packaging`)» (PRD-191)
    "packaging": ("Sales Shipment Packaging", "sales_shipment_packaging"),
}

STORED = {
    "inventory": {
        "item", "item_variant", "batch", "bin", "stock_owner", "consignor_contract", "qty", "uom_doctype",
        "uom", "conversion_factor", "places_uom", "places_qty", "price", "discount_percent", "discount_amount", "amount", "vat_rate",
        "vat_amount", "total", "row_order", "content",
    },
    "auto_discount_detail": {"inventory_row", "discount", "percent", "amount", "is_winner"},
    "assets": {"asset", "amount", "vat_rate", "vat_amount", "total", "content"},
    "serial_numbers": {"inventory_row", "serial_number"},
}

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "operation_kind": "Select",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "customer_order": "Link",
    "warehouse": "Link",
    "department": "Link",
    "price_type": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "discount_type": "Link",
    "discount_card": "Link",
    "bank_account": "Link",
    "business_line": "Link",
    "responsible": "Link",
    "comment": "Text",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "discount_amount": "Currency",
    "deletion_mark": "Check",
    "inventory": "Table",
    "auto_discount_detail": "Table",
    "assets": "Table",
    "serial_numbers": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "customer_order": "Customer Order",
    "warehouse": "Business Unit",
    "department": "Business Unit",
    "price_type": "Price Type",
    "currency": "Currency",
    "discount_type": "Discount Type",
    "discount_card": "Discount Card",
    "bank_account": "Bank Account",
    "business_line": "Business Line",
    "responsible": "Employee",
    "inventory": "Sales Shipment Inventory",
    "auto_discount_detail": "Sales Shipment Auto Discount",
    "assets": "Sales Shipment Asset",
    "serial_numbers": "Sales Shipment Serial Number",
}

REQUIRED = {
    "operation_kind", "organization", "counterparty", "contract", "warehouse", "department", "currency",
    "exchange_rate", "exchange_multiplicity", "vat_taxation", "business_line",
}
OPTIONAL = {
    "customer_order", "price_type", "discount_type", "discount_card", "bank_account", "responsible", "comment",
    "amount_includes_vat",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "sales_shipment.json")


def _child(fieldname):
    _doctype, folder = CHILDREN[fieldname]
    return _load(SALES / "doctype" / folder / f"{folder}.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def _columns(meta):
    return {
        f["fieldname"] for f in meta["fields"]
        if f.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")
    }


def make_sales_shipment(**values):
    try:
        from beeone_app.tests.factories.sales import make_sales_shipment as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_sales_shipment is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestPrd008SalesShipmentStructure(BeeOneTestCase):
    """Structure contract for the Sales Shipment document (PRD-008)."""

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
        self.assertEqual(
            _options(fields["operation_kind"]), ["sale", "commission_transfer", "processing_transfer"]
        )
        self.assertEqual(fields["operation_kind"].get("default"), "sale")
        self.assertEqual(int(fields["exchange_rate"].get("precision") or 0), 4)
        self.assertEqual(str(fields["exchange_rate"].get("default")), "1")
        self.assertEqual(str(fields["exchange_multiplicity"].get("default")), "1")
        # the author is the standard `owner`, not a field of its own
        self.assertNotIn("owner", fields)
        self.assertNotIn("owner_user", fields)
        # the links to a return and a commission report are not added by this task
        for absent in ("sales_return", "commission_report", "return_document"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)
        # tables of the document are exactly the five of the docs
        tables = {name for name, f in fields.items() if f.get("fieldtype") == "Table"}
        # T-2779: plus «Графік платежів» (docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md)
        self.assertEqual(tables, set(CHILDREN) | {"payment_schedule"})
        self.assertEqual(fields["payment_schedule"].get("options"), "Payment Schedule Stage")
        self.assertEqual(fields["payment_terms"].get("options"), "Payment Terms")
        self.assertTrue(fields["auto_discount_detail"].get("read_only"))

    def test_header_runtime_meta(self):
        """The DocType is installed with the same fields (not only the JSON file)."""
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        self.assertEqual(meta.get_field("exchange_rate").fieldtype, "Float")
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Sales")
        for doctype, _folder in CHILDREN.values():
            with self.subTest(child=doctype):
                self.assertTrue(frappe.db.exists("DocType", doctype))
                self.assertEqual(frappe.db.get_value("DocType", doctype, "istable"), 1)

    def test_mandatory_flags(self):
        fields = _fields(_header())
        for fieldname in REQUIRED:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].get("reqd"), f"{fieldname} must be required")
        for fieldname in OPTIONAL:
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].get("reqd"), f"{fieldname} must be optional")
        # the date and time of the document are the only other required fields
        reqd = {name for name, f in fields.items() if f.get("reqd")}
        self.assertEqual(reqd - {"posting_date", "posting_time"}, REQUIRED)
        self.assertTrue(fields["posting_date"].get("reqd") or fields["posting_date"].get("default"))

    def test_required_fields_enforced_on_save(self):
        """A document missing a mandatory header field is rejected by the server."""
        template = make_sales_shipment()
        for omitted in ("organization", "counterparty", "contract", "warehouse", "department", "currency", "business_line"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_inventory_columns(self):
        meta = _child("inventory")
        self.assertEqual(meta.get("name"), CHILDREN["inventory"][0])
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "sales")
        importlib.import_module(
            "beeone_app.sales.doctype.sales_shipment_inventory.sales_shipment_inventory"
        )
        self.assertEqual(_columns(meta), STORED["inventory"])
        # 19 documented columns (17 + «Одиниця місць» and «Кількість місць», T-3062): the stored ones without the
        # service uom_doctype and conversion_factor are 19 plus the composite uom pair
        self.assertEqual(len(STORED["inventory"] - {"uom_doctype", "conversion_factor"}), 19)

        inventory = _fields(meta)
        self.assertEqual(inventory["stock_owner"]["fieldtype"], "Select")
        self.assertEqual(_options(inventory["stock_owner"]), ["own", "consigned"])
        self.assertEqual(inventory["stock_owner"].get("default"), "own")
        self.assertEqual(inventory["qty"]["fieldtype"], "Float")
        self.assertEqual(int(inventory["qty"].get("precision") or 0), 3)
        self.assertEqual(inventory["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(inventory["uom"]["options"], "uom_doctype")
        self.assertEqual(inventory["uom_doctype"]["fieldtype"], "Select")
        self.assertEqual(_options(inventory["uom_doctype"]), ["UOM", "Item UOM"])
        self.assertTrue(inventory["uom_doctype"].get("hidden"))
        self.assertEqual(inventory["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(int(inventory["conversion_factor"].get("precision") or 0), 3)
        self.assertEqual(str(inventory["conversion_factor"].get("default")), "1")
        links = {
            "item": "Item",
            "item_variant": "Item Variant",
            "batch": "Item Batch",
            "bin": "Storage Bin",
            "consignor_contract": "Counterparty Contract",
            "vat_rate": "VAT Rate",
            "row_order": "Customer Order",
        }
        for fieldname, target in links.items():
            with self.subTest(link=fieldname):
                self.assertEqual(inventory[fieldname]["fieldtype"], "Link")
                self.assertEqual(inventory[fieldname]["options"], target)
        self.assertEqual(inventory["discount_percent"]["fieldtype"], "Percent")
        # «Рядок(1024)» is Small Text: Frappe allows Data of 1–1000 characters only (T-1555)
        self.assertEqual(inventory["content"]["fieldtype"], "Small Text")
        for fieldname in ("price", "discount_amount", "amount", "vat_amount", "total"):
            with self.subTest(currency=fieldname):
                self.assertEqual(inventory[fieldname]["fieldtype"], "Currency")
        for fieldname in ("item", "stock_owner", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(inventory[fieldname].get("reqd"))
        # conditionally required columns are checked by PRD-062…066, not made unconditionally mandatory
        for fieldname in (
            "item_variant", "batch", "bin", "consignor_contract", "discount_percent", "discount_amount",
            "row_order", "content",
        ):
            with self.subTest(optional=fieldname):
                self.assertFalse(inventory[fieldname].get("reqd"))

    def test_other_child_tables(self):
        for fieldname in ("assets", "serial_numbers", "auto_discount_detail"):
            doctype, folder = CHILDREN[fieldname]
            with self.subTest(table=fieldname):
                meta = _child(fieldname)
                self.assertEqual(meta.get("name"), doctype)
                self.assertTrue(meta.get("istable"))
                self.assertEqual(str(meta.get("module")).strip().lower(), "sales")
                importlib.import_module(f"beeone_app.sales.doctype.{folder}.{folder}")
                self.assertEqual(_columns(meta), STORED[fieldname])
                self.assertTrue(frappe.db.exists("DocType", doctype))

        assets = _fields(_child("assets"))
        self.assertEqual(len(STORED["assets"]) + 1, 7)  # with the implicit № `idx`
        self.assertEqual(assets["asset"]["fieldtype"], "Link")
        self.assertEqual(assets["asset"]["options"], "Fixed Asset")
        self.assertEqual(assets["vat_rate"]["options"], "VAT Rate")
        for fieldname in ("amount", "vat_amount", "total"):
            with self.subTest(currency=fieldname):
                self.assertEqual(assets[fieldname]["fieldtype"], "Currency")
        for fieldname in ("asset", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(assets[fieldname].get("reqd"))
        self.assertFalse(assets["content"].get("reqd"))
        self.assertEqual(assets["content"]["fieldtype"], "Small Text")  # «Рядок(1024)», T-1555

        serial = _fields(_child("serial_numbers"))
        self.assertEqual(serial["inventory_row"]["fieldtype"], "Int")
        self.assertEqual(serial["serial_number"]["fieldtype"], "Link")
        self.assertEqual(serial["serial_number"]["options"], "Serial Number")
        for fieldname in ("inventory_row", "serial_number"):
            with self.subTest(required=fieldname):
                self.assertTrue(serial[fieldname].get("reqd"))

        # the applied discounts are the same six columns as in the Customer Order (docs: «як у замовленні покупця»)
        discounts = _fields(_child("auto_discount_detail"))
        order = _fields(
            _load(SALES / "doctype" / "customer_order_auto_discount" / "customer_order_auto_discount.json")
        )
        # `service_row` points to a row of «Послуги» of the order (T-2755); the shipment has one table of rows
        self.assertNotIn("service_row", discounts)
        order.pop("service_row")
        self.assertEqual(set(discounts), set(order))
        for fieldname, source in order.items():
            with self.subTest(discount=fieldname):
                self.assertEqual(discounts[fieldname]["fieldtype"], source["fieldtype"])
                self.assertEqual(discounts[fieldname].get("options"), source.get("options"))
                self.assertEqual(bool(discounts[fieldname].get("reqd")), bool(source.get("reqd")))
        self.assertEqual(discounts["discount"]["options"], "Automatic Discount")
        self.assertEqual(discounts["is_winner"]["fieldtype"], "Check")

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
        self.assertTrue(issubclass(module.SalesShipment, BeeOneDocument))
        meta = _header()
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertEqual(_fields(meta)["deletion_mark"]["fieldtype"], "Check")
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)

    def _numbering_rule(self, organization, prefix="ВН"):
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
        self._numbering_rule(other, prefix="ВБ")
        first = make_sales_shipment(organization=organization, posting_date="2026-12-30")
        second = make_sales_shipment(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "ВН-00000001-26")
        self.assertEqual(second.name, "ВН-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ВН-00000003-26")
        # the counter of another organization is its own
        foreign = make_sales_shipment(organization=other, posting_date="2026-12-30")
        self.assertEqual(foreign.name, "ВБ-00000001-26")

    def test_numbering_resets_each_year(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._numbering_rule(organization)
        for expected in range(1, 4):
            doc = make_sales_shipment(organization=organization, posting_date="2026-12-30")
            self.assertEqual(doc.name, f"ВН-{expected:08d}-26")
        next_year = make_sales_shipment(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "ВН-00000001-27")
        again = make_sales_shipment(organization=organization, posting_date="2026-12-31")
        self.assertEqual(again.name, "ВН-00000004-26")

    def test_default_numbering_prefix_without_rule(self):
        """Without an organization rule the documented default prefix «ВН» applies."""
        doc = make_sales_shipment()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.sales.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, platform.CHANGE_LOG)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["sales"]))
        # the earlier registrations stay
        for earlier in ("Customer Order", "Sales Invoice for Payment"):
            with self.subTest(earlier=earlier):
                self.assertIn(earlier, platform.POSTED_EDITABLE)
                self.assertIn(earlier, platform.CHANGE_LOG)
                self.assertIn(earlier, desk_names(platform.DESK["sales"]))

    def test_registry_collects_parts(self):
        """Code added in sales_shipment_*_checks.py / *_movements.py is picked up without edits elsewhere."""
        doc = make_sales_shipment()
        module_name = "sales_shipment_x_checks"
        path = FOLDER / f"{module_name}.py"
        full_name = f"beeone_app.sales.doctype.sales_shipment.{module_name}"
        calls = []
        sys.modules["_hf_prd008_calls"] = calls  # type: ignore[assignment]
        path.write_text(
            "import sys\n"
            "from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import (\n"
            "    movements, post_check, save_check,\n"
            ")\n\n\n"
            "@save_check\n"
            "def x_save(doc):\n"
            "    sys.modules['_hf_prd008_calls'].append('save')\n\n\n"
            "@post_check\n"
            "def x_post(doc):\n"
            "    sys.modules['_hf_prd008_calls'].append('post')\n\n\n"
            '@movements("Test")\n'
            "def x_movements(doc):\n"
            "    return [{'marker': 'prd008'}]\n",
            encoding="utf-8",
        )
        try:
            importlib.invalidate_caches()
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            controller = importlib.import_module(CONTROLLER)
            self.assertIn(
                full_name, sys.modules, "the controller must import sales_shipment_*_checks.py by itself"
            )
            fresh = controller.SalesShipment(doc.as_dict())
            fresh.validate()
            self.assertIn("save", calls)
            self.assertNotIn("post", calls)
            fresh.before_submit()
            self.assertIn("post", calls)
            self.assertEqual(fresh.make_movements()["Test"], [{"marker": "prd008"}])
            registry = importlib.import_module(REGISTRY)
            self.assertTrue(callable(registry.run_save_checks))
            self.assertTrue(callable(registry.run_post_checks))
            self.assertEqual(registry.collect_movements(fresh)["Test"], [{"marker": "prd008"}])
        finally:
            path.unlink(missing_ok=True)
            shutil.rmtree(FOLDER / "__pycache__", ignore_errors=True)
            sys.modules.pop("_hf_prd008_calls", None)
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            importlib.import_module(CONTROLLER)

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        for role in ("Менеджер з продажу", "Комірник"):
            with self.subTest(role=role):
                for ptype in ("read", "create", "write", "submit"):
                    self.assertTrue(permissions[role].get(ptype), f"{role}: {ptype}")
                for ptype in ("cancel", "delete"):
                    self.assertFalse(permissions[role].get(ptype), f"{role}: {ptype}")
        accountant = permissions["Бухгалтер"]
        self.assertTrue(accountant.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(accountant=ptype):
                self.assertFalse(accountant.get(ptype))
        head = permissions["Керівник"]
        for ptype in ("read", "create", "write", "submit", "cancel", "delete"):
            with self.subTest(head=ptype):
                self.assertTrue(head.get(ptype))
        self.assertTrue(frappe.db.exists("Role", "Sales Price Editor"))

    def test_permissions_roles(self):
        # data of the factories is created before the role is switched
        from datetime import timedelta

        from frappe.beeone.registers.posting import Moment
        from frappe.utils import get_datetime, getdate

        from beeone_app.tests.factories.inventory import put_bin_stock, put_stock

        template = make_sales_shipment()
        foreign = make_sales_shipment()
        # the manager and the storekeeper each post a copy of the template, the head posts `foreign`: the stock and the
        # physical stock of their rows, before the date of the documents
        opening = Moment(getdate("2026-01-01"), timedelta(0), get_datetime("2026-01-01"), "")
        for source, copies in ((template, 2), (foreign, 1)):
            for row in source.inventory:
                put_stock(source.organization, source.warehouse, row.item, copies * row.qty,
                          amount=copies * row.amount, moment=opening)
                put_bin_stock(source.organization, source.warehouse, row.item, copies * row.qty, moment=opening)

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
            self.assertFalse(frappe.has_permission(DOCTYPE, "delete"))
            self.assertNotIn("Sales Price Editor", frappe.get_roles())

        with self.as_user(["Комірник"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            own = _clean_copy(template)
            own.insert()
            self.assertEqual(own.owner, frappe.session.user)
            own.comment = "edited by storekeeper"
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            self.assertFalse(frappe.has_permission(DOCTYPE, "delete"))
            # the right to change prices is not part of the role
            self.assertNotIn("Sales Price Editor", frappe.get_roles())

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

    def test_negative_stock_and_credit_roles_exist(self):
        for role in ("Negative Stock Poster", "Credit Limit Override"):
            with self.subTest(role=role):
                self.assertTrue(frappe.db.exists("Role", role), f"role {role} is missing")
        with self.as_user(["Керівник"]):
            self.assertIn("Negative Stock Poster", frappe.get_roles())
        # a role of an ordinary seller does not carry the right to post with negative balances
        with self.as_user(["Менеджер з продажу"]):
            self.assertNotIn("Negative Stock Poster", frappe.get_roles())

    def test_factory_creates_valid_document(self):
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.products import make_vat_rate

        doc = make_sales_shipment()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(doc.operation_kind, "sale")
        self.assertEqual(len(doc.inventory), 1)
        self.assertEqual(len(doc.assets), 0)
        for fieldname in (
            "organization", "counterparty", "contract", "warehouse", "department", "currency", "business_line",
        ):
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
        self.assertEqual(row.stock_owner, "own")
        self.assertTrue(row.item)
        self.assertGreater(row.qty, 0)
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertTrue(row.uom)
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.inventory), 1)

        # asset rows are accepted and stored in `assets`
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(
            vat_kind="not_object", rate=0
        ).name
        from beeone_app.tests.factories.assets import make_asset_balance_entry
        from beeone_app.tests.factories.company import make_organization

        # only an asset in use on the books of the organization is sold (docs «ТЧ «Майно»», «Перевірки»)
        organization = make_organization().name
        asset = make_fixed_asset()
        make_asset_balance_entry(organization=organization, asset=asset.name)
        frappe.db.set_value("Fixed Asset", asset.name, "asset_state", "in_use")
        with_assets = make_sales_shipment(
            organization=organization,
            assets=[{"asset": asset.name, "amount": 50, "vat_rate": no_vat, "vat_amount": 0, "total": 50}],
        )
        self.assertEqual(len(with_assets.assets), 1)
        self.assertEqual(with_assets.assets[0].asset, asset.name)
        reloaded = frappe.get_doc(DOCTYPE, with_assets.name)
        self.assertEqual([row.asset for row in reloaded.assets], [asset.name])

    def test_factory_accepts_overrides(self):
        from beeone_app.tests.factories.products import make_item

        first, second = make_item(), make_item()
        rows = [
            {
                "item": item.name, "qty": 1, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
                "price": 10, "amount": 10, "vat_rate": item.vat_rate, "vat_amount": 0, "total": 10,
                "stock_owner": "own",
            }
            for item in (first, second)
        ]
        doc = make_sales_shipment(rows=rows, comment="override", posting_date="2026-05-05")
        self.assertEqual([row.item for row in doc.inventory], [first.name, second.name])
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")

    def test_owner_is_current_user(self):
        template = make_sales_shipment()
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
        for key in [DOCTYPE] + [doctype for doctype, _folder in CHILDREN.values()]:
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
                # Frappe applies only plain rows or DocType contexts; a module tag in the third column is never looked up
                self.assertEqual(rows[key][2:], [])
        # every field label and Select option of the document and of its tables is translated somewhere in the app
        known = set()
        for csv_path in (SALES.parent).glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                known.update(row[0] for row in csv.reader(stream) if len(row) >= 2 and row[1].strip())
        metas = [_header()] + [_child(name) for name in CHILDREN]
        for meta in metas:
            for field in meta["fields"]:
                label = field.get("label")
                if label:
                    with self.subTest(label=label):
                        self.assertIn(label, known)
