# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""GRO-010: Cash Receipt (Надходження в касу, ПКО), its table «Розшифровка платежу» and Cash Limit — structure.

Source of truth: docs/гроші/надходження-в-касу.md (sections: Види операцій, Нумерація і дата, Поля шапки,
Табличні частини, Підсумки документа, Права, Початкові дані), docs/компанія/нумерація.md,
docs/взаєморозрахунки/перерахування.md. Where the task text differs from the docs the tests follow the docs:
- the name carries the two-digit year of the document date (docs/компанія/нумерація.md): ПКО-26-00000001, the
  autoname is ``numbering`` (not a naming series); names are unique in the whole database, so another organization
  in the same test has another prefix;
- the stored columns of the table are the documented ones without ``idx``, plus the three type fields of the
  composite links (``order_type``, ``settlement_document_type``, ``invoice_type``);
- ``settlement_type`` stores ``debt``/``advance`` («Борг»/«Аванс» are their Ukrainian labels);
- the fields ``counterparty``, ``advance_holder``, ``bank_account``, ``income_expense_item``, ``business_line`` are
  not mandatory in the schema (the mandatory-by-kind check is GRO-107); ``detail`` columns follow the docs table.

Not covered because the objects are absent or the behaviour belongs to later tasks: GRO-102…105 (behaviour of the
fields), GRO-106…108 (checks), GRO-109…112 (movements), GRO-113 (RLS by counterparty groups, cashier's own box), the
composite-link target documents (Customer Order, Sales Shipment, … do not exist yet), the right «allow_negative_post»
and the command «Змінити номер» of the head (their objects do not exist yet).
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Cash Receipt"
CHILD = "Cash Receipt Payment Detail"
LIMIT = "Cash Limit"
APP = Path(__file__).resolve().parents[2]
CONTROLLER = "beeone_app.money.doctype.cash_receipt.cash_receipt"
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")

CASHIER = "Касир"
ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
SALES_MANAGER = "Менеджер з продажу"
STOREKEEPER = "Комірник"

# docs/гроші/перерахування.md; other_settlements of T-2284
KINDS = ["customer_payment", "supplier_refund", "advance_holder_return", "from_bank", "other", "other_settlements"]
KIND_LABELS = {
    "customer_payment": "Оплата від покупця",
    "supplier_refund": "Повернення від постачальника",
    "advance_holder_return": "Від підзвітної особи",
    "from_bank": "З банку",
    "other": "Інше",
    "other_settlements": "Інші розрахунки з контрагентами",
}

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "operation_kind": "Select",
    "organization": "Link",
    "cash_box": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "counterparty": "Link",
    "advance_holder": "Link",
    "bank_account": "Link",
    "cash_flow_item": "Link",
    "income_expense_item": "Link",
    "business_line": "Link",
    "document_amount": "Currency",
    "accepted_from": "Data",
    "basis": "Data",
    "attachment": "Data",
    "cashier": "Link",
    "comment": "Text",
    "payment_details": "Table",
    "deletion_mark": "Check",
}
HEADER_LINKS = {
    "organization": "Organization",
    "cash_box": "Cash Box",
    "currency": "Currency",
    "counterparty": "Counterparty",
    "advance_holder": "Employee",
    "bank_account": "Bank Account",
    "cash_flow_item": "Cash Flow Item",
    "income_expense_item": "Income Expense Item",
    "business_line": "Business Line",
    "cashier": "Employee",
    "payment_details": CHILD,
}
REQUIRED = {
    "posting_date", "posting_time", "operation_kind", "organization", "cash_box", "currency", "exchange_rate",
    "exchange_multiplicity", "cash_flow_item", "document_amount", "accepted_from",
}
LENGTHS = {"accepted_from": 150, "basis": 250, "attachment": 250}

DETAIL_COLUMNS = {
    "contract", "order_type", "order", "settlement_document_type", "settlement_document", "invoice_type", "invoice",
    "settlement_type", "settlement_rate", "settlement_multiplicity", "settlement_amount", "payment_amount",
    "vat_rate", "vat_amount",
}
DETAIL_REQUIRED = {
    "contract", "settlement_type", "settlement_rate", "settlement_multiplicity", "settlement_amount",
    "payment_amount", "vat_amount",
}


def _meta(doctype=DOCTYPE):
    return frappe.get_meta(doctype)


def _fields(doctype=DOCTYPE):
    return {f.fieldname: f for f in _meta(doctype).fields if f.fieldname}


def _columns(doctype):
    return {f.fieldname for f in _meta(doctype).fields if f.fieldtype not in LAYOUT}


def _options(field):
    return [v.strip() for v in (field.options or "").split("\n") if v.strip()]


def _clean_copy(source):
    return frappe.copy_doc(source, ignore_no_copy=False)


def make_cash_receipt(**values):
    try:
        from beeone_app.tests.factories.money import make_cash_receipt as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_cash_receipt is missing") from exc
    return factory(**values)


def make_cash_receipt_payment_detail(**values):
    try:
        from beeone_app.tests.factories.money import make_cash_receipt_payment_detail as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_cash_receipt_payment_detail is missing") from exc
    return factory(**values)


def make_cash_limit(**values):
    try:
        from beeone_app.tests.factories.money import make_cash_limit as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_cash_limit is missing") from exc
    return factory(**values)


class TestGro010CashReceiptStructure(BeeOneTestCase):
    """Structure contract for the Cash Receipt document and the Cash Limit register (GRO-010)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")

    # ------------------------------------------------------------------ DocType

    def test_doctype_fields_header(self):
        fields = _fields()
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in REQUIRED)
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].options, target)
        for fieldname, length in LENGTHS.items():
            with self.subTest(length=fieldname):
                self.assertEqual(int(fields[fieldname].length), length)
        self.assertTrue(fields["currency"].read_only)
        self.assertEqual({n for n, f in fields.items() if f.fieldtype == "Table"}, {"payment_details"})
        # the number is the name; no separate code
        self.assertNotIn("code", fields)

    def test_operation_kind_options(self):
        from beeone_app.money.enums import CASH_RECEIPT_KIND

        field = _fields()["operation_kind"]
        # the set of the docs; the form keeps «Інше» last (docs list other_settlements after it)
        self.assertEqual(sorted(v for v, _ in CASH_RECEIPT_KIND), sorted(KINDS))
        # a mandatory Select has no blank first option; the options are the enum in its order
        self.assertEqual(field.options.split("\n"), [v for v, _ in CASH_RECEIPT_KIND])
        self.assertEqual(field.default, "customer_payment")
        for kind, label in KIND_LABELS.items():
            with self.subTest(kind=kind):
                self.assertEqual(frappe._(kind, lang="uk", context="money"), label)
        doc = frappe.new_doc(DOCTYPE)
        self.assertEqual(doc.operation_kind, "customer_payment")

    def test_child_table_columns(self):
        field = _fields()["payment_details"]
        self.assertEqual((field.fieldtype, field.options), ("Table", CHILD))
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "istable"), 1)
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "module"), "Money")
        importlib.import_module("beeone_app.money.doctype.cash_receipt_payment_detail.cash_receipt_payment_detail")
        columns = _columns(CHILD)
        self.assertEqual(columns, DETAIL_COLUMNS)
        fields = _fields(CHILD)
        self.assertEqual((fields["contract"].fieldtype, fields["contract"].options), ("Link", "Counterparty Contract"))
        for dynamic, kind in (("order", "order_type"), ("settlement_document", "settlement_document_type"),
                              ("invoice", "invoice_type")):
            with self.subTest(dynamic=dynamic):
                self.assertEqual(fields[dynamic].fieldtype, "Dynamic Link")
                self.assertEqual(fields[dynamic].options, kind)
                self.assertEqual(fields[kind].fieldtype, "Select")
                self.assertTrue(fields[kind].hidden)
        self.assertEqual(fields["settlement_rate"].fieldtype, "Float")
        self.assertEqual(fields["settlement_multiplicity"].fieldtype, "Int")
        for fieldname in ("settlement_amount", "payment_amount", "vat_amount"):
            with self.subTest(currency=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Currency")
        self.assertEqual((fields["vat_rate"].fieldtype, fields["vat_rate"].options), ("Link", "VAT Rate"))
        for fieldname in DETAIL_COLUMNS:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in DETAIL_REQUIRED)
        # settlement_type: «Борг»/«Аванс»
        from beeone_app.settlements.enums import SettlementType

        self.assertEqual(list(SettlementType.OPTIONS), ["debt", "advance"])
        self.assertEqual(fields["settlement_type"].options.split("\n"), ["debt", "advance"])
        self.assertEqual(fields["settlement_type"].default, "debt")

    def test_field_types_precision(self):
        header, child = _fields(), _fields(CHILD)
        self.assertEqual(int(header["document_amount"].precision or 2), 2)
        self.assertEqual(int(header["exchange_rate"].precision), 4)
        self.assertEqual(int(child["settlement_rate"].precision), 4)
        for fieldname in ("settlement_amount", "payment_amount", "vat_amount"):
            with self.subTest(fieldname=fieldname):
                self.assertEqual(int(child[fieldname].precision or 2), 2)
        # real values: the amounts are rounded to 2 places on save
        doc = make_cash_receipt(kind="from_bank", document_amount=100.126)
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "document_amount")), 100.13)

    def test_detail_row_required_columns_enforced(self):
        template = make_cash_receipt()
        doc = _clean_copy(template)
        doc.payment_details[0].contract = None
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)
        doc = _clean_copy(template)
        row = doc.payment_details[0]
        for column in ("order", "settlement_document", "invoice", "vat_rate"):
            row.set(column, None)
        doc.insert(ignore_permissions=True)

    def test_required_header_enforced_on_save(self):
        template = make_cash_receipt()
        _clean_copy(template).insert(ignore_permissions=True)
        for omitted in ("organization", "cash_box", "cash_flow_item", "accepted_from", "posting_date"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_detail_rows_are_stored_in_order(self):
        doc = make_cash_receipt()
        contract = doc.payment_details[0].contract
        row = make_cash_receipt_payment_detail(contract=contract, payment_amount=40)
        keys = set(row)
        doc.append("payment_details", row)
        doc.save(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, doc.name).payment_details
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual(float(stored[1].payment_amount), 40.0)
        self.assertEqual(stored[1].settlement_type, "debt")
        self.assertTrue(keys <= DETAIL_COLUMNS | {"doctype"}, f"unknown keys in the row: {keys}")

    # ------------------------------------------------------------------ Cash Limit

    def test_cash_limit_doctype(self):
        self.assertTrue(frappe.db.exists("DocType", LIMIT), f"DocType {LIMIT} відсутній")
        meta = _meta(LIMIT)
        self.assertEqual(meta.module, "Money")
        self.assertFalse(int(meta.is_submittable or 0))
        fields = _fields(LIMIT)
        self.assertEqual((fields["period_start"].fieldtype, bool(fields["period_start"].reqd)), ("Date", True))
        self.assertEqual((fields["counterparty_type"].fieldtype, bool(fields["counterparty_type"].reqd)), ("Select", True))
        self.assertEqual(_options(fields["counterparty_type"]), ["business", "individual"])
        self.assertEqual((fields["limit_amount"].fieldtype, bool(fields["limit_amount"].reqd)), ("Currency", True))
        self.assertEqual(int(fields["limit_amount"].precision or 2), 2)
        importlib.import_module("beeone_app.money.doctype.cash_limit.cash_limit")

    def test_cash_limit_unique_pair(self):
        first = make_cash_limit(counterparty_type="business", limit_amount=10000, period_start="2031-01-01")
        self.assertTrue(frappe.db.exists(LIMIT, first.name))
        self.assertEqual(float(frappe.db.get_value(LIMIT, first.name, "limit_amount")), 10000.0)
        with self.assertRaises(frappe.DuplicateEntryError):
            make_cash_limit(counterparty_type="business", limit_amount=20000, period_start="2031-01-01")
        # the same date for the other type and the other date for the same type are different keys
        make_cash_limit(counterparty_type="individual", limit_amount=50000, period_start="2031-01-01")
        later = make_cash_limit(counterparty_type="business", limit_amount=12000, period_start="2031-02-01")
        self.assertTrue(frappe.db.exists(LIMIT, later.name))
        for missing in ("period_start", "counterparty_type", "limit_amount"):
            with self.subTest(omitted=missing):
                data = {"doctype": LIMIT, "period_start": "2032-01-01", "counterparty_type": "business",
                        "limit_amount": 1}
                data.pop(missing)
                with self.assertRaises(frappe.MandatoryError):
                    frappe.get_doc(data).insert(ignore_permissions=True)

    # ------------------------------------------------------------------ class / numbering / platform

    def test_is_submittable_and_class(self):
        meta = _meta()
        self.assertEqual(meta.module, "Money")
        self.assertEqual(int(meta.is_submittable or 0), 1)
        self.assertFalse(meta.istable)
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.CashReceipt, BeeOneDocument))
        field = _fields()["deletion_mark"]
        self.assertEqual(field.fieldtype, "Check")
        self.assertFalse(int(field.default or 0))
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, make_cash_receipt().name, "deletion_mark") or 0), 0)
        self.assertFalse(int(_meta(LIMIT).is_submittable or 0))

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

    def test_naming_series_pko(self):
        from beeone_app.tests.factories.company import make_organization

        self.assertEqual(_meta().autoname, "numbering")
        self.assertNotIn("naming_series", _fields())
        organization = make_organization().name
        other = make_organization().name
        self._rule(organization, "ПКО")
        self._rule(other, "ПКБ")
        first = make_cash_receipt(organization=organization)
        second = make_cash_receipt(organization=organization)
        self.assertEqual(first.name, "ПКО-00000001-26")
        self.assertEqual(second.name, "ПКО-00000002-26")
        self.assertLessEqual(len(first.name), 20)
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ПКО-00000003-26")
        self.assertEqual(make_cash_receipt(organization=other).name, "ПКБ-00000001-26")
        next_year = make_cash_receipt(organization=organization, posting_date="2027-01-31")
        self.assertEqual(next_year.name, "ПКО-00000001-27")
        self.assertTrue(frappe.db.exists(DOCTYPE, next_year.name))

    def test_default_numbering_prefix_without_rule(self):
        first = make_cash_receipt()
        second = make_cash_receipt()
        for doc in (first, second):
            with self.subTest(name=doc.name):
                self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
                self.assertLessEqual(len(doc.name), 20)
        self.assertNotEqual(first.name, second.name)

    def test_platform_registration(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn("Cash Payment", platform.POSTED_EDITABLE, "the earlier registration stays")
        from beeone_app.core.platform import get_posted_editable

        self.assertIn(DOCTYPE, get_posted_editable())
        self.assertIn(DOCTYPE, desk_names(platform.DESK["money"]))
        self.assertIn("Cash Payment", desk_names(platform.DESK["money"]), "the earlier registration stays")
        from beeone_app.core.desk import get_desk_sections

        with self.as_user([CASHIER]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertIn(DOCTYPE, [i.get("doctype") for i in items])
        with self.as_user([STOREKEEPER]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertNotIn(DOCTYPE, [i.get("doctype") for i in items])

    # ------------------------------------------------------------------ permissions

    def test_roles_permissions(self):
        rows = {p.role: p for p in _meta().permissions if not int(p.permlevel or 0)}
        for ptype in ("read", "create", "write", "submit", "print"):
            with self.subTest(cashier=ptype):
                self.assertTrue(rows[CASHIER].get(ptype))
        for ptype in ("cancel", "delete"):
            with self.subTest(cashier=ptype):
                self.assertFalse(rows[CASHIER].get(ptype))
        for role in (ACCOUNTANT, HEAD):
            for ptype in ("read", "create", "write", "submit", "cancel", "print"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(rows[role].get(ptype))
        self.assertTrue(rows[SALES_MANAGER].get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(manager=ptype):
                self.assertFalse(rows[SALES_MANAGER].get(ptype))
        self.assertNotIn(STOREKEEPER, rows)

    def test_permissions_by_role_with_real_actions(self):
        template = make_cash_receipt()
        foreign = make_cash_receipt()
        other = make_cash_receipt()

        with self.as_user([ACCOUNTANT]):
            own = _clean_copy(template)
            own.insert()
            self.assertEqual(own.owner, frappe.session.user)
            own.comment = "edited by the accountant"
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            own.cancel()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 0)  # the 1C model: cancel ends in a draft

        with self.as_user([HEAD]):
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)

        with self.as_user([SALES_MANAGER]):
            self.assertIn(other.name, frappe.get_list(DOCTYPE, pluck="name"))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(manager=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, other.name)
            doc.comment = "manager edit"
            with self.assertRaises(frappe.PermissionError):
                doc.save()

        for roles in ([STOREKEEPER], []):
            with self.subTest(roles=roles), self.as_user(roles):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_list(DOCTYPE, pluck="name")
                with self.assertRaises(frappe.PermissionError):
                    _clean_copy(template).insert()

    def test_cashier_creates_and_submits(self):
        template = make_cash_receipt()
        with self.as_user([CASHIER]):
            doc = _clean_copy(template)
            doc.insert()
            doc.comment = "cashier edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 1)
            with self.assertRaises(frappe.PermissionError):
                doc.cancel()

    # ------------------------------------------------------------------ factories

    def test_factory_make_cash_receipt(self):
        doc = make_cash_receipt(kind="from_bank", document_amount=100)
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.operation_kind, "from_bank")
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "docstatus")), 0)
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "document_amount")), 100.0)
        self.assertTrue(doc.bank_account)
        default = make_cash_receipt()
        self.assertEqual(default.operation_kind, "customer_payment")
        self.assertEqual(str(default.posting_date), "2026-03-15")
        box = frappe.db.get_value("Cash Box", default.cash_box, ["organization", "currency"], as_dict=True)
        self.assertEqual((box.organization, box.currency), (default.organization, default.currency))
        self.assertEqual(frappe.db.get_value("Cash Flow Item", default.cash_flow_item, "direction"), "receipt")
        self.assertTrue(default.counterparty and default.accepted_from)
        self.assertEqual(len(default.payment_details), 1)
        row = default.payment_details[0]
        self.assertEqual(
            frappe.db.get_value("Counterparty Contract", row.contract, "contract_kind"), "with_customer"
        )
        self.assertEqual(float(default.document_amount), float(row.payment_amount))
        self.assertNotEqual(make_cash_receipt().organization, default.organization)
        override = make_cash_receipt(organization=default.organization, comment="override")
        self.assertEqual(override.organization, default.organization)
        self.assertEqual(frappe.db.get_value(DOCTYPE, override.name, "comment"), "override")
        reloaded = frappe.get_doc(DOCTYPE, default.name)
        reloaded.submit()
        self.assertEqual(frappe.db.get_value(DOCTYPE, default.name, "docstatus"), 1)

    def test_factory_kinds_fill_their_fields(self):
        expected = {
            "supplier_refund": "counterparty",
            "advance_holder_return": "advance_holder",
            "from_bank": "bank_account",
            "other": "income_expense_item",
        }
        for kind, field in expected.items():
            with self.subTest(kind=kind):
                doc = make_cash_receipt(kind=kind)
                self.assertEqual(doc.operation_kind, kind)
                self.assertTrue(frappe.db.get_value(DOCTYPE, doc.name, field))
        self.assertTrue(make_cash_receipt(kind="other").business_line)

    def test_detail_factory(self):
        template = make_cash_receipt()
        contract = template.payment_details[0].contract
        row = make_cash_receipt_payment_detail(contract=contract, payment_amount=75)
        self.assertIsInstance(row, dict)
        self.assertEqual(row["contract"], contract)
        self.assertEqual(float(row["payment_amount"]), 75.0)
        self.assertEqual(row["settlement_type"], "debt")
        self.assertEqual((float(row["settlement_rate"]), int(row["settlement_multiplicity"])), (1.0, 1))
        self.assertEqual(float(row["settlement_amount"]), 75.0)
        own = make_cash_receipt_payment_detail()
        self.assertEqual(frappe.db.get_value("Counterparty Contract", own["contract"], "contract_kind"), "with_customer")

    # ------------------------------------------------------------------ translations

    def test_titles_uk(self):
        path = APP / "money" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertIn("Cash Payment", rows, "existing rows must stay")
        for key, expected in ((DOCTYPE, "Надходження в касу"), (CHILD, "Розшифровка платежу"),
                              (LIMIT, "Ліміти готівкових розрахунків")):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertEqual(rows[key][1], expected)
                self.assertEqual(rows[key][2:], [])
                self.assertEqual(frappe._(key, lang="uk", context="money"), expected)
        self.assertEqual(_meta().title_field, "number", "the title is the number")
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 2 and row[1].strip() and (len(row) == 2 or row[2] == "money"):
                        known.add(row[0])
        labels = {}
        for doctype in (DOCTYPE, CHILD, LIMIT):
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype != "Column Break":
                    labels[(doctype, field.fieldname)] = field.label
                    with self.subTest(label=field.label):
                        self.assertIn(field.label, known)
        for fieldname, expected in (
            ("document_amount", "Сума документа"), ("accepted_from", "Прийнято від"), ("basis", "Підстава"),
            ("attachment", "Додаток"), ("payment_details", "Розшифровка платежу"),
        ):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(DOCTYPE, fieldname)], lang="uk", context="money"), expected)
        for fieldname, expected in (("payment_amount", "Сума платежу"), ("settlement_amount", "Сума розрахунків")):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(CHILD, fieldname)], lang="uk", context="money"), expected)
        for fieldname in ("period_start", "counterparty_type", "limit_amount"):
            with self.subTest(limit=fieldname):
                translated = frappe._(labels[(LIMIT, fieldname)], lang="uk", context="money")
                self.assertNotEqual(translated, labels[(LIMIT, fieldname)])
