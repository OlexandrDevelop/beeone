# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""FIN-007: Other Expenses (Інші витрати, ІВ) and its table «Витрати» — structure.

Source of truth: docs/фінанси/інші-витрати.md (sections: Призначення, Види операцій, Нумерація і дата, Поля шапки,
Табличні частини, Підсумки документа, Статуси, Права), docs/компанія/нумерація.md, docs/компанія/структурні-одиниці.md.
Where the task text differs from the docs, the tests follow the docs (the differences are listed in the handoff):
- the name carries the two-digit year of the document date (docs/компанія/нумерація.md, «Період скидання»):
  ІВ-26-00000001 (autoname ``numbering``), not ``ІВ-.YYYY.-.#####`` / ``ІВ-2026-``: the names are unique in the whole
  database, the prefix comes from the Numbering Setting of the organization (default prefix ``ІВ``);
- the department links to ``Business Unit`` (the BeeOne identifier of «Структурні одиниці»), not ``Organization Unit``;
- the stored columns of the table are the nine documented ones without ``idx`` (the «10 columns» of the task count the
  standard ``idx`` too);
- the computed fields ``document_amount``, ``vat_total``, ``vat_amount``, ``total`` are not mandatory in the metadata
  (the task lists the eight mandatory header fields; the computation belongs to FIN-404);
- «Закупівельник»: creates the document in the state «Чернетка» (docs, «Права») — create yes, submit/cancel/delete no.

Not covered here (behaviour belongs to FIN-400…FIN-414): defaults, the checks of saving and posting, sums, movements.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Other Expenses"
CHILD = "Other Expenses Item"
APP = Path(__file__).resolve().parents[2]
CONTROLLER = "beeone_app.finance.doctype.other_expenses.other_expenses"
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")

ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
BUYER = "Закупівельник"
ADMIN = "Адміністратор"
SALES_MANAGER = "Менеджер з продажу"

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "organization": "Link",
    "counterparty": "Link",
    "contract": "Link",
    "supplier_doc_number": "Data",
    "supplier_doc_date": "Date",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "amount_includes_vat": "Check",
    "department": "Link",
    "document_amount": "Currency",
    "vat_total": "Currency",
    "comment": "Text",
    "deletion_mark": "Check",
    "expenses": "Table",
}
HEADER_LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "currency": "Currency",
    "department": "Business Unit",
    "expenses": CHILD,
}
REQUIRED = {
    "posting_date", "posting_time", "organization", "counterparty", "contract", "currency", "exchange_rate",
    "exchange_multiplicity",
}
CHILD_TYPES = {
    "income_expense_item": "Link",
    "description": "Data",
    "business_line": "Link",
    "department": "Link",
    "production_order": "Link",
    "amount": "Currency",
    "vat_rate": "Link",
    "vat_amount": "Currency",
    "total": "Currency",
}
CHILD_LINKS = {
    "income_expense_item": "Income Expense Item",
    "business_line": "Business Line",
    "department": "Business Unit",
    "production_order": "Production Order",
    "vat_rate": "VAT Rate",
}


def _meta(doctype=DOCTYPE):
    return frappe.get_meta(doctype)


def _fields(doctype=DOCTYPE):
    return {f.fieldname: f for f in _meta(doctype).fields if f.fieldname}


def _columns(doctype):
    return {f.fieldname for f in _meta(doctype).fields if f.fieldtype not in LAYOUT}


def _clean_copy(source):
    """A new unsaved document with the data of `source`."""
    return frappe.copy_doc(source, ignore_no_copy=False)


def make_other_expenses(**values):
    try:
        from beeone_app.tests.factories.finance import make_other_expenses as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_other_expenses is missing") from exc
    return factory(**values)


class TestFin007OtherExpensesStructure(BeeOneTestCase):
    """Structure contract for the Other Expenses document (FIN-007)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")

    # ------------------------------------------------------------------ DocType

    def test_doctype_submittable_base_class(self):
        meta = _meta()
        self.assertEqual(meta.module, "Finance")
        self.assertEqual(int(meta.is_submittable or 0), 1)
        self.assertFalse(meta.istable)
        self.assertEqual(meta.autoname, "numbering")
        # the title is the number: no title_field means "name" (d56404e9 dropped the explicit "name")
        self.assertEqual(meta.title_field, "number")
        self.assertNotIn("operation_kind", _fields(), "the only kind of operation: no field of the kind")
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.OtherExpenses, BeeOneDocument))
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "istable"), 1)
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "module"), "Finance")
        importlib.import_module("beeone_app.finance.doctype.other_expenses_item.other_expenses_item")

    def test_header_fields_and_types(self):
        fields = _fields()
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].options, target)
        self.assertEqual(int(fields["supplier_doc_number"].length), 30)
        self.assertEqual(int(fields["exchange_rate"].precision), 4)
        self.assertEqual(int(fields["document_amount"].precision or 2), 2)
        self.assertEqual(int(fields["amount_includes_vat"].default), 1)
        self.assertEqual({n for n, f in fields.items() if f.fieldtype == "Table"}, {"expenses"})
        for absent in ("code", "operation_kind", "owner_user"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)

    def test_child_table_fields(self):
        fields = _fields(CHILD)
        # idx is the standard row number: 9 stored columns + idx = the 10 columns of the docs
        self.assertEqual(_columns(CHILD), set(CHILD_TYPES))
        self.assertEqual(len(_columns(CHILD)) + 1, 10)
        for fieldname, fieldtype in CHILD_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
        for fieldname, target in CHILD_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].options, target)
        self.assertEqual(int(fields["description"].length), 250)
        for fieldname in ("amount", "vat_amount", "total"):
            self.assertEqual(int(fields[fieldname].precision or 2), 2)

    def test_child_required_columns(self):
        fields = _fields(CHILD)
        for fieldname in ("income_expense_item", "description", "business_line", "amount"):
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].reqd)
        for fieldname in ("department", "production_order"):
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].reqd)
        # a row without the description is rejected by the metadata
        doc = _clean_copy(make_other_expenses())
        doc.expenses[0].description = None
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)

    def test_required_header_fields(self):
        fields = _fields()
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in REQUIRED)
        template = make_other_expenses()
        # positive control: the copy of a valid document is saved
        _clean_copy(template).insert(ignore_permissions=True)
        for omitted in ("counterparty", "contract", "organization", "currency", "posting_date"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_computed_fields_readonly(self):
        for doctype, names in ((DOCTYPE, ("document_amount", "vat_total")), (CHILD, ("vat_amount", "total"))):
            fields = _fields(doctype)
            for fieldname in names:
                with self.subTest(doctype=doctype, fieldname=fieldname):
                    self.assertTrue(fields[fieldname].read_only)
                    self.assertFalse(fields[fieldname].reqd)
        self.assertFalse(_fields(CHILD)["amount"].read_only)

    def test_rows_are_stored_in_order(self):
        doc = make_other_expenses()
        row = dict(doc.expenses[0].as_dict(no_default_fields=True))
        for key in ("name", "parent", "parentfield", "parenttype", "doctype"):
            row.pop(key, None)
        row["description"] = "Комунальні послуги"
        row["amount"] = 40
        doc.append("expenses", row)
        doc.save(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, doc.name).expenses
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual(stored[1].description, "Комунальні послуги")

    # ------------------------------------------------------------------ numbering

    def _rule(self, organization, prefix):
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

    def test_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        self._rule(organization, "ІВ")
        first = make_other_expenses(organization=organization)
        second = make_other_expenses(organization=organization)
        self.assertEqual(first.name, "ІВ-00000001-26")
        self.assertEqual(second.name, "ІВ-00000002-26")
        self.assertLessEqual(len(first.name), 20)
        self.assertEqual(make_other_expenses(organization=organization, posting_date="2027-01-31").name, "ІВ-00000001-27")

    def test_default_numbering_prefix_without_rule(self):
        first = make_other_expenses()
        second = make_other_expenses()
        for doc in (first, second):
            with self.subTest(name=doc.name):
                self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
                self.assertLessEqual(len(doc.name), 20)
        self.assertNotEqual(first.name, second.name)

    # ------------------------------------------------------------------ permissions

    def test_permission_rows(self):
        rows = {p.role: p for p in _meta().permissions if not int(p.permlevel or 0)}
        for role in (ACCOUNTANT, HEAD, ADMIN):
            for ptype in ("read", "create", "write", "submit", "cancel"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertIn(role, rows)
                    self.assertTrue(rows[role].get(ptype))
        self.assertIn(BUYER, rows)
        for ptype in ("read", "create"):
            self.assertTrue(rows[BUYER].get(ptype), ptype)
        for ptype in ("submit", "cancel", "delete"):
            self.assertFalse(rows[BUYER].get(ptype), ptype)
        self.assertNotIn(SALES_MANAGER, rows)

    def test_accountant_can_submit(self):
        template = make_other_expenses()
        with self.as_user([ACCOUNTANT]):
            doc = _clean_copy(template)
            doc.insert()
            self.assertEqual(doc.owner, frappe.session.user)
            doc.comment = "edited"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 1)
            doc.cancel()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 0)  # the 1C model: cancel ends in a draft

    def test_head_and_admin_work_with_documents(self):
        foreign = make_other_expenses()
        with self.as_user([HEAD]):
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)
        other = make_other_expenses()
        with self.as_user([ADMIN]):
            doc = frappe.get_doc(DOCTYPE, other.name)
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, other.name, "docstatus"), 1)

    def test_buyer_creates_draft_but_cannot_submit(self):
        template = make_other_expenses()
        with self.as_user([BUYER]):
            doc = _clean_copy(template)
            doc.insert()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 0)
            with self.assertRaises(frappe.PermissionError):
                doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 0)

    def test_sales_manager_no_access(self):
        template = make_other_expenses()
        with self.as_user([SALES_MANAGER]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=template.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list(DOCTYPE, pluck="name")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, template.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()

    # ------------------------------------------------------------------ platform

    def test_posted_editable_and_desk(self):
        platform = importlib.import_module("beeone_app.finance.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn("Month Closing", platform.POSTED_EDITABLE, "the earlier registration stays")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["finance"]))
        self.assertIn("Income Expense Item", desk_names(platform.DESK["finance"]), "the earlier registration stays")
        from beeone_app.core.platform import get_posted_editable

        self.assertIn(DOCTYPE, get_posted_editable())

    # ------------------------------------------------------------------ factory

    def test_factory(self):
        doc = make_other_expenses()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(int(doc.amount_includes_vat), 0)
        self.assertEqual((float(doc.exchange_rate), int(doc.exchange_multiplicity)), (1.0, 1))
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(
            (contract.counterparty, contract.organization, contract.contract_kind),
            (doc.counterparty, doc.organization, "with_supplier"),
        )
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.expenses), 1)
        row = reloaded.expenses[0]
        self.assertEqual(row.description, "Оренда")
        self.assertEqual(float(row.amount), 1000.0)
        self.assertEqual(float(frappe.db.get_value("VAT Rate", row.vat_rate, "rate")), 20.0)
        self.assertTrue(frappe.db.get_value("Income Expense Item", row.income_expense_item, "title").startswith("Оренда"))
        self.assertEqual(frappe.db.get_value("Business Line", row.business_line, "is_overhead"), 1)
        # idempotent: every call makes a new document and a new organization
        self.assertNotEqual(make_other_expenses().name, doc.name)
        self.assertNotEqual(make_other_expenses().organization, doc.organization)
        override = make_other_expenses(comment="override", expenses=[])
        self.assertEqual(frappe.db.get_value(DOCTYPE, override.name, "comment"), "override")
        self.assertEqual(len(override.expenses), 0)

    # ------------------------------------------------------------------ translations

    def test_translations(self):
        path = APP / "finance" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertIn("Income Expense Item", rows, "existing rows must stay")
        for key, expected in ((DOCTYPE, "Інші витрати"), (CHILD, "Витрати")):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertEqual(rows[key][1], expected)
                self.assertEqual(rows[key][2:], [])
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 2 and row[1].strip() and (len(row) == 2 or row[2] == "finance"):
                        known.add(row[0])
        for doctype in (DOCTYPE, CHILD):
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype != "Column Break":
                    with self.subTest(label=field.label):
                        self.assertIn(field.label, known)
