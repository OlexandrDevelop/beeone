# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""GRO-011: Cash Payment (Видаток з каси, ВКО) and its table «Розшифровка платежу» — structure.

Source of truth: docs/гроші/видаток-з-каси.md (sections: Шапка опису, Види операцій, Нумерація і дата,
Поля шапки, Табличні частини, Підсумки документа, Права), docs/гроші/надходження-в-касу.md («Права»),
docs/компанія/нумерація.md, docs/звітність/перерахування.md, docs/взаєморозрахунки/перерахування.md.
Where the task text differs from the docs, the tests follow the docs (the differences are listed in the handoff):
- the name carries the two-digit year of the document date (docs/компанія/нумерація.md, «Період скидання»):
  ВКО-26-00000001 (the autoname is ``numbering``, not a ``naming_series`` ВКО-.YYYY.-.#####); the names are unique in
  the whole database, so another organization in the same test has another prefix;
- ``charge_kind`` is NOT mandatory (visible for «Інше» only); ``tax_period`` is mandatory when ``charge_kind`` is
  filled and is visible for «Інше» only (docs, «Вид розрахунку з бюджетом»; approved by the Team Lead 2026-11-15);
  the options of ``charge_kind`` are the six values of ``budget_charge_kind`` in docs/звітність/перерахування.md;
- the stored columns of the table are the documented ones without ``idx`` (12, with ``payment_request`` of GRO-133),
  plus the three type fields of the composite links (``order_type``, ``settlement_document_type``,
  ``invoice_type``): 15 fields; the «13 columns» of the docs count ``idx`` and not the composite types;
- the kind «Інші розрахунки з контрагентами» (``other_settlements``, T-2284) shows ``counterparty`` and
  ``ledger_account``, and ``other_contract`` when the account has the subconto «Договори»;
- ``settlement_type`` stores the values ``debt``/``advance`` of docs/взаєморозрахунки/перерахування.md
  («Борг»/«Аванс» are their Ukrainian labels);
- ``invoice`` is «Рахунок постачальника» (``Supplier Invoice for Payment``) or «Рахунок на оплату»
  (``Sales Invoice for Payment``), the identifiers of the docs — not ``Payment Invoice``;
- «Права: як у ПКО»: the head of the organization has all rights (not only read), the sales manager reads;
- the cashier works with the documents of «своя каса»: the cash box whose ``cashier`` is the employee linked to the
  user (``Employee.user``).

Not covered here (behaviour belongs to GRO-120…GRO-136): defaults and filling, the checks of saving and posting,
movements, states, the basis, print forms, the list (the save of ``other_settlements``: T-2616). Not covered
because the objects are absent: the documents of the composite links ``order``, ``settlement_document`` and ``invoice`` (Supplier Order, Purchase Receipt,
Supplier Invoice for Payment); the link fields are checked by their types and options only.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Cash Payment"
CHILD = "Cash Payment Detail"
APP = Path(__file__).resolve().parents[2]
CONTROLLER = "beeone_app.money.doctype.cash_payment.cash_payment"
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")

CASHIER = "Касир"
ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
SALES_MANAGER = "Менеджер з продажу"
STOREKEEPER = "Комірник"

KINDS = ["supplier_payment", "customer_refund", "advance_issue", "payroll", "to_bank", "other", "other_settlements"]
CHARGE_KINDS = ["single_tax", "pit", "military_levy", "ssc_self", "income_tax", "vat"]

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
    "payroll_sheet": "Link",
    "bank_account": "Link",
    "cash_flow_item": "Link",
    "ledger_account": "Link",
    "other_contract": "Link",
    "income_expense_item": "Link",
    "business_line": "Link",
    "charge_kind": "Select",
    "tax_period": "Date",
    "document_amount": "Currency",
    "issued_to": "Data",
    "id_document": "Data",
    "basis": "Data",
    "attachment": "Data",
    "cashier": "Link",
    "comment": "Text",
    "total_vat": "Currency",
    "payment_details": "Table",
    "deletion_mark": "Check",
}
HEADER_LINKS = {
    "organization": "Organization",
    "cash_box": "Cash Box",
    "currency": "Currency",
    "counterparty": "Counterparty",
    "advance_holder": "Employee",
    "payroll_sheet": "Payroll Statement",
    "bank_account": "Bank Account",
    "cash_flow_item": "Cash Flow Item",
    "ledger_account": "Ledger Account",
    "other_contract": "Counterparty Contract",
    "income_expense_item": "Income Expense Item",
    "business_line": "Business Line",
    "cashier": "Employee",
    "payment_details": CHILD,
}
REQUIRED = {
    "posting_date", "posting_time", "operation_kind", "organization", "cash_box", "currency", "exchange_rate",
    "exchange_multiplicity", "cash_flow_item", "document_amount", "issued_to",
}
LENGTHS = {"issued_to": 150, "id_document": 150, "basis": 250, "attachment": 250}

# the fields that exist only for some kinds of operation: kinds in which the field is visible and mandatory
CONDITIONAL = {
    "counterparty": {"supplier_payment", "customer_refund", "other_settlements"},
    "advance_holder": {"advance_issue"},
    "payroll_sheet": {"payroll"},
    "bank_account": {"to_bank"},
    "ledger_account": {"other_settlements"},
    "income_expense_item": {"other"},
    "business_line": {"other"},
}
UNCONDITIONAL = (
    "operation_kind", "cash_box", "cash_flow_item", "document_amount", "issued_to", "id_document", "basis",
    "attachment", "cashier", "comment", "posting_date", "posting_time",
)

DETAIL_COLUMNS = {
    "contract", "order_type", "order", "settlement_document_type", "settlement_document", "invoice_type", "invoice",
    "payment_request", "settlement_type", "settlement_rate", "settlement_multiplicity", "settlement_amount",
    "payment_amount", "vat_rate", "vat_amount",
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
    """A new unsaved document with the data of `source`; no_copy fields are copied too."""
    return frappe.copy_doc(source, ignore_no_copy=False)


def _condition(expression, **doc):
    """Evaluate an ``eval:`` expression of depends_on / mandatory_depends_on for a document with `doc` values."""
    if not expression:
        return False
    assert str(expression).startswith("eval:"), f"not an eval expression: {expression}"
    python = str(expression)[5:].replace("===", "==").replace("!==", "!=").replace("&&", " and ").replace("||", " or ")
    return bool(frappe.safe_eval(python, None, {"doc": frappe._dict(doc)}))


def make_cash_payment(**values):
    try:
        from beeone_app.tests.factories.money import make_cash_payment as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_cash_payment is missing") from exc
    return factory(**values)


def make_cash_payment_detail(**values):
    try:
        from beeone_app.tests.factories.money import make_cash_payment_detail as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_cash_payment_detail is missing") from exc
    return factory(**values)


@contextmanager
def _session_user(roles, user_permissions=(), user=None):
    """Switch the session to a user with the roles (a fresh one unless given) and User Permissions."""
    from beeone_app.tests.factories.company import make_user

    user = user or make_user(roles=list(roles))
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


def _fund(doc, amount=1000):
    """Money in the cash box of `doc` before its date: the posting checks the balance of the box."""
    from beeone_app.tests.factories.money import post_cash_balance

    post_cash_balance(doc.organization, "cash", doc.cash_box, doc.currency, amount, date="2026-03-01")


def _variant(template, **changes):
    """A new unsaved document copied from `template` with the header changes; the table is emptied."""
    doc = _clean_copy(template)
    doc.set("payment_details", [])
    for key, value in changes.items():
        doc.set(key, value)
    return doc


class TestGro011CashPaymentStructure(BeeOneTestCase):
    """Structure contract for the Cash Payment document (GRO-011)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        from beeone_app.tests.factories.company import make_beeone_settings

        # the contracts of the factories are in their own currencies
        make_beeone_settings(use_multi_currency=1)

    # ------------------------------------------------------------------ DocType

    def test_doctype_submittable_numbered_controller(self):
        meta = _meta()
        self.assertEqual(meta.module, "Money")
        self.assertEqual(int(meta.is_submittable or 0), 1)
        self.assertFalse(meta.istable)
        self.assertEqual(meta.autoname, "numbering")
        self.assertNotIn("naming_series", _fields(), "the number comes from Numbering Setting, not a series")
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.CashPayment, BeeOneDocument))
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "istable"), 1)
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "module"), "Money")
        importlib.import_module("beeone_app.money.doctype.cash_payment_detail.cash_payment_detail")

    def test_header_fields(self):
        fields = _fields()
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].options, target)
        for fieldname, length in LENGTHS.items():
            with self.subTest(length=fieldname):
                self.assertEqual(int(fields[fieldname].length), length)
        self.assertEqual(int(fields["exchange_rate"].precision), 4)
        self.assertEqual(float(fields["exchange_rate"].default), 1.0)
        self.assertEqual(int(fields["exchange_multiplicity"].default), 1)
        self.assertEqual(int(fields["document_amount"].precision or 2), 2)
        for fieldname in ("currency", "total_vat"):
            with self.subTest(readonly=fieldname):
                self.assertTrue(fields[fieldname].read_only)
        self.assertEqual({n for n, f in fields.items() if f.fieldtype == "Table"}, {"payment_details"})
        # the number is the name; no separate code and no author field (the standard owner)
        for absent in ("code", "owner_user"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)

    def test_mandatory_flags(self):
        fields = _fields()
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in REQUIRED)

    def test_operation_kind_and_charge_kind_options(self):
        fields = _fields()
        from beeone_app.money.enums import CASH_PAYMENT_KIND

        self.assertEqual([v for v, _ in CASH_PAYMENT_KIND], KINDS)
        # a mandatory Select has no blank first option
        self.assertEqual(fields["operation_kind"].options.split("\n"), KINDS)
        # an optional Select starts with a blank option: Frappe must not put the first value into an empty field
        charge = fields["charge_kind"].options.split("\n")
        self.assertEqual(charge[0], "")
        self.assertEqual([v for v in charge if v], CHARGE_KINDS)

    def test_conditional_visibility_and_mandatory(self):
        fields = _fields()
        for fieldname, kinds in CONDITIONAL.items():
            for kind in KINDS:
                with self.subTest(field=fieldname, kind=kind):
                    expected = kind in kinds
                    self.assertEqual(_condition(fields[fieldname].depends_on, operation_kind=kind), expected)
                    self.assertEqual(_condition(fields[fieldname].mandatory_depends_on, operation_kind=kind), expected)
                    self.assertFalse(fields[fieldname].reqd, "a conditional field has no static reqd")
        for fieldname in UNCONDITIONAL:
            with self.subTest(unconditional=fieldname):
                self.assertFalse(fields[fieldname].depends_on, "the field is shown for every kind")
                self.assertFalse(fields[fieldname].mandatory_depends_on)
        # «Договір (інші розрахунки)»: only for other_settlements and an account with the subconto «Договори»
        other_contract = fields["other_contract"]
        self.assertFalse(other_contract.reqd)
        for kind in KINDS:
            for expression in (other_contract.depends_on, other_contract.mandatory_depends_on):
                with self.subTest(other_contract=kind):
                    self.assertEqual(
                        _condition(expression, operation_kind=kind, ledger_account="361", contract_subconto=1),
                        kind == "other_settlements",
                    )
                    self.assertFalse(
                        _condition(expression, operation_kind=kind, ledger_account="361", contract_subconto=0)
                    )
        # the table of the payment details is for the supplier payment and the customer refund
        for kind in KINDS:
            with self.subTest(table=kind):
                self.assertEqual(
                    _condition(fields["payment_details"].depends_on, operation_kind=kind),
                    kind in ("supplier_payment", "customer_refund"),
                )
        # the budget charge: visible for «Інше» only, never mandatory; the period is mandatory once the kind is set
        for kind in KINDS:
            for field in ("charge_kind", "tax_period"):
                with self.subTest(field=field, kind=kind):
                    self.assertEqual(
                        _condition(fields[field].depends_on, operation_kind=kind, charge_kind="vat"), kind == "other"
                    )
            with self.subTest(charge_mandatory=kind):
                self.assertFalse(_condition(fields["charge_kind"].mandatory_depends_on, operation_kind=kind))
        self.assertFalse(fields["charge_kind"].reqd)
        self.assertFalse(fields["tax_period"].reqd)
        self.assertTrue(
            _condition(fields["tax_period"].mandatory_depends_on, operation_kind="other", charge_kind="ssc_self")
        )
        for charge in (None, ""):
            with self.subTest(charge=charge):
                self.assertFalse(
                    _condition(fields["tax_period"].mandatory_depends_on, operation_kind="other", charge_kind=charge)
                )

    def test_required_header_enforced_on_save(self):
        template = make_cash_payment()
        # positive control: the copy of the template is valid
        _clean_copy(template).insert(ignore_permissions=True)
        for omitted in ("organization", "cash_box", "cash_flow_item", "issued_to", "posting_date"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_every_kind_is_saved_with_its_fields(self):
        """Each kind of operation is stored with the fields that belong to it; optional Selects stay empty."""
        from beeone_app.tests.factories.company import make_bank_account
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.company import make_beeone_settings
        from beeone_app.tests.factories.payroll import add_statement_row, make_employee, make_payroll_statement

        # the kinds «Виплата зарплати» and «Видача під звіт» are available when their options are on
        make_beeone_settings(use_payroll=1, use_advance_holders=1)
        template = make_cash_payment()
        org = template.organization
        employee = make_employee(organization=org)
        statement = make_payroll_statement(organization=org)
        add_statement_row(statement, employee.name, 100)
        statement.save(ignore_permissions=True)
        # the cash payment pays an approved statement with an amount left to pay (docs «Відомість»)
        frappe.db.set_value("Payroll Statement", statement.name, "state", "approved")
        account = make_bank_account(owner=org)
        item = make_income_expense_item()
        line = make_business_line()
        cases = {
            "customer_refund": {"counterparty": template.counterparty},
            "advance_issue": {"advance_holder": employee.name, "counterparty": None},
            "payroll": {"payroll_sheet": statement.name, "counterparty": None},
            "to_bank": {"bank_account": account.name, "counterparty": None},
            "other": {
                "income_expense_item": item.name, "business_line": line.name, "counterparty": None,
                "charge_kind": "ssc_self", "tax_period": "2026-02-01",
            },
        }
        for kind, values in cases.items():
            with self.subTest(kind=kind):
                doc = _variant(template, operation_kind=kind, **values)
                if kind == "customer_refund":
                    row = make_cash_payment_detail(contract=template.payment_details[0].contract, payment_amount=100)
                    doc.append("payment_details", row)
                doc.insert(ignore_permissions=True)
                stored = frappe.get_doc(DOCTYPE, doc.name)
                self.assertEqual(stored.operation_kind, kind)
                for fieldname, value in values.items():
                    self.assertEqual(str(stored.get(fieldname) or ""), str(value or ""))
                if kind != "other":
                    self.assertFalse(stored.charge_kind, "an empty optional Select stays empty")
                    self.assertFalse(stored.tax_period)

    # ------------------------------------------------------------------ table

    def test_payment_details_columns(self):
        field = _fields()["payment_details"]
        self.assertEqual(field.fieldtype, "Table")
        self.assertEqual(field.options, CHILD)
        columns = _columns(CHILD)
        self.assertEqual(columns, DETAIL_COLUMNS)
        # the documented columns: № (idx, standard) + 12 stored = 13 of the docs
        self.assertEqual(len(columns - {"order_type", "settlement_document_type", "invoice_type"}) + 1, 13)
        request = _fields(CHILD)["payment_request"]
        self.assertEqual((request.fieldtype, request.options), ("Link", "Payment Request"))

    def test_payment_details_column_types(self):
        fields = _fields(CHILD)
        self.assertEqual((fields["contract"].fieldtype, fields["contract"].options), ("Link", "Counterparty Contract"))
        for dynamic, kind in (("order", "order_type"), ("settlement_document", "settlement_document_type"),
                              ("invoice", "invoice_type")):
            with self.subTest(dynamic=dynamic):
                self.assertEqual(fields[dynamic].fieldtype, "Dynamic Link")
                self.assertEqual(fields[dynamic].options, kind)
                self.assertEqual(fields[kind].fieldtype, "Select")
                self.assertTrue(fields[kind].hidden)
        self.assertEqual(set(_options(fields["order_type"])), {"Supplier Order", "Customer Order"})
        self.assertEqual(
            set(_options(fields["invoice_type"])), {"Supplier Invoice for Payment", "Sales Invoice for Payment"}
        )
        self.assertTrue({"Purchase Receipt", "Sales Shipment"} <= set(_options(fields["settlement_document_type"])))
        self.assertEqual(int(fields["settlement_rate"].precision), 4)
        self.assertEqual(fields["settlement_rate"].fieldtype, "Float")
        self.assertEqual(fields["settlement_multiplicity"].fieldtype, "Int")
        for fieldname in ("settlement_amount", "payment_amount", "vat_amount"):
            with self.subTest(currency=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Currency")
        self.assertEqual((fields["vat_rate"].fieldtype, fields["vat_rate"].options), ("Link", "VAT Rate"))
        self.assertTrue(fields["vat_amount"].read_only)
        for fieldname in DETAIL_COLUMNS:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in DETAIL_REQUIRED)

    def test_settlement_type_options(self):
        field = _fields(CHILD)["settlement_type"]
        from beeone_app.settlements.enums import SettlementType

        self.assertEqual(list(SettlementType.OPTIONS), ["debt", "advance"])
        self.assertEqual(field.options.split("\n"), ["debt", "advance"])
        self.assertEqual(field.default, "debt")
        self.assertEqual(float(_fields(CHILD)["settlement_rate"].default), 1.0)
        self.assertEqual(int(_fields(CHILD)["settlement_multiplicity"].default), 1)

    def test_detail_row_required_columns_enforced(self):
        template = make_cash_payment()
        doc = _clean_copy(template)
        doc.payment_details[0].contract = None
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)
        # the other columns are optional at this level
        doc = _clean_copy(template)
        row = doc.payment_details[0]
        for column in ("order", "settlement_document", "invoice", "vat_rate"):
            row.set(column, None)
        doc.insert(ignore_permissions=True)

    def test_detail_rows_are_stored_in_order(self):
        doc = make_cash_payment()
        contract = doc.payment_details[0].contract
        row = make_cash_payment_detail(contract=contract, payment_amount=40)
        keys = set(row)
        doc.append("payment_details", row)
        doc.save(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, doc.name).payment_details
        self.assertEqual(len(stored), 2)
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual(stored[1].contract, contract)
        self.assertEqual(float(stored[1].payment_amount), 40.0)
        self.assertEqual(stored[1].settlement_type, "debt")
        self.assertTrue(keys <= set(_columns(CHILD)) | {"doctype"}, f"unknown keys in the row: {keys}")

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

    def test_numbering_prefix_per_organization_and_year(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        other = make_organization().name
        self._rule(organization, "ВКО")
        self._rule(other, "ВКБ")
        first = make_cash_payment(organization=organization)
        second = make_cash_payment(organization=organization)
        self.assertEqual(first.name, "ВКО-00000001-26")
        self.assertEqual(second.name, "ВКО-00000002-26")
        self.assertLessEqual(len(first.name), 20)
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "ВКО-00000003-26")
        # the counter of another organization is its own
        self.assertEqual(make_cash_payment(organization=other).name, "ВКБ-00000001-26")
        # a new year restarts the counter
        next_year = make_cash_payment(organization=organization, posting_date="2027-01-31")
        self.assertEqual(next_year.name, "ВКО-00000001-27")
        self.assertTrue(frappe.db.exists(DOCTYPE, next_year.name))

    def test_default_numbering_prefix_without_rule(self):
        first = make_cash_payment()
        second = make_cash_payment()
        for doc in (first, second):
            with self.subTest(name=doc.name):
                self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
                self.assertLessEqual(len(doc.name), 20)
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertNotEqual(first.name, second.name)

    # ------------------------------------------------------------------ platform

    def test_deletion_mark_field(self):
        field = _fields()["deletion_mark"]
        self.assertEqual(field.fieldtype, "Check")
        self.assertFalse(int(field.default or 0))
        doc = make_cash_payment()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark") or 0), 0)

    def test_in_posted_editable(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        from beeone_app.core.platform import get_posted_editable

        self.assertIn(DOCTYPE, get_posted_editable())
        self.assertIn("Customer Order", get_posted_editable(), "the earlier registrations stay")

    def test_in_desk(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["money"]))
        self.assertIn("Cash Flow Item", desk_names(platform.DESK["money"]), "the earlier registration stays")
        from beeone_app.core.desk import get_desk_sections

        with self.as_user([CASHIER]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertIn(DOCTYPE, [i.get("doctype") for i in items])
        with self.as_user([STOREKEEPER]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertNotIn(DOCTYPE, [i.get("doctype") for i in items])

    # ------------------------------------------------------------------ permissions

    def test_permission_rows(self):
        rows = {}
        for perm in _meta().permissions:
            if not int(perm.permlevel or 0):
                rows[perm.role] = perm
        for role in (CASHIER, ACCOUNTANT, HEAD, SALES_MANAGER):
            with self.subTest(role=role):
                self.assertIn(role, rows)
        for ptype in ("read", "create", "write", "submit"):
            with self.subTest(cashier=ptype):
                self.assertTrue(rows[CASHIER].get(ptype))
        for ptype in ("cancel", "delete"):
            with self.subTest(cashier=ptype):
                self.assertFalse(rows[CASHIER].get(ptype))
        for role in (ACCOUNTANT, HEAD):
            for ptype in ("read", "create", "write", "submit", "cancel"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(rows[role].get(ptype))
        self.assertTrue(rows[SALES_MANAGER].get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(manager=ptype):
                self.assertFalse(rows[SALES_MANAGER].get(ptype))
        self.assertNotIn(STOREKEEPER, rows)

    def test_permissions_by_role_with_real_actions(self):
        # data of the factories is created before the role is switched
        template = make_cash_payment()
        foreign = make_cash_payment()
        _fund(template)
        _fund(foreign)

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
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)

        other = make_cash_payment()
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

        # a role without rights on the document does not see it; a user without roles neither
        for roles in ([STOREKEEPER], []):
            with self.subTest(roles=roles), self.as_user(roles):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=other.name))
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_list(DOCTYPE, pluck="name")
                with self.assertRaises(frappe.PermissionError):
                    _clean_copy(template).insert()

    def test_cashier_sees_and_posts_only_own_cash_box(self):
        from beeone_app.tests.factories.company import make_cash_box, make_organization, make_user
        from beeone_app.tests.factories.payroll import make_employee

        org = make_organization().name
        cashier_user = make_user(roles=[CASHIER])
        cashier = make_employee(organization=org, user=cashier_user.name)
        colleague = make_employee(organization=org)
        box_a = make_cash_box(organization=org, cashier=cashier.name)
        box_b = make_cash_box(organization=org, cashier=colleague.name)
        doc_a = make_cash_payment(organization=org, cash_box=box_a.name)
        doc_b = make_cash_payment(organization=org, cash_box=box_b.name)
        _fund(doc_a)
        lonely_user = make_user(roles=[CASHIER])  # a cashier who is not linked to any employee
        foreign_attempt = _clean_copy(doc_b)

        with _session_user([], user=cashier_user) as user:
            names = frappe.get_list(DOCTYPE, filters={"organization": org}, pluck="name")
            self.assertEqual(names, [doc_a.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc_a.name, user=user))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")
            edited = frappe.get_doc(DOCTYPE, doc_b.name)
            edited.comment = "not mine"
            with self.assertRaises(frappe.PermissionError):
                edited.save()
            with self.assertRaises(frappe.PermissionError):
                foreign_attempt.insert()
            own = _clean_copy(doc_a)
            own.insert()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            self.assertEqual(
                sorted(frappe.get_list(DOCTYPE, filters={"organization": org}, pluck="name")),
                sorted([doc_a.name, own.name]),
            )

        with _session_user([], user=lonely_user):
            self.assertEqual(frappe.get_list(DOCTYPE, filters={"organization": org}, pluck="name"), [])

    def test_rls_organization(self):
        from beeone_app.tests.factories.company import make_organization

        org_a, org_b = make_organization().name, make_organization().name
        doc_a = make_cash_payment(organization=org_a)
        doc_b = make_cash_payment(organization=org_b)
        with _session_user([ACCOUNTANT], user_permissions=[("Organization", org_a)]) as user:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(doc_a.name, names)
            self.assertNotIn(doc_b.name, names)
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")

    def test_owner_auto(self):
        template = make_cash_payment()
        with self.as_user([ACCOUNTANT]):
            doc = _clean_copy(template)
            doc.owner = "Administrator"
            doc.insert()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "owner"), frappe.session.user)

    # ------------------------------------------------------------------ factory

    def test_factory_makes_valid_document(self):
        doc = make_cash_payment()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.operation_kind, "supplier_payment")
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(str(doc.posting_date), "2026-03-15")
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        box = frappe.db.get_value("Cash Box", doc.cash_box, ["organization", "currency"], as_dict=True)
        self.assertEqual(box.organization, doc.organization)
        self.assertEqual(doc.currency, box.currency)
        self.assertEqual((float(doc.exchange_rate), int(doc.exchange_multiplicity)), (1.0, 1))
        self.assertTrue(doc.counterparty and doc.issued_to)
        self.assertEqual(frappe.db.get_value("Cash Flow Item", doc.cash_flow_item, "direction"), "payment")
        self.assertEqual(len(doc.payment_details), 1)
        row = doc.payment_details[0]
        contract = frappe.db.get_value(
            "Counterparty Contract", row.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        self.assertEqual(
            (contract.counterparty, contract.organization, contract.contract_kind),
            (doc.counterparty, doc.organization, "with_supplier"),
        )
        self.assertGreater(float(row.payment_amount), 0)
        self.assertEqual(float(doc.document_amount), float(row.payment_amount))
        # every call creates a new organization unless one is given
        self.assertNotEqual(make_cash_payment().organization, doc.organization)
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.payment_details), 1)
        reloaded.submit()
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "docstatus"), 1)

    def test_factory_accepts_overrides(self):
        first = make_cash_payment()
        doc = make_cash_payment(
            organization=first.organization, comment="override", issued_to="Іваненко І. І.", posting_date="2026-05-05"
        )
        self.assertEqual(doc.organization, first.organization)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "issued_to"), "Іваненко І. І.")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")
        empty = make_cash_payment(operation_kind="other", counterparty=None, payment_details=[])
        self.assertEqual(len(empty.payment_details), 0)
        self.assertFalse(empty.counterparty)

    def test_detail_factory(self):
        template = make_cash_payment()
        contract = template.payment_details[0].contract
        row = make_cash_payment_detail(contract=contract, payment_amount=75)
        self.assertIsInstance(row, dict)
        self.assertEqual(row["contract"], contract)
        self.assertEqual(float(row["payment_amount"]), 75.0)
        self.assertEqual(row["settlement_type"], "debt")
        self.assertEqual((float(row["settlement_rate"]), int(row["settlement_multiplicity"])), (1.0, 1))
        self.assertEqual(float(row["settlement_amount"]), 75.0)
        # without a contract the factory makes a supplier contract of its own
        own = make_cash_payment_detail()
        self.assertEqual(frappe.db.get_value("Counterparty Contract", own["contract"], "contract_kind"), "with_supplier")
        override = make_cash_payment_detail(contract=contract, settlement_amount=70, settlement_type="advance")
        self.assertEqual(float(override["settlement_amount"]), 70.0)
        self.assertEqual(override["settlement_type"], "advance")

    # ------------------------------------------------------------------ translations

    def test_translations(self):
        path = APP / "money" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertIn("Cash Flow Item", rows, "existing rows must stay")
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
                # Frappe applies only plain rows or DocType contexts; a module tag in the third column is never looked up
                self.assertEqual(rows[key][2:], [])
        self.assertEqual(rows[DOCTYPE][1], "Видаток з каси")
        self.assertEqual(rows[CHILD][1], "Розшифровка платежу")
        self.assertEqual(frappe._(DOCTYPE, lang="uk", context="money"), "Видаток з каси")
        # every label resolves where Frappe looks it up: a row without context or a row of the label's DocType
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 2 and row[1].strip():
                        known.add((row[0], row[2] if len(row) > 2 else ""))
        labels = {}
        for doctype in (DOCTYPE, CHILD):
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype != "Column Break":
                    labels[(doctype, field.fieldname)] = field.label
                    with self.subTest(label=field.label):
                        self.assertTrue({(field.label, ""), (field.label, doctype)} & known, field.label)
        for fieldname, expected in (
            ("document_amount", "Сума документа"), ("issued_to", "Видати"), ("id_document", "За документом"),
            ("basis", "Підстава"), ("attachment", "Додаток"), ("charge_kind", "Вид розрахунку з бюджетом"),
            ("tax_period", "Податковий період"), ("payment_details", "Розшифровка платежу"),
        ):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(DOCTYPE, fieldname)], lang="uk", context=DOCTYPE), expected)
        for fieldname, expected in (("payment_amount", "Сума платежу"), ("settlement_amount", "Сума розрахунків")):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(CHILD, fieldname)], lang="uk", context=CHILD), expected)
