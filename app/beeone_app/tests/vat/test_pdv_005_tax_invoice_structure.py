# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for PDV-005: document «Tax Invoice» (Податкова накладна) — structure and rights.

Source of truth: docs/пдв/податкова-накладна.md («Поля шапки», «Табличні частини», «Права»).
Tax rules (numbering, first event, calculation, checks, movements, ЄРПН, print) belong to PDV-010…PDV-015.

Where the task specification differs from the docs, the tests follow the docs:
- the DESK section id is `vat` (its label is «ПДВ»), as in the other platform.py files;
- the compound fields («Складений») are a Dynamic Link plus a type field: `base_document_type`/`base_document`,
  `event_document_type`/`event_document`, `document_type`/`document`; the type fields are Link to DocType and the
  controller keeps the lists of allowed DocTypes (as VAT First Event does), no string Link is invented;
- the docs «Права» name «Бухгалтер» (= role «Бухгалтер-обліковець»), «Керівник», «Менеджер з продажу»;
  «Керівник податкового обліку» and the KEP signing right have no role/object yet;
- `name`, `invoice_number`, `owner`, `erpn_status` are «автоматично»: not statically required in the JSON.

Deferred without stubs (the objects do not exist yet): DocType «Signed Document» (the target of `signed_document`),
the sales «Commission Agent Report» and the retail sales report as allowed base documents, the role
«Керівник податкового обліку», RLS by organizations, numbering of `name`/`invoice_number` (PDV-010), checks (PDV-012).
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Tax Invoice"
ITEM = "Tax Invoice Item"
BASE = "Tax Invoice Base"
VAT = Path(__file__).resolve().parents[2] / "vat"
JSON = {
    DOCTYPE: VAT / "doctype" / "tax_invoice" / "tax_invoice.json",
    ITEM: VAT / "doctype" / "tax_invoice_item" / "tax_invoice_item.json",
    BASE: VAT / "doctype" / "tax_invoice_base" / "tax_invoice_base.json",
}
UK_CSV = VAT / "translations" / "uk.csv"
LAYOUT = ("Section Break", "Column Break", "Tab Break")

HEADER = [
    "posting_date", "posting_time", "operation_kind", "tax_invoice_kind", "organization", "counterparty", "contract",
    "invoice_number", "invoice_date", "first_event_kind", "base_document", "buyer_tin", "buyer_name", "buyer_branch",
    "currency", "exchange_rate", "no_invoice_reason", "erpn_status", "erpn_reg_number", "erpn_reg_date",
    "register_deadline", "signed_document", "total_base", "total_vat", "total_amount", "comment", "deletion_mark",
]
# the documented columns without `idx` (a Frappe standard column); the composite «Документ» is type + value
ITEM_COLUMNS = {
    "item", "item_description", "uktzed_code", "uom", "qty", "price", "vat_rate", "base", "vat_amount", "total",
    "exemption_code", "source_row", "event_document_type", "event_document",
}
BASE_COLUMNS = {"document_type", "document", "document_date", "document_amount", "document_vat"}
LINKS = {
    "organization": "Organization", "counterparty": "Counterparty", "contract": "Counterparty Contract",
    "currency": "Currency", "items": ITEM, "bases": BASE,
}
ITEM_LINKS = {"item": "Item", "uom": "UOM", "vat_rate": "VAT Rate"}
ENUMS = {
    "operation_kind": "tax_invoice_operation", "tax_invoice_kind": "tax_invoice_kind",
    "first_event_kind": "first_event_kind", "no_invoice_reason": "no_invoice_reason", "erpn_status": "erpn_status",
}
LENGTHS = {
    "invoice_number": 20, "buyer_tin": 12, "buyer_name": 250, "buyer_branch": 4, "erpn_reg_number": 20,
}
CONDITIONAL_ORDINARY = ("counterparty", "contract", "first_event_kind", "base_document", "buyer_tin", "buyer_name")
CALCULATED = ("register_deadline", "total_base", "total_vat", "total_amount")
ALIASES = ("erpn_registration_status", "erpn_registration_date", "customs_code", "base_amount")
UK_EXPECTED = {
    "erpn_status": "Статус ЄРПН",
    "erpn_reg_number": "Реєстраційний номер ЄРПН",
    "buyer_tin": "ІПН покупця",
    "invoice_number": "Номер ПН",
    "invoice_date": "Дата складання ПН",
    "register_deadline": "Граничний строк реєстрації",
}
UK_ITEM_EXPECTED = {
    "item_description": "Опис (номенклатура постачання)",
    "uktzed_code": "Код УКТЗЕД / послуги",
    "exemption_code": "Код пільги",
}
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)


def _load(doctype):
    path = JSON[doctype]
    assert path.is_file(), f"DocType definition is missing: {path}"
    return json.loads(path.read_text(encoding="utf-8"))


def _fields(doctype):
    return {f["fieldname"]: f for f in _load(doctype)["fields"] if f.get("fieldname")}


def _options(field):
    return [o for o in str(field.get("options") or "").split("\n") if o]


def _make(**values):
    try:
        from beeone_app.tests.factories.vat import make_tax_invoice
    except ImportError as exc:
        raise AssertionError("Factory make_tax_invoice is missing") from exc
    return make_tax_invoice(**values)


def _copy(source):
    """The copy of the form (@on_copy): «Номер ПН» and the ЄРПН fields are empty, the dates are today (docs, «Номер ПН»)."""
    from beeone_app.tests.forms import copy

    return copy(source)


class TestPdv005TaxInvoiceStructure(HiveFirmTestCase):
    # ------------------------------------------------------------------ header

    def test_invoice_header_all_identifiers(self):
        data = _load(DOCTYPE)
        self.assertEqual(data["name"], DOCTYPE)
        self.assertEqual(str(data["module"]).lower(), "vat")
        fields = _fields(DOCTYPE)
        for name in HEADER:
            with self.subTest(field=name):
                self.assertIn(name, fields)
        types = {
            "posting_date": "Date", "posting_time": "Time", "invoice_date": "Date", "register_deadline": "Date",
            "erpn_reg_date": "Datetime", "exchange_rate": "Float", "comment": "Text", "deletion_mark": "Check",
            "buyer_tin": "Data", "buyer_name": "Data", "buyer_branch": "Data", "invoice_number": "Data",
            "erpn_reg_number": "Data", "total_base": "Currency", "total_vat": "Currency", "total_amount": "Currency",
            "base_document": "Dynamic Link", "signed_document": "Link", "items": "Table", "bases": "Table",
        }
        for name in ENUMS:
            types[name] = "Select"
        for name in LINKS:
            types.setdefault(name, "Link")
        types["items"], types["bases"] = "Table", "Table"
        for name, fieldtype in types.items():
            with self.subTest(type=name):
                self.assertEqual(fields[name]["fieldtype"], fieldtype)
        for name, target in LINKS.items():
            with self.subTest(link=name):
                self.assertEqual(fields[name].get("options"), target)
        for name, length in LENGTHS.items():
            with self.subTest(length=name):
                self.assertEqual(int(fields[name].get("length") or 0), length)
        meta = frappe.get_meta(DOCTYPE)
        for name in HEADER:
            with self.subTest(runtime=name):
                self.assertTrue(meta.has_field(name), f"{name} is not installed")

    def test_invoice_enumerations(self):
        from beeone_app.vat import enums

        fields = _fields(DOCTYPE)
        for name, enum in ENUMS.items():
            with self.subTest(field=name):
                self.assertEqual(_options(fields[name]), enums.ids(enum))
        # the platform default is the first option
        self.assertEqual(_options(fields["operation_kind"])[0], "shipment")
        self.assertEqual(_options(fields["tax_invoice_kind"])[0], "ordinary")
        self.assertEqual(_options(fields["erpn_status"])[0], "not_registered")

    def test_invoice_no_invented_aliases(self):
        header, item, base = _fields(DOCTYPE), _fields(ITEM), _fields(BASE)
        for alias in ALIASES:
            for label, fields in ((DOCTYPE, header), (ITEM, item), (BASE, base)):
                with self.subTest(alias=alias, doctype=label):
                    self.assertNotIn(alias, fields)
        for normative in ("erpn_status", "erpn_reg_date"):
            self.assertIn(normative, header)
        for normative in ("uktzed_code", "base"):
            self.assertIn(normative, item)
        self.assertNotEqual(item["uktzed_code"]["fieldtype"], "Link", "uktzed_code is Data(15), not Link Customs Code")
        self.assertEqual(item["uktzed_code"]["fieldtype"], "Data")

    def test_invoice_operation_kind_and_number(self):
        fields = _fields(DOCTYPE)
        for name in ("operation_kind", "tax_invoice_kind", "invoice_date", "erpn_status", "organization", "currency",
                     "exchange_rate", "posting_date", "posting_time"):
            with self.subTest(required=name):
                self.assertTrue(fields[name].get("reqd"), f"{name} must be required")
        # automatic fields are filled by the platform, not by the user
        self.assertTrue(fields["invoice_number"].get("read_only"))
        self.assertFalse(fields["invoice_number"].get("reqd"))
        self.assertNotIn("name", fields)
        for name in ("buyer_branch", "erpn_reg_number", "erpn_reg_date", "signed_document", "comment"):
            with self.subTest(optional=name):
                self.assertFalse(fields[name].get("reqd"))
        for name in ("erpn_status", "erpn_reg_number", "erpn_reg_date"):
            with self.subTest(read_only=name):
                self.assertTrue(fields[name].get("read_only"), f"{name} comes from the receipt, not typed by hand")
        # real behaviour: the internal name is separate from the invoice number, both are unique per document
        first, second = _make(), _make()
        self.assertTrue(first.name)
        self.assertNotEqual(first.name, first.invoice_number)
        self.assertNotEqual(first.name, second.name)
        self.assertEqual(first.operation_kind, "shipment")
        self.assertEqual(first.erpn_status, "not_registered")
        for omitted in ("organization", "currency"):
            with self.subTest(omitted=omitted):
                doc = _copy(first)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        # «Дата складання ПН» is filled with the date of the first event (docs, «Дата складання ПН»)
        doc = _copy(first)
        doc.invoice_date = None
        doc.insert(ignore_permissions=True)
        self.assertEqual(str(doc.invoice_date), str(doc.first_event_date()))

    def test_invoice_conditional_buyer_fields(self):
        fields = _fields(DOCTYPE)
        for name in CONDITIONAL_ORDINARY:
            with self.subTest(field=name):
                self.assertFalse(fields[name].get("reqd"), f"{name} is conditional, not always required")
                condition = fields[name].get("mandatory_depends_on") or ""
                self.assertIn("tax_invoice_kind", condition)
                self.assertIn("ordinary", condition)
        reason = fields["no_invoice_reason"]
        self.assertFalse(reason.get("reqd"))
        self.assertIn("summary", reason.get("mandatory_depends_on") or "")
        # real behaviour: an ordinary invoice needs the buyer data, a summary one does not
        template = _make()
        for omitted in CONDITIONAL_ORDINARY:
            with self.subTest(omitted=omitted):
                doc = _copy(template)
                doc.set(omitted, None)
                if omitted == "base_document":
                    doc.set("base_document_type", None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        summary = _make(summary=True)
        self.assertFalse(summary.counterparty)
        self.assertFalse(summary.contract)
        self.assertEqual(summary.no_invoice_reason, "other")
        doc = _copy(summary)
        doc.no_invoice_reason = None
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)

    def test_invoice_erpn_signed_document_link(self):
        field = _fields(DOCTYPE)["signed_document"]
        self.assertEqual(field["fieldtype"], "Link")
        self.assertEqual(field.get("options"), "Signed Document", "the journal of submitted reports")
        self.assertTrue(field.get("read_only"), "«автоматично»")
        self.assertFalse(field.get("reqd"))
        for name in ("signed_document",):
            self.assertNotIn(_fields(DOCTYPE)[name]["fieldtype"], ("Text", "Long Text", "Code", "Attach", "Password"))
        # no key / signature body is stored in the invoice
        for name in _fields(DOCTYPE):
            with self.subTest(field=name):
                self.assertNotIn(name, ("signature", "signed_xml", "kep", "private_key", "certificate"))
        self.assertEqual(frappe.get_meta(DOCTYPE).get_field("signed_document").options, "Signed Document")

    # ------------------------------------------------------------------ child tables

    def test_invoice_items_exact_schema(self):
        data = _load(ITEM)
        self.assertEqual(data["name"], ITEM)
        self.assertTrue(data.get("istable"))
        self.assertEqual(str(data["module"]).lower(), "vat")
        fields = _fields(ITEM)
        columns = {n for n, f in fields.items() if f["fieldtype"] not in LAYOUT}
        self.assertEqual(columns, ITEM_COLUMNS)
        self.assertEqual(len(columns) + 1, 15, "the 14 documented ids + the compound split (idx is standard)")
        for name, target in ITEM_LINKS.items():
            with self.subTest(link=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name]["options"], target)
        self.assertEqual(fields["event_document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["event_document"]["options"], "event_document_type")
        self.assertEqual(fields["event_document_type"]["options"], "DocType")
        self.assertEqual(fields["item_description"]["fieldtype"], "Small Text")  # Data allows 1–1000 chars; the 1024-char description is Small Text (T-1555)
        self.assertEqual(int(fields["uktzed_code"].get("length") or 0), 15)
        self.assertEqual(int(fields["exemption_code"].get("length") or 0), 20)
        self.assertEqual(fields["source_row"]["fieldtype"], "Int")
        for name in ("item_description", "vat_rate", "base", "vat_amount", "total", "event_document"):
            with self.subTest(required=name):
                self.assertTrue(fields[name].get("reqd"), f"{name} must be required")
        # the code is required for a row with an item, an exemption or 0 % (docs, «Код УКТЗЕД / послуги»): a server check
        for name in ("item", "uom", "qty", "price", "exemption_code", "source_row", "uktzed_code"):
            with self.subTest(optional=name):
                self.assertFalse(fields[name].get("reqd"), f"{name} is optional/conditional")
        # real behaviour: a row without a required column is rejected
        template = _make()
        for omitted in ("vat_rate", "event_document"):
            with self.subTest(omitted=omitted):
                doc = _copy(template)
                doc.items[0].set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        doc = _copy(template)
        doc.items[0].item_description = None
        with self.assertRaisesRegex(frappe.ValidationError, "У рядку 1 не заповнено опис"):
            doc.insert(ignore_permissions=True)
        from beeone_app.tests.factories.products import make_item

        doc = _copy(template)
        doc.items[0].item = make_item().name
        doc.items[0].uktzed_code = None
        with self.assertRaisesRegex(frappe.ValidationError, "У рядку 1: не заповнено код УКТЗЕД"):
            doc.insert(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, template.name).items[0]
        self.assertEqual(stored.uktzed_code, "8471")
        self.assertEqual(stored.item_description, "Товар для ПН")
        self.assertEqual(stored.event_document_type, "Sales Shipment")
        self.assertEqual((stored.base, stored.vat_amount, stored.total), (100, 20, 120))

    def test_invoice_bases_exact_schema(self):
        data = _load(BASE)
        self.assertEqual(data["name"], BASE)
        self.assertTrue(data.get("istable"))
        fields = _fields(BASE)
        self.assertEqual({n for n, f in fields.items() if f["fieldtype"] not in LAYOUT}, BASE_COLUMNS)
        self.assertEqual(fields["document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["document"]["options"], "document_type")
        self.assertEqual(fields["document_type"]["options"], "DocType")
        self.assertEqual(fields["document_date"]["fieldtype"], "Date")
        for name in ("document_amount", "document_vat"):
            self.assertEqual(fields[name]["fieldtype"], "Currency")
            self.assertEqual(str(fields[name].get("precision")), "2")
        for name in BASE_COLUMNS:
            with self.subTest(required=name):
                self.assertTrue(fields[name].get("reqd"), f"{name} must be required")
        header = _fields(DOCTYPE)["bases"]
        self.assertEqual(header["options"], BASE)
        self.assertIn("summary", header.get("depends_on") or "", "the table is shown only for the summary invoice")
        self.assertEqual(frappe.get_meta(DOCTYPE).get_field("bases").options, BASE)
        summary = _make(summary=True)
        stored = frappe.get_doc(DOCTYPE, summary.name).bases
        self.assertEqual(len(stored), 1)
        self.assertEqual((stored[0].document_amount, stored[0].document_vat), (120, 20))
        # a document is included in one summary invoice only: the stored invoice is changed, not a copy
        doc = frappe.get_doc(DOCTYPE, summary.name)
        doc.bases[0].document_amount = None
        with self.assertRaises(frappe.MandatoryError):
            doc.save(ignore_permissions=True)

    def test_invoice_compound_links_whitelist(self):
        module = importlib.import_module("beeone_app.vat.doctype.tax_invoice.tax_invoice")
        base_types, summary_types = module.BASE_DOCUMENT_TYPES, module.SUMMARY_DOCUMENT_TYPES
        for allowed in ("Sales Shipment", "Service Act", "Bank Receipt", "Cash Receipt"):
            with self.subTest(base=allowed):
                self.assertIn(allowed, base_types)
        for allowed in ("Sales Shipment", "Service Act"):
            with self.subTest(summary=allowed):
                self.assertIn(allowed, summary_types)
        for forbidden in ("Bank Receipt", "Cash Receipt", "Item", "User"):
            with self.subTest(summary_forbidden=forbidden):
                self.assertNotIn(forbidden, summary_types)
        self.assertNotIn("Item", base_types)
        self.assertEqual(len(set(base_types)), len(base_types))
        # real behaviour: a foreign DocType is rejected in each of the three compound fields
        doc = _make()
        doc.validate()
        doc.base_document_type = "Item"
        with self.assertRaises(frappe.ValidationError):
            doc.validate()
        doc = _make()
        doc.items[0].event_document_type = "Item"
        with self.assertRaises(frappe.ValidationError):
            doc.validate()
        doc = _make(summary=True)
        doc.validate()
        doc.bases[0].document_type = "Cash Receipt"
        with self.assertRaises(frappe.ValidationError):
            doc.validate()

    def test_invoice_numbers_precision(self):
        header, item = _fields(DOCTYPE), _fields(ITEM)
        self.assertEqual(item["qty"]["fieldtype"], "Float")
        self.assertEqual(str(item["qty"].get("precision")), "3")
        for name in ("price", "base", "vat_amount", "total"):
            with self.subTest(column=name):
                self.assertEqual(item[name]["fieldtype"], "Currency")
                self.assertEqual(str(item[name].get("precision")), "2")
        self.assertEqual(header["exchange_rate"]["fieldtype"], "Float")
        self.assertEqual(str(header["exchange_rate"].get("precision")), "4")
        for name in ("total_base", "total_vat", "total_amount"):
            with self.subTest(total=name):
                self.assertEqual(str(header[name].get("precision")), "2")
                self.assertTrue(header[name].get("read_only"), f"{name} is calculated")
        self.assertTrue(header["register_deadline"].get("read_only"))
        # stored values keep the precision
        # the rate is the NBU rate of the currency on the invoice date (A2); for the hryvnia it is 1
        from beeone_app.tests.factories.company import enable_options, make_currency, make_currency_rate

        enable_options("use_multi_currency")
        currency = make_currency().name
        make_currency_rate(currency=currency, rate=41.23456, multiplicity=1)
        doc = _make(currency=currency)
        doc.items[0].qty = 1.23456
        doc.items[0].price = 10.126
        doc.save(ignore_permissions=True)
        doc = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(float(doc.exchange_rate), 41.2346)
        self.assertEqual(float(doc.items[0].qty), 1.235)
        self.assertEqual(float(doc.items[0].price), 10.13)

    # ------------------------------------------------------------------ platform

    def test_invoice_doc_status_platform(self):
        from beeone_app.core.document import HiveFirmDocument

        data = _load(DOCTYPE)
        self.assertEqual(int(data.get("is_submittable") or 0), 1)
        self.assertEqual(frappe.get_meta(DOCTYPE).is_submittable, 1)
        module = importlib.import_module("beeone_app.vat.doctype.tax_invoice.tax_invoice")
        self.assertTrue(issubclass(module.TaxInvoice, HiveFirmDocument))
        importlib.import_module("beeone_app.vat.doctype.tax_invoice_item.tax_invoice_item")
        importlib.import_module("beeone_app.vat.doctype.tax_invoice_base.tax_invoice_base")
        platform = importlib.import_module("beeone_app.vat.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["vat"]))
        from beeone_app.core import platform as core_platform

        self.assertIn(DOCTYPE, core_platform.get_posted_editable())
        from beeone_app.core.desk import get_desk_sections

        self.assertIn(DOCTYPE, [i.get("doctype") or i.get("target") for i in get_desk_sections()["vat"]])
        # the factory makes a saved, unposted document with its two tables
        doc = _make()
        self.assertEqual(doc.docstatus, 0)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(len(doc.items), 1)
        summary = _make(summary=True)
        self.assertEqual(len(summary.bases), 1)
        self.assertNotEqual(summary.name, doc.name)

    # ------------------------------------------------------------------ rights

    def test_invoice_structural_role_permissions(self):
        permissions = {p["role"]: p for p in _load(DOCTYPE).get("permissions", [])}
        for role in ("Бухгалтер-обліковець", "Керівник", "Менеджер з продажу"):
            self.assertTrue(permissions[role].get("read"), role)
        for ptype in ("create", "write", "submit"):
            self.assertTrue(permissions["Бухгалтер-обліковець"].get(ptype), ptype)
        for role in ("Керівник", "Менеджер з продажу"):
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertFalse(permissions[role].get(ptype), f"{role} only reads the tax invoices")
        for role in ("Касир", "Закупівельник", "Комірник"):
            self.assertNotIn(role, permissions)

        template, foreign = _make(), _make()
        with self.as_user(["Бухгалтер-обліковець"]):
            own = _copy(template)
            own.insert()
            own.comment = "edited by the accountant"
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, filters={"name": foreign.name}, pluck="name"))
        for role in ("Керівник", "Менеджер з продажу"):
            with self.subTest(read_only=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
                self.assertIn(foreign.name, frappe.get_list(DOCTYPE, filters={"name": foreign.name}, pluck="name"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=foreign.name))
                with self.assertRaises(PERMISSION_ERRORS):
                    _copy(template).insert()
                doc = frappe.get_doc(DOCTYPE, foreign.name)
                doc.comment = f"edit by {role}"
                with self.assertRaises(PERMISSION_ERRORS):
                    doc.save()
        for role in ("Касир", "Закупівельник", "Комірник"):
            with self.subTest(no_access=role), self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(DOCTYPE, filters={"name": foreign.name}, pluck="name")
                with self.assertRaises(PERMISSION_ERRORS):
                    _copy(template).insert()
        with self.as_user(["Адміністратор"]):
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, filters={"name": foreign.name}, pluck="name"))

    # ------------------------------------------------------------------ translations

    def test_invoice_uk_translations(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1])
        for doctype in (DOCTYPE, ITEM, BASE):
            with self.subTest(doctype=doctype):
                self.assertTrue(by_source.get(doctype), f"no uk translation of '{doctype}'")
        self.assertIn("Податкова накладна", by_source[DOCTYPE])
        for doctype in (DOCTYPE, ITEM, BASE):
            for name, field in _fields(doctype).items():
                if field["fieldtype"] in LAYOUT:
                    continue
                with self.subTest(doctype=doctype, field=name):
                    self.assertTrue(field.get("label"), f"{name} has no label")
                    self.assertTrue(
                        by_source.get(field["label"]) or frappe.get_meta(doctype).get_field(name),
                        f"no uk translation of '{field['label']}'",
                    )
                    self.assertTrue(by_source.get(field["label"]), f"no uk translation of '{field['label']}'")
        for name, expected in UK_EXPECTED.items():
            label = _fields(DOCTYPE)[name]["label"]
            with self.subTest(field=name):
                self.assertIn(expected, by_source.get(label, set()))
        for name, expected in UK_ITEM_EXPECTED.items():
            label = _fields(ITEM)[name]["label"]
            with self.subTest(column=name):
                self.assertIn(expected, by_source.get(label, set()))
