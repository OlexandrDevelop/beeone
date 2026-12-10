# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""GRO-012: Bank Receipt (Надходження на рахунок, НР) and its tables «Розшифровка платежу» and «Розшифровка еквайрингу» — structure.

Source of truth: docs/гроші/надходження-на-рахунок.md (sections: Види операцій, Нумерація і дата, Поля шапки,
Табличні частини, Підсумки документа, Права), docs/гроші/надходження-в-касу.md («Розшифровка платежу»),
docs/компанія/нумерація.md, docs/взаєморозрахунки/перерахування.md. Where the task text differs from the docs the
tests follow the docs (as GRO-010/GRO-013):
- the name carries the two-digit year of the document date: НР-26-00000001; the autoname is ``numbering`` (not a
  naming series); names are unique in the whole database, so another organization in the same test has another prefix;
- the stored columns of ``payment_details`` are the documented ones without ``idx`` plus the three type fields of the
  composite links (``order_type``, ``settlement_document_type``, ``invoice_type``); ``idx`` is the standard row number;
- ``settlement_type`` stores ``debt``/``advance``;
- the fields that are mandatory only for some kinds (docs column «Обов'язкове» with «за умови») have no static ``reqd``
  (mandatory-by-kind is GRO-146); static ``reqd`` is only for the unconditional «так».
Not covered: behaviour GRO-140…GRO-145, checks GRO-146, movements GRO-147…149, states GRO-150, basis GRO-151, print
GRO-152, list GRO-153; the composite-link target documents (absent).
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Bank Receipt"
DETAIL = "Bank Receipt Payment Detail"
ACQ = "Bank Receipt Acquiring Detail"
APP = Path(__file__).resolve().parents[2]
CONTROLLER = "beeone_app.money.doctype.bank_receipt.bank_receipt"
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")

ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
SALES_MANAGER = "Менеджер з продажу"
STOREKEEPER = "Комірник"

KINDS = [
    "customer_payment", "supplier_refund", "from_acquirer", "from_delivery_service", "collection", "loan_received", "currency_sale",
    "pfu_reimbursement", "other", "other_settlements",
]
KIND_LABELS = {
    "customer_payment": "Оплата від покупця",
    "supplier_refund": "Повернення від постачальника",
    "from_acquirer": "Від еквайрера",
    "from_delivery_service": "Від служби доставки",  # T-2788
    "collection": "Інкасація",
    "loan_received": "Отримання кредиту",
    "currency_sale": "Продаж валюти",
    "pfu_reimbursement": "Відшкодування від ПФУ",
    "other": "Інше",
}

HEADER_TYPES = {
    "posting_date": "Date",
    "posting_time": "Time",
    "operation_kind": "Select",
    "organization": "Link",
    "bank_account": "Link",
    "currency": "Link",
    "exchange_rate": "Float",
    "exchange_multiplicity": "Int",
    "counterparty": "Link",
    "counterparty_bank_account": "Link",
    "acquiring_terminal": "Link",
    "cash_box": "Link",
    "currency_account": "Link",
    "loan_contract": "Link",
    "loan": "Link",
    "ledger_account": "Link",
    "other_contract": "Link",
    "cash_flow_item": "Link",
    "income_expense_item": "Link",
    "business_line": "Link",
    "document_amount": "Currency",
    "bank_commission": "Currency",
    "bank_document_number": "Data",
    "bank_document_date": "Date",
    "payment_purpose": "Data",
    "statement_line": "Link",
    "comment": "Text",
    "currency_amount": "Currency",
}
HEADER_LINKS = {
    "organization": "Organization",
    "bank_account": "Bank Account",
    "currency": "Currency",
    "counterparty": "Counterparty",
    "counterparty_bank_account": "Bank Account",
    "acquiring_terminal": "Acquiring Terminal",
    "cash_box": "Cash Box",
    "currency_account": "Bank Account",
    "loan_contract": "Counterparty Contract",
    "loan": "Loan",
    "ledger_account": "Ledger Account",
    "other_contract": "Counterparty Contract",
    "cash_flow_item": "Cash Flow Item",
    "income_expense_item": "Income Expense Item",
    "business_line": "Business Line",
    "statement_line": "Bank Statement Line",
    "payment_details": DETAIL,
    "acquiring_details": ACQ,
}
REQUIRED = {
    "posting_date", "posting_time", "operation_kind", "organization", "bank_account", "currency", "exchange_rate",
    "exchange_multiplicity", "cash_flow_item", "document_amount",
}
LENGTHS = {"bank_document_number": 20, "payment_purpose": 250}

DETAIL_COLUMNS = {
    "contract", "order_type", "order", "settlement_document_type", "settlement_document", "invoice_type", "invoice",
    "settlement_type", "settlement_rate", "settlement_multiplicity", "settlement_amount", "payment_amount",
    "vat_rate", "vat_amount",
}
DETAIL_REQUIRED = {
    "contract", "settlement_type", "settlement_rate", "settlement_multiplicity", "settlement_amount",
    "payment_amount", "vat_amount",
}
ACQ_COLUMNS = {"card_operation", "payments_amount", "commission_amount", "credited_amount"}
ACQ_REQUIRED = {"payments_amount", "commission_amount"}


def _meta(doctype=DOCTYPE):
    return frappe.get_meta(doctype)


def _fields(doctype=DOCTYPE):
    return {f.fieldname: f for f in _meta(doctype).fields if f.fieldname}


def _columns(doctype):
    return {f.fieldname for f in _meta(doctype).fields if f.fieldtype not in LAYOUT}


def _clean_copy(source):
    return frappe.copy_doc(source, ignore_no_copy=False)


def make_bank_receipt(**values):
    try:
        from beeone_app.tests.factories.money import make_bank_receipt as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_bank_receipt is missing") from exc
    return factory(**values)


@contextmanager
def _session_user(roles, user_permissions=()):
    """Switch the session to a fresh user with the roles and User Permissions."""
    from beeone_app.tests.factories.company import make_user

    user = make_user(roles=list(roles))
    for allow, value in user_permissions:
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": allow, "for_value": value}
        ).insert(ignore_permissions=True)
    previous = frappe.session.user
    frappe.set_user(user.name)
    try:
        yield user.name
    finally:
        frappe.set_user(previous)


class TestGro012BankReceiptStructure(BeeOneTestCase):
    """Structure contract for the Bank Receipt document (GRO-012)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        from beeone_app.tests.factories.company import make_beeone_settings

        # the contracts of the factories are in their own currencies
        make_beeone_settings(use_multi_currency=1)

    # ------------------------------------------------------------------ DocType

    def test_doctype_exists_and_submittable(self):
        meta = _meta()
        self.assertEqual(meta.module, "Money")
        self.assertEqual(int(meta.is_submittable or 0), 1)
        self.assertFalse(meta.istable)
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.BankReceipt, BeeOneDocument))

    def test_header_fields_present(self):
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
        self.assertEqual(int(fields["exchange_rate"].precision), 4)
        self.assertEqual(int(fields["document_amount"].precision or 2), 2)
        self.assertEqual(int(fields["currency_amount"].precision or 2), 2)
        self.assertTrue(fields["statement_line"].read_only)
        self.assertTrue(fields["currency"].read_only or fields["currency"].fetch_from)
        self.assertEqual(
            {n for n, f in fields.items() if f.fieldtype == "Table"}, {"payment_details", "acquiring_details", "delivery_breakdown"}
        )
        self.assertNotIn("code", fields)

    def test_currency_amount_visible_only_for_currency_sale(self):
        expression = str(_fields()["currency_amount"].depends_on or "")
        self.assertIn("currency_sale", expression)
        self.assertTrue(expression.startswith("eval:"), expression)

    def test_operation_kind_options(self):
        from beeone_app.money.enums import BANK_RECEIPT_KIND

        field = _fields()["operation_kind"]
        self.assertEqual([v for v, _ in BANK_RECEIPT_KIND], KINDS)
        # a mandatory Select has no blank first option
        self.assertEqual(field.options.split("\n"), KINDS)
        self.assertEqual(field.default, "customer_payment")
        for kind, label in KIND_LABELS.items():
            with self.subTest(kind=kind):
                self.assertEqual(frappe._(kind, lang="uk", context="money"), label)
        self.assertEqual(frappe.new_doc(DOCTYPE).operation_kind, "customer_payment")

    def test_payment_details_columns(self):
        field = _fields()["payment_details"]
        self.assertEqual((field.fieldtype, field.options), ("Table", DETAIL))
        self.assertEqual(frappe.db.get_value("DocType", DETAIL, "istable"), 1)
        self.assertEqual(frappe.db.get_value("DocType", DETAIL, "module"), "Money")
        importlib.import_module("beeone_app.money.doctype.bank_receipt_payment_detail.bank_receipt_payment_detail")
        self.assertEqual(_columns(DETAIL), DETAIL_COLUMNS)
        fields = _fields(DETAIL)
        self.assertEqual((fields["contract"].fieldtype, fields["contract"].options), ("Link", "Counterparty Contract"))
        for dynamic, kind in (("order", "order_type"), ("settlement_document", "settlement_document_type"),
                              ("invoice", "invoice_type")):
            with self.subTest(dynamic=dynamic):
                self.assertEqual(fields[dynamic].fieldtype, "Dynamic Link")
                self.assertEqual(fields[dynamic].options, kind)
                self.assertEqual(fields[kind].fieldtype, "Select")
                self.assertTrue(fields[kind].hidden)
        self.assertEqual(fields["settlement_rate"].fieldtype, "Float")
        self.assertEqual(int(fields["settlement_rate"].precision), 4)
        self.assertEqual(fields["settlement_multiplicity"].fieldtype, "Int")
        for fieldname in ("settlement_amount", "payment_amount", "vat_amount"):
            with self.subTest(currency=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Currency")
        self.assertEqual((fields["vat_rate"].fieldtype, fields["vat_rate"].options), ("Link", "VAT Rate"))
        for fieldname in DETAIL_COLUMNS:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in DETAIL_REQUIRED)
        self.assertEqual(fields["settlement_type"].options.split("\n"), ["debt", "advance"])
        self.assertEqual(fields["settlement_type"].default, "debt")

    def test_acquiring_details_columns(self):
        field = _fields()["acquiring_details"]
        self.assertEqual((field.fieldtype, field.options), ("Table", ACQ))
        self.assertEqual(frappe.db.get_value("DocType", ACQ, "istable"), 1)
        self.assertEqual(frappe.db.get_value("DocType", ACQ, "module"), "Money")
        importlib.import_module("beeone_app.money.doctype.bank_receipt_acquiring_detail.bank_receipt_acquiring_detail")
        self.assertEqual(_columns(ACQ), ACQ_COLUMNS)
        fields = _fields(ACQ)
        # docs: «Операція з карткою» is a Link to Card Payment (GRO-015)
        self.assertEqual((fields["card_operation"].fieldtype, fields["card_operation"].options), ("Link", "Card Payment"))
        for fieldname in ("payments_amount", "commission_amount", "credited_amount"):
            with self.subTest(currency=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Currency")
        for fieldname in ACQ_COLUMNS:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in ACQ_REQUIRED)
        self.assertTrue(fields["credited_amount"].read_only)
        for fieldname in ("payments_amount", "commission_amount"):
            self.assertFalse(fields[fieldname].read_only)

    def test_rows_are_stored_in_order(self):
        from beeone_app.tests.factories.money import make_cash_receipt_payment_detail

        doc = make_bank_receipt()
        contract = doc.payment_details[0].contract
        doc.append("payment_details", make_cash_receipt_payment_detail(contract=contract, payment_amount=40))
        doc.save(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, doc.name).payment_details
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual(float(stored[1].payment_amount), 40.0)
        self.assertEqual(stored[1].settlement_type, "debt")

    def test_required_header_enforced_on_save(self):
        template = make_bank_receipt()
        for omitted in ("organization", "bank_account", "cash_flow_item", "posting_date"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        # docs «Сума документа»: entered by hand for the kinds without rows; the save refuses an empty amount
        doc = _clean_copy(make_bank_receipt(kind="collection"))
        doc.document_amount = None
        with self.assertRaisesRegex(frappe.ValidationError, "Сума документа має бути більшою за нуль"):
            doc.insert(ignore_permissions=True)

    def test_detail_row_required_columns_enforced(self):
        doc = _clean_copy(make_bank_receipt())
        doc.payment_details[0].contract = None
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)

    def test_amounts_are_rounded_to_two_places(self):
        # a kind without rows: the amount is entered by hand (for the payment the amount is the sum of the rows)
        doc = make_bank_receipt(kind="collection", document_amount=100.126)
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "document_amount")), 100.13)

    def test_deletion_mark_field(self):
        field = _fields()["deletion_mark"]
        self.assertEqual(field.fieldtype, "Check")
        self.assertFalse(int(field.default or 0))
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, make_bank_receipt().name, "deletion_mark") or 0), 0)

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

    def test_naming_prefix(self):
        meta = _meta()
        self.assertEqual(meta.autoname, "numbering")
        self.assertNotIn("naming_series", _fields())
        self.assertEqual(meta.title_field, "number")
        self.assertTrue(_fields().get("name") is None or _fields()["name"].read_only)
        first = make_bank_receipt()
        second = make_bank_receipt()
        for doc in (first, second):
            with self.subTest(name=doc.name):
                self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
                self.assertLessEqual(len(doc.name), 20)
        self.assertNotEqual(first.name, second.name)

    def test_number_unique_per_organization_and_year(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        other = make_organization().name
        self._rule(organization, "НР")
        self._rule(other, "НБ")
        first = make_bank_receipt(organization=organization)
        second = make_bank_receipt(organization=organization)
        self.assertEqual(first.name, "НР-00000001-26")
        self.assertEqual(second.name, "НР-00000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "НР-00000003-26")
        # the other organization has its own counter with the same numeric part
        third = make_bank_receipt(organization=other)
        self.assertEqual(third.name, "НБ-00000001-26")
        self.assertEqual(third.name.split("-")[-1], first.name.split("-")[-1])
        # a new year restarts the counter
        next_year = make_bank_receipt(organization=organization, posting_date="2027-01-31")
        self.assertEqual(next_year.name, "НР-00000001-27")

    # ------------------------------------------------------------------ platform

    def test_in_posted_editable_and_desk(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn("Cash Payment", platform.POSTED_EDITABLE, "the earlier registration stays")
        from beeone_app.core.platform import get_posted_editable

        self.assertIn(DOCTYPE, get_posted_editable())
        self.assertIn(DOCTYPE, desk_names(platform.DESK["money"]))
        self.assertIn("Cash Payment", desk_names(platform.DESK["money"]), "the earlier registration stays")
        from beeone_app.core.desk import get_desk_sections

        with self.as_user([ACCOUNTANT]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertIn(DOCTYPE, [i.get("doctype") for i in items])
        with self.as_user([STOREKEEPER]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertNotIn(DOCTYPE, [i.get("doctype") for i in items])

    # ------------------------------------------------------------------ permissions

    def test_roles_permissions(self):
        rows = {p.role: p for p in _meta().permissions if not int(p.permlevel or 0)}
        for role in (ACCOUNTANT, HEAD):
            for ptype in ("read", "create", "write", "submit", "cancel"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(rows[role].get(ptype))
        self.assertTrue(rows[SALES_MANAGER].get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(manager=ptype):
                self.assertFalse(rows[SALES_MANAGER].get(ptype))
        self.assertNotIn(STOREKEEPER, rows)

    def test_permissions_accountant_can_submit(self):
        template = make_bank_receipt()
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

    def test_permissions_head_full(self):
        foreign = make_bank_receipt()
        with self.as_user([HEAD]):
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)

    def test_permissions_sales_manager_read_only(self):
        template = make_bank_receipt()
        other = make_bank_receipt()
        with self.as_user([SALES_MANAGER]):
            self.assertIn(other.name, frappe.get_list(DOCTYPE, pluck="name"))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=other.name))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(manager=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, other.name)
            doc.comment = "manager edit"
            with self.assertRaises(frappe.PermissionError):
                doc.save()
            with self.assertRaises(frappe.PermissionError):
                doc.submit()

    def test_permissions_unrelated_roles_have_no_access(self):
        template = make_bank_receipt()
        other = make_bank_receipt()
        for roles in ([STOREKEEPER], []):
            with self.subTest(roles=roles), self.as_user(roles):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=other.name))
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_list(DOCTYPE, pluck="name")
                with self.assertRaises(frappe.PermissionError):
                    _clean_copy(template).insert()

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_organization

        org_a, org_b = make_organization().name, make_organization().name
        doc_a = make_bank_receipt(organization=org_a)
        doc_b = make_bank_receipt(organization=org_b)
        for roles in ([ACCOUNTANT], [SALES_MANAGER]):
            with self.subTest(roles=roles), _session_user(roles, user_permissions=[("Organization", org_a)]) as user:
                names = frappe.get_list(DOCTYPE, pluck="name")
                self.assertIn(doc_a.name, names)
                self.assertNotIn(doc_b.name, names)
                self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc_a.name, user=user))
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name, user=user))
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")

    # ------------------------------------------------------------------ factory

    def test_factory_makes_valid_doc(self):
        doc = make_bank_receipt()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.operation_kind, "customer_payment")
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "docstatus")), 0)
        account = frappe.db.get_value("Bank Account", doc.bank_account, ["owner", "currency"], as_dict=True)
        self.assertEqual(account.owner, doc.organization)
        self.assertEqual((doc.currency, account.currency), ("UAH", "UAH"))
        self.assertEqual(frappe.db.get_value("Cash Flow Item", doc.cash_flow_item, "direction"), "receipt")
        self.assertTrue(doc.counterparty)
        self.assertEqual(len(doc.payment_details), 1)
        row = doc.payment_details[0]
        self.assertEqual(float(row.payment_amount), 100.0)
        self.assertEqual(float(doc.document_amount), 100.0)
        self.assertEqual(frappe.db.get_value("Counterparty Contract", row.contract, "contract_kind"), "with_customer")
        self.assertNotEqual(make_bank_receipt().organization, doc.organization)
        override = make_bank_receipt(organization=doc.organization, comment="override")
        self.assertEqual(override.organization, doc.organization)
        self.assertEqual(frappe.db.get_value(DOCTYPE, override.name, "comment"), "override")
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        reloaded.submit()
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 1)

    def test_factory_kinds(self):
        expected = {
            "supplier_refund": "counterparty",
            "from_acquirer": "acquiring_terminal",
            "collection": "cash_box",
            "loan_received": "loan",
            "currency_sale": "currency_account",
            "other": "income_expense_item",
        }
        for kind, field in expected.items():
            with self.subTest(kind=kind):
                doc = make_bank_receipt(kind=kind)
                self.assertEqual(doc.operation_kind, kind)
                self.assertTrue(frappe.db.get_value(DOCTYPE, doc.name, field))
        self.assertTrue(make_bank_receipt(kind="other").business_line)
        self.assertTrue(make_bank_receipt(kind="loan_received").loan_contract)
        acquirer = make_bank_receipt(kind="from_acquirer")
        self.assertEqual(len(acquirer.acquiring_details), 1)
        self.assertEqual(len(acquirer.payment_details), 0)

    # ------------------------------------------------------------------ translations

    def test_translations_uk(self):
        path = APP / "money" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertIn("Cash Payment", rows, "existing rows must stay")
        for key, expected in ((DOCTYPE, "Надходження на рахунок"), (DETAIL, "Розшифровка платежу"),
                              (ACQ, "Розшифровка еквайрингу")):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertEqual(rows[key][1:], [expected])
                self.assertEqual(frappe._(key, lang="uk", context="money"), expected)
        # every label resolves where Frappe looks it up: a row without context or a row of the label's DocType
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 2 and row[1].strip():
                        known.add((row[0], row[2] if len(row) > 2 else ""))
        labels = {}
        for doctype in (DOCTYPE, DETAIL, ACQ):
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype != "Column Break":
                    labels[(doctype, field.fieldname)] = field.label
                    with self.subTest(label=field.label):
                        self.assertTrue({(field.label, ""), (field.label, doctype)} & known, field.label)
        for (doctype, fieldname), expected in (
            ((DOCTYPE, "document_amount"), "Сума документа"),
            ((DOCTYPE, "payment_details"), "Розшифровка платежу"),
            ((DOCTYPE, "acquiring_details"), "Розшифровка еквайрингу"),
            ((DOCTYPE, "payment_purpose"), "Призначення платежу"),
            ((DETAIL, "payment_amount"), "Сума платежу"),
            ((DETAIL, "settlement_amount"), "Сума розрахунків"),
            ((ACQ, "payments_amount"), "Сума оплат"),
            ((ACQ, "commission_amount"), "Комісія"),
            ((ACQ, "credited_amount"), "Сума зарахування"),
        ):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(doctype, fieldname)], lang="uk", context=doctype), expected)
