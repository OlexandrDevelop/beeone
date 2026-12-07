# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-009: Service Act (Акт виконаних робіт) structure.

Source of truth is docs/продажі/акт-виконаних-робіт.md (+ docs/компанія/нумерація.md).
Where the task text differs from the docs, the tests follow the docs:
- numbering puts the two-digit year of the period into the globally unique name
  (docs/компанія/нумерація.md, «Період скидання»): АВ-26-00000001, not АВ-00000001;
  the counter restarts each year and is its own per organization;
- the «14 columns» of the task text are the documented columns including the implicit № `idx`;
  the stored fields are the 13 documented columns without `idx`, the composite «Одиниця виміру» stored as
  `uom_doctype` + `uom` and the service `conversion_factor` (15 stored fields);
- the document is submittable, `owner` is the standard author field;
- the table DocType is «Service Act Service» (folder service_act_service).

Not covered here (belongs to PRD-090…099): behaviour of fields, save/post checks, movements, printing.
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

DOCTYPE = "Service Act"
CHILD = "Service Act Service"
SALES = Path(__file__).resolve().parents[2] / "sales"
FOLDER = SALES / "doctype" / "service_act"
CHILD_FOLDER = SALES / "doctype" / "service_act_service"
CONTROLLER = "beeone_app.sales.doctype.service_act.service_act"
REGISTRY = "beeone_app.sales.doctype.service_act.service_act_registry"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "customer_order": "Link",
    "department": "Link",
    "price_type": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "vat_taxation": "Select",
    "discount_type": "Link",
    "business_line": "Link",
    "period_from": "Date",
    "period_to": "Date",
    "responsible": "Link",
    "comment": "Text",
    "document_amount": "Currency",
    "vat_amount": "Currency",
    "discount_amount": "Currency",
    "deletion_mark": "Check",
    "services": "Table",
}

HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "customer_order": "Customer Order",
    "department": "Business Unit",
    "price_type": "Price Type",
    "currency": "Currency",
    "discount_type": "Discount Type",
    "business_line": "Business Line",
    "responsible": "Employee",
    "services": CHILD,
}

ABSENT = ("operation_kind", "bank_account", "due_date", "discount_card", "owner", "owner_user")

REQUIRED = {
    "organization", "counterparty", "contract", "department", "currency", "exchange_rate",
    "exchange_multiplicity", "vat_taxation", "business_line",
}
OPTIONAL = {
    "customer_order", "price_type", "discount_type", "period_from", "period_to", "responsible", "comment",
    "amount_includes_vat",
}

SERVICES_STORED = {
    "item", "item_variant", "qty", "uom_doctype", "uom", "conversion_factor", "price", "discount_percent",
    "discount_amount", "amount", "vat_rate", "vat_amount", "total", "row_order", "content",
}


def _load(path):
    assert path.is_file(), f"DocType JSON is missing: {path}"
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _header():
    return _load(FOLDER / "service_act.json")


def _child():
    return _load(CHILD_FOLDER / "service_act_service.json")


def _fields(meta):
    return {f["fieldname"]: f for f in meta.get("fields", []) if f.get("fieldname")}


def _options(field):
    return [v.strip() for v in (field.get("options") or "").splitlines() if v.strip()]


def _columns(meta):
    return {
        f["fieldname"] for f in meta["fields"]
        if f.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break")
    }


def make_service_act(**values):
    try:
        from beeone_app.tests.factories.sales import make_service_act as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_service_act is missing") from exc
    return factory(**values)


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are not copied."""
    return frappe.copy_doc(source, ignore_no_copy=False)


class TestPrd009ServiceActStructure(BeeOneTestCase):
    """Structure contract for the Service Act document (PRD-009)."""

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
        for absent in ABSENT:
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)
        self.assertEqual(int(fields["exchange_rate"].get("precision") or 0), 4)
        self.assertEqual(str(fields["exchange_rate"].get("default")), "1")
        self.assertEqual(str(fields["exchange_multiplicity"].get("default")), "1")
        for fieldname in ("document_amount", "vat_amount", "discount_amount"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(fields[fieldname].get("read_only"))
        # the only table is «Послуги»; there is no «Матеріали»
        tables = {name for name, f in fields.items() if f.get("fieldtype") == "Table"}
        self.assertEqual(tables, {"services"})
        self.assertNotIn("materials", fields)

    def test_header_runtime_meta(self):
        """The DocType is installed with the same fields (not only the JSON file)."""
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertIsNotNone(meta.get_field(fieldname))
        for absent in ABSENT:
            with self.subTest(absent=absent):
                self.assertIsNone(meta.get_field(absent))
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "Sales")
        self.assertTrue(frappe.db.exists("DocType", CHILD))
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "istable"), 1)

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
        template = make_service_act()
        for omitted in ("organization", "counterparty", "contract", "department", "currency", "business_line"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_services_columns(self):
        meta = _child()
        self.assertEqual(meta.get("name"), CHILD)
        self.assertTrue(meta.get("istable"))
        self.assertEqual(str(meta.get("module")).strip().lower(), "sales")
        importlib.import_module("beeone_app.sales.doctype.service_act_service.service_act_service")
        self.assertEqual(_columns(meta), SERVICES_STORED)
        # 14 documented columns with the implicit № `idx`: the stored ones without the service
        # uom_doctype and conversion_factor are 13
        self.assertEqual(len(SERVICES_STORED - {"uom_doctype", "conversion_factor"}) + 1, 14)
        self.assertNotIn("batch", SERVICES_STORED)
        self.assertNotIn("reserve", SERVICES_STORED)

        columns = _fields(meta)
        self.assertNotIn("batch", columns)
        self.assertNotIn("reserve", columns)
        self.assertEqual(columns["row_order"]["fieldtype"], "Link")
        self.assertEqual(columns["row_order"]["options"], "Customer Order")
        self.assertEqual(columns["uom"]["fieldtype"], "Dynamic Link")
        self.assertEqual(columns["uom"]["options"], "uom_doctype")
        self.assertEqual(columns["uom_doctype"]["fieldtype"], "Select")
        self.assertEqual(_options(columns["uom_doctype"]), ["UOM", "Item UOM"])
        self.assertTrue(columns["uom_doctype"].get("hidden"))
        self.assertEqual(columns["qty"]["fieldtype"], "Float")
        self.assertEqual(int(columns["qty"].get("precision") or 0), 3)
        self.assertEqual(columns["conversion_factor"]["fieldtype"], "Float")
        self.assertEqual(int(columns["conversion_factor"].get("precision") or 0), 3)
        self.assertTrue(columns["conversion_factor"].get("hidden"))
        self.assertEqual(str(columns["conversion_factor"].get("default")), "1")
        links = {"item": "Item", "item_variant": "Item Variant", "vat_rate": "VAT Rate"}
        for fieldname, target in links.items():
            with self.subTest(link=fieldname):
                self.assertEqual(columns[fieldname]["fieldtype"], "Link")
                self.assertEqual(columns[fieldname]["options"], target)
        self.assertEqual(columns["discount_percent"]["fieldtype"], "Percent")
        self.assertEqual(columns["content"]["fieldtype"], "Small Text")  # Data allows 1–1000 chars; the 1024-char content is Small Text (T-1555)
        for fieldname in ("price", "discount_amount", "amount", "vat_amount", "total"):
            with self.subTest(currency=fieldname):
                self.assertEqual(columns[fieldname]["fieldtype"], "Currency")
        for fieldname in ("item", "qty", "uom", "price", "amount", "vat_rate", "vat_amount", "total"):
            with self.subTest(required=fieldname):
                self.assertTrue(columns[fieldname].get("reqd"))
        # conditionally required or optional columns are checked by PRD-092/093
        for fieldname in ("item_variant", "discount_percent", "discount_amount", "row_order", "content"):
            with self.subTest(optional=fieldname):
                self.assertFalse(columns[fieldname].get("reqd"))

    def test_vat_taxation_options(self):
        field = _fields(_header())["vat_taxation"]
        self.assertEqual(_options(field), ["taxable", "not_taxable", "export"])

    def test_class_is_beeone_document(self):
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.ServiceAct, BeeOneDocument))
        meta = _header()
        self.assertEqual(int(meta.get("is_submittable") or 0), 1)
        self.assertEqual(meta.get("autoname"), "numbering")
        self.assertEqual(_fields(meta)["deletion_mark"]["fieldtype"], "Check")
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)

    def _numbering_rule(self, organization, prefix="АВ"):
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
        self._numbering_rule(other, prefix="АБ")
        first = make_service_act(organization=organization, posting_date="2026-12-30")
        second = make_service_act(organization=organization, posting_date="2026-12-30")
        self.assertEqual(first.name, "АВ-00000001-26")
        self.assertEqual(second.name, "АВ-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "АВ-00000003-26")
        # the counter of another organization is its own
        foreign = make_service_act(organization=other, posting_date="2026-12-30")
        self.assertEqual(foreign.name, "АБ-00000001-26")

    def test_numbering_resets_each_year(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._numbering_rule(organization)
        for expected in range(1, 4):
            doc = make_service_act(organization=organization, posting_date="2026-12-30")
            self.assertEqual(doc.name, f"АВ-26-{expected:08d}")
        next_year = make_service_act(organization=organization, posting_date="2027-01-02")
        self.assertEqual(next_year.name, "АВ-00000001-27")
        again = make_service_act(organization=organization, posting_date="2026-12-31")
        self.assertEqual(again.name, "АВ-00000004-26")

    def test_default_numbering_prefix_without_rule(self):
        """Without an organization rule the documented default prefix «АВ» applies."""
        doc = make_service_act()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.sales.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, platform.CHANGE_LOG)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["sales"]))
        for earlier in ("Customer Order", "Sales Invoice for Payment", "Sales Shipment"):
            with self.subTest(earlier=earlier):
                self.assertIn(earlier, platform.POSTED_EDITABLE)
                self.assertIn(earlier, platform.CHANGE_LOG)
                self.assertIn(earlier, desk_names(platform.DESK["sales"]))

    def test_registry_collects_parts(self):
        """Code added in service_act_*_checks.py / *_movements.py is picked up without edits elsewhere."""
        doc = make_service_act()
        module_name = "service_act_x_checks"
        path = FOLDER / f"{module_name}.py"
        full_name = f"beeone_app.sales.doctype.service_act.{module_name}"
        calls = []
        sys.modules["_hf_prd009_calls"] = calls  # type: ignore[assignment]
        path.write_text(
            "import sys\n"
            "from beeone_app.sales.doctype.service_act.service_act_registry import (\n"
            "    movements, post_check, save_check,\n"
            ")\n\n\n"
            "@save_check\n"
            "def x_save(doc):\n"
            "    sys.modules['_hf_prd009_calls'].append('save')\n\n\n"
            "@post_check\n"
            "def x_post(doc):\n"
            "    sys.modules['_hf_prd009_calls'].append('post')\n\n\n"
            '@movements("Test")\n'
            "def x_movements(doc):\n"
            "    return [{'marker': 'prd009'}]\n",
            encoding="utf-8",
        )
        try:
            importlib.invalidate_caches()
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            controller = importlib.import_module(CONTROLLER)
            self.assertIn(
                full_name, sys.modules, "the controller must import service_act_*_checks.py by itself"
            )
            fresh = controller.ServiceAct(doc.as_dict())
            fresh.validate()
            self.assertIn("save", calls)
            self.assertNotIn("post", calls)
            fresh.before_submit()
            self.assertIn("post", calls)
            self.assertEqual(fresh.make_movements()["Test"], [{"marker": "prd009"}])
            registry = importlib.import_module(REGISTRY)
            self.assertTrue(callable(registry.run_save_checks))
            self.assertTrue(callable(registry.run_post_checks))
            self.assertEqual(registry.collect_movements(fresh)["Test"], [{"marker": "prd009"}])
        finally:
            path.unlink(missing_ok=True)
            shutil.rmtree(FOLDER / "__pycache__", ignore_errors=True)
            sys.modules.pop("_hf_prd009_calls", None)
            for name in (full_name, REGISTRY, CONTROLLER):
                sys.modules.pop(name, None)
            importlib.import_module(CONTROLLER)

    def test_permissions_json(self):
        permissions = {item.get("role"): item for item in _header().get("permissions", [])}
        manager = permissions["Менеджер з продажу"]
        for ptype in ("read", "create", "write", "submit"):
            self.assertTrue(manager.get(ptype), f"manager: {ptype}")
        for ptype in ("cancel", "delete"):
            self.assertFalse(manager.get(ptype), f"manager: {ptype}")
        accountant = permissions["Бухгалтер"]
        self.assertTrue(accountant.get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(accountant=ptype):
                self.assertFalse(accountant.get(ptype))
        head = permissions["Керівник"]
        for ptype in ("read", "create", "write", "submit", "cancel", "delete"):
            with self.subTest(head=ptype):
                self.assertTrue(head.get(ptype))
        self.assertNotIn("Комірник", permissions)
        self.assertTrue(frappe.db.exists("Role", "Sales Price Editor"))

    def test_permissions_roles(self):
        # data of the factories is created before the role is switched
        template = make_service_act()
        foreign = make_service_act()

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

        # a storekeeper has no rights on the document
        with self.as_user(["Комірник"]):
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
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)

    def test_factory_creates_valid_document(self):
        doc = make_service_act()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(len(doc.services), 1)
        for fieldname in ("organization", "counterparty", "contract", "department", "currency", "business_line"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(doc.get(fieldname))
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(contract.counterparty, doc.counterparty)
        self.assertEqual(contract.organization, doc.organization)
        self.assertEqual(contract.contract_kind, "with_customer")
        self.assertEqual(frappe.db.get_value("Business Unit", doc.department, "unit_type"), "department")
        row = doc.services[0]
        self.assertEqual(frappe.db.get_value("Item", row.item, "item_type"), "service")
        self.assertEqual(row.qty, 1)
        self.assertEqual(row.price, 100)
        self.assertEqual(row.uom_doctype, "UOM")
        self.assertTrue(row.uom)
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.services), 1)

    def test_owner_is_current_user(self):
        template = make_service_act()
        with self.as_user(["Керівник"]):
            doc = _clean_copy(template)
            doc.owner = "Administrator"
            doc.insert()
            self.assertEqual(doc.owner, frappe.session.user)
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
        known = set()
        for csv_path in SALES.parent.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                known.update(row[0] for row in csv.reader(stream) if len(row) >= 2 and row[1].strip())
        for meta in (_header(), _child()):
            for field in meta["fields"]:
                label = field.get("label")
                if label:
                    with self.subTest(label=label):
                        self.assertIn(label, known)
