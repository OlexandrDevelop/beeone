# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""GRO-013: Bank Payment (Списання з рахунку, СР) and its tables «Розшифровка платежу» and «Податки» — structure.

Source of truth: docs/гроші/списання-з-рахунку.md (sections: Види операцій, Нумерація і дата, Поля шапки,
Табличні частини, Підсумки документа, Права), docs/гроші/надходження-в-касу.md («Нумерація», «Права»),
docs/компанія/нумерація.md, docs/звітність/перерахування.md, docs/взаєморозрахунки/перерахування.md,
docs/бухоблік/податки-і-збори.md. Where the task text differs from the docs, the tests follow the docs (the differences
are listed in the handoff):
- «Нумерація: як у ПКО»: the name carries the two-digit year of the document date (docs/компанія/нумерація.md,
  «Період скидання»): СР-26-00000001; the autoname is ``numbering``, not a ``naming_series`` СР-.YYYY.-.#####; the
  names are unique in the whole database, so another organization in the same test has another prefix;
- the taxes table links to «Податки і збори» whose identifier is ``Tax Kind`` (not ``Tax``);
- the options of ``charge_kind`` are the six identifiers of ``budget_charge_kind`` in docs/звітність/перерахування.md
  (single_tax, pit, military_levy, ssc_self, income_tax, vat); the column is mandatory (docs, «ТЧ Податки»);
- the stored columns of «Розшифровка платежу» are the documented ones without ``idx`` and without ``payment_request``
  (GRO-163), plus the three type fields of the composite links (``order_type``, ``settlement_document_type``,
  ``invoice_type``): 14 fields;
- ``settlement_type`` stores the values ``debt``/``advance`` of docs/взаєморозрахунки/перерахування.md;
- the conditional mandatory fields (docs column «Обов'язкове») are expressed by ``mandatory_depends_on`` and have no
  static ``reqd``; ``payment_purpose`` is mandatory only for a non-cash payment (checked in GRO-165), so it has no
  static ``reqd`` either.

Not covered here (behaviour belongs to GRO-160…GRO-174): defaults and filling, the checks of saving and posting,
movements, states, the basis, print forms, the list. Not covered because the objects are absent: the right
«Проводити з від'ємними залишками грошей» (registered by GRO-300; the object does not exist yet), the columns
``payment_request`` (GRO-163) and the fields ``payment_order`` / ``payroll_sheet`` (GRO-161/162, tested as absent), the
documents of the composite links ``order``, ``settlement_document`` and ``invoice`` (Supplier Order, Purchase Receipt,
Supplier Invoice for Payment): the link fields are checked by their types and options only.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Bank Payment"
DETAIL = "Bank Payment Detail"
TAX_ROW = "Bank Payment Tax"
APP = Path(__file__).resolve().parents[2]
CONTROLLER = "beeone_app.money.doctype.bank_payment.bank_payment"
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")

ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
BUYER = "Закупівельник"
STOREKEEPER = "Комірник"

KINDS = [
    "supplier_payment", "customer_refund", "tax_payment", "payroll", "cash_withdrawal", "currency_exchange",
    "loan_repayment", "other", "other_settlements",  # other_settlements of T-2284
]
DEAL_KINDS = ["buy", "sell"]
CHARGE_KINDS = ["single_tax", "pit", "military_levy", "ssc_self", "income_tax", "vat"]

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
    "cash_box": "Link",
    "currency_deal_kind": "Select",
    "currency_account": "Link",
    "loan_contract": "Link",
    "interest_amount": "Currency",
    "cash_flow_item": "Link",
    "income_expense_item": "Link",
    "business_line": "Link",
    "document_amount": "Currency",
    "bank_document_number": "Data",
    "bank_document_date": "Date",
    "payment_purpose": "Data",
    "statement_line": "Link",
    "comment": ("Text", "Small Text"),
    "payment_details": "Table",
    "taxes": "Table",
    "deletion_mark": "Check",
}
HEADER_LINKS = {
    "organization": "Organization",
    "bank_account": "Bank Account",
    "currency": "Currency",
    "counterparty": "Counterparty",
    "counterparty_bank_account": "Bank Account",
    "cash_box": "Cash Box",
    "currency_account": "Bank Account",
    "loan_contract": "Counterparty Contract",
    "cash_flow_item": "Cash Flow Item",
    "income_expense_item": "Income Expense Item",
    "business_line": "Business Line",
    "statement_line": "Bank Statement Line",
    "payment_details": DETAIL,
    "taxes": TAX_ROW,
}
REQUIRED = {
    "posting_date", "posting_time", "operation_kind", "organization", "bank_account", "currency", "exchange_rate",
    "exchange_multiplicity", "cash_flow_item", "document_amount",
    "payment_purpose",  # «так для безготівкового платежу» (docs/гроші/списання-з-рахунку.md)
}
LENGTHS = {"bank_document_number": 20, "payment_purpose": 250}

# fields mandatory only for some kinds of operation (docs, column «Обов'язкове»): the kinds that make them mandatory
CONDITIONAL = {
    "counterparty": {"supplier_payment", "customer_refund", "loan_repayment", "other_settlements"},
    "ledger_account": {"other_settlements"},  # T-2284
    "payroll_sheet": {"payroll"},  # GRO-162
    "cash_box": {"cash_withdrawal"},
    "currency_deal_kind": {"currency_exchange"},
    "currency_account": {"currency_exchange"},
    "loan_contract": {"loan_repayment"},
}
# «за умови вид = Інше, або відсотки > 0»
INTEREST_CONDITIONAL = ("income_expense_item", "business_line")
NEVER_MANDATORY = ("counterparty_bank_account", "interest_amount", "bank_document_number", "bank_document_date",
                   "statement_line", "comment", "payment_order")

DETAIL_COLUMNS = {
    "contract", "order_type", "order", "settlement_document_type", "settlement_document", "invoice_type", "invoice",
    "settlement_type", "settlement_rate", "settlement_multiplicity", "settlement_amount", "payment_amount",
    "vat_rate", "vat_amount",
    "payment_request",  # «додається колонка payment_request» (docs/гроші/видаток-з-каси.md, cfa03c1f)
}
DETAIL_REQUIRED = {
    "contract", "settlement_type", "settlement_rate", "settlement_multiplicity", "settlement_amount",
    "payment_amount", "vat_amount",
}
TAX_COLUMNS = {"tax", "charge_kind", "tax_period", "amount"}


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


def make_bank_payment(**values):
    try:
        from beeone_app.tests.factories.money import make_bank_payment as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_bank_payment is missing") from exc
    return factory(**values)


def _detail_row(contract, amount=100, **values):
    row = {
        "contract": contract,
        "settlement_type": "debt",
        "settlement_rate": 1,
        "settlement_multiplicity": 1,
        "settlement_amount": amount,
        "payment_amount": amount,
        "vat_amount": 0,
    }
    row.update(values)
    return row


def _contract(organization, counterparty=None, kind="with_supplier"):
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

    counterparty = counterparty or make_counterparty(is_supplier=1).name
    return make_counterparty_contract(counterparty=counterparty, organization=organization, contract_kind=kind)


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


def _fund(payment, amount=10000):
    """Money on the account of the payment before its date: posting checks the balance («Недостатньо коштів на рахунку»)."""
    from beeone_app.tests.factories.money import post_cash_balance

    post_cash_balance(organization=payment.organization, cash_kind="bank", cash_account=payment.bank_account,
                      currency=payment.currency, amount_currency=amount, date="2026-03-01")


def _card_sheet(organization, account, amount):
    """An approved Payroll Statement of the organization paid by card with `amount` to pay."""
    from beeone_app.tests.factories.payroll import make_employee, make_payroll_settlements_row, make_payroll_statement

    iban = "UA213223130000026007233566001"
    employee = make_employee(organization=organization, payout_method="card", iban=iban)
    make_payroll_settlements_row(organization=organization, employee=employee.name, amount=amount)
    sheet = make_payroll_statement(organization=organization, payout_method="card", cash_account_type="Bank Account",
                                   cash_account=account, employees=[{"employee": employee.name, "amount": amount, "iban": iban}])
    sheet.approve()
    return sheet.name


def _variant(template, **changes):
    """A new unsaved document copied from `template` with the header changes; both tables are emptied."""
    doc = _clean_copy(template)
    doc.set("payment_details", [])
    doc.set("taxes", [])
    for key, value in changes.items():
        doc.set(key, value)
    return doc


class TestGro013BankPaymentStructure(BeeOneTestCase):
    """Structure contract for the Bank Payment document (GRO-013)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")

    # ------------------------------------------------------------------ DocType

    def test_doctype_submittable_numbered_controller(self):
        meta = _meta()
        self.assertEqual(meta.module, "Money")
        self.assertEqual(int(meta.is_submittable or 0), 1)
        self.assertFalse(meta.istable)
        self.assertEqual(meta.autoname, "numbering")
        self.assertNotIn("naming_series", _fields(), "the number comes from Numbering Setting, not a series")
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.BankPayment, BeeOneDocument))
        for child, path in (
            (DETAIL, "beeone_app.money.doctype.bank_payment_detail.bank_payment_detail"),
            (TAX_ROW, "beeone_app.money.doctype.bank_payment_tax.bank_payment_tax"),
        ):
            with self.subTest(child=child):
                self.assertEqual(frappe.db.get_value("DocType", child, "istable"), 1)
                self.assertEqual(frappe.db.get_value("DocType", child, "module"), "Money")
                importlib.import_module(path)
        # the number is the name; no separate code
        self.assertNotIn("code", _fields())

    def test_header_fields_types(self):
        fields = _fields()
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                expected = (fieldtype,) if isinstance(fieldtype, str) else fieldtype
                self.assertIn(fields[fieldname].fieldtype, expected)
        for fieldname, length in LENGTHS.items():
            with self.subTest(length=fieldname):
                self.assertEqual(int(fields[fieldname].length), length)
        self.assertEqual(int(fields["exchange_rate"].precision), 4)
        self.assertEqual(int(fields["document_amount"].precision or 2), 2)
        self.assertEqual(int(fields["interest_amount"].precision or 2), 2)
        self.assertTrue(fields["statement_line"].read_only, "the service link is read-only")
        self.assertEqual({n for n, f in fields.items() if f.fieldtype == "Table"}, {"payment_details", "taxes"})
        self.assertEqual(fields["payment_details"].fieldname, "payment_details")

    def test_deletion_mark_field(self):
        field = _fields()["deletion_mark"]
        self.assertEqual(field.fieldtype, "Check")
        self.assertFalse(int(field.default or 0))
        doc = make_bank_payment()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark") or 0), 0)

    def test_mandatory_flags(self):
        fields = _fields()
        for fieldname in HEADER_TYPES:
            with self.subTest(fieldname=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in REQUIRED)

    def test_operation_kind_options(self):
        from beeone_app.money.enums import BANK_PAYMENT_KIND

        field = _fields()["operation_kind"]
        # the set of the docs; the form keeps «Комісія банку, інше» last (docs list other_settlements after it)
        self.assertEqual(sorted(v for v, _ in BANK_PAYMENT_KIND), sorted(KINDS))
        # a mandatory Select has no blank first option: the first value would be put into an empty field
        self.assertEqual(field.options.split("\n"), [v for v, _ in BANK_PAYMENT_KIND])
        self.assertEqual(len(KINDS), 9)

    def test_currency_deal_kind_options(self):
        from beeone_app.money.enums import CURRENCY_DEAL_KIND

        field = _fields()["currency_deal_kind"]
        self.assertEqual([v for v, _ in CURRENCY_DEAL_KIND], DEAL_KINDS)
        # an optional Select starts with a blank option so that an empty field stays empty
        options = field.options.split("\n")
        self.assertEqual(options[0], "")
        self.assertEqual([v for v in options if v], DEAL_KINDS)

    def test_link_targets(self):
        fields = _fields()
        for fieldname, target in HEADER_LINKS.items():
            with self.subTest(fieldname=fieldname):
                self.assertEqual(fields[fieldname].options, target)

    def test_conditional_mandatory(self):
        fields = _fields()
        for fieldname, kinds in CONDITIONAL.items():
            self.assertFalse(fields[fieldname].reqd, f"{fieldname}: a conditional field has no static reqd")
            for kind in KINDS:
                with self.subTest(field=fieldname, kind=kind):
                    self.assertEqual(
                        _condition(fields[fieldname].mandatory_depends_on, operation_kind=kind, interest_amount=0),
                        kind in kinds,
                    )
        for fieldname in INTEREST_CONDITIONAL:
            self.assertFalse(fields[fieldname].reqd)
            expression = fields[fieldname].mandatory_depends_on
            for kind, interest, expected in (
                ("other", 0, True),
                ("loan_repayment", 15.5, True),
                ("loan_repayment", 0, False),
                ("supplier_payment", 0, False),
                ("tax_payment", 0, False),
            ):
                with self.subTest(field=fieldname, kind=kind, interest=interest):
                    self.assertEqual(
                        _condition(expression, operation_kind=kind, interest_amount=interest), expected
                    )
        for fieldname in NEVER_MANDATORY:
            with self.subTest(never=fieldname):
                self.assertFalse(fields[fieldname].reqd)
                self.assertFalse(fields[fieldname].mandatory_depends_on)

    def test_payment_order_and_payroll_sheet(self):
        """Added by GRO-161 / GRO-162 (docs/гроші/списання-з-рахунку.md)."""
        fields = _fields()
        for fieldname, target in (("payment_order", "Payment Order"), ("payroll_sheet", "Payroll Statement")):
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].fieldtype, "Link")
                self.assertEqual(fields[fieldname].options, target)

    def test_required_header_enforced_on_save(self):
        template = make_bank_payment()
        # positive control: the copy of the template is valid
        _clean_copy(template).insert(ignore_permissions=True)
        for omitted in ("organization", "bank_account", "cash_flow_item"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        # the date has its own check on save, before the framework mandatory check
        doc = _clean_copy(template)
        doc.posting_date = None
        with self.assertRaisesRegex(frappe.ValidationError, "Не заповнено поле „Дата“"):
            doc.insert(ignore_permissions=True)

    def test_every_kind_is_saved_with_its_fields(self):
        """Each kind of operation is stored with the fields that belong to it; optional Selects stay empty."""
        from beeone_app.tests.factories.company import enable_options, make_bank_account, make_cash_box, make_currency
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.ledger import make_tax_kind
        from beeone_app.tests.factories.money import make_loan

        # «Виплата зарплати» and «Купівля або продаж валюти» are available only with their options (GRO-160)
        enable_options("use_payroll", "use_multi_currency")
        template = make_bank_payment()
        org = template.organization
        supplier = make_counterparty(is_supplier=1).name
        contract = _contract(org, supplier).name
        # «Кредит (позика)» is required for the repayment (GRO-335); the loan gives the creditor and the contract
        creditor = make_counterparty(is_other_party=1).name  # the creditor of a loan is marked «Інше»
        loan_contract = _contract(org, creditor, kind="other").name
        loan = make_loan(lender=creditor, contract=loan_contract).name
        box = make_cash_box(organization=org).name
        # «Рахунок у валюті має бути у валюті, відмінній від валюти списання»
        account = make_bank_account(owner=org, currency=make_currency().name).name
        tax = make_tax_kind().name
        # «Відомість»: an approved statement of the organization paid by card with a balance to pay (GRO-162)
        sheet = _card_sheet(org, template.bank_account, template.document_amount)
        cases = {
            "supplier_payment": {"counterparty": supplier},
            "customer_refund": {"counterparty": supplier},
            "tax_payment": {},
            "payroll": {"payroll_sheet": sheet},
            "cash_withdrawal": {"cash_box": box},
            "currency_exchange": {"currency_deal_kind": "sell", "currency_account": account},
            "loan_repayment": {"loan": loan, "counterparty": creditor, "loan_contract": loan_contract, "interest_amount": 12.5},
            "other": {"payment_purpose": "Комісія банку"},
        }
        for kind, values in cases.items():
            with self.subTest(kind=kind):
                doc = _variant(template, operation_kind=kind, **values)
                if kind in ("supplier_payment", "customer_refund"):
                    doc.append("payment_details", _detail_row(contract))
                if kind == "tax_payment":
                    doc.append(
                        "taxes", {"tax": tax, "charge_kind": "single_tax", "tax_period": "2026-03-01", "amount": 100}
                    )
                doc.insert(ignore_permissions=True)
                stored = frappe.get_doc(DOCTYPE, doc.name)
                self.assertEqual(stored.operation_kind, kind)
                for fieldname, value in values.items():
                    self.assertEqual(str(stored.get(fieldname) or ""), str(value))
                if kind != "currency_exchange":
                    self.assertFalse(stored.currency_deal_kind, "an empty optional Select stays empty")
                self.assertEqual(len(stored.payment_details), 1 if kind in ("supplier_payment", "customer_refund") else 0)
                self.assertEqual(len(stored.taxes), 1 if kind == "tax_payment" else 0)

    # ------------------------------------------------------------------ payment details

    def test_payment_details_columns(self):
        field = _fields()["payment_details"]
        self.assertEqual(field.fieldtype, "Table")
        self.assertEqual(field.options, DETAIL)
        columns = _columns(DETAIL)
        self.assertEqual(columns, DETAIL_COLUMNS)
        # GRO-163: «Заявка» (docs/гроші/видаток-з-каси.md)
        request = _fields(DETAIL)["payment_request"]
        self.assertEqual((request.fieldtype, request.options, bool(request.reqd)), ("Link", "Payment Request", False))

    def test_payment_details_column_types(self):
        fields = _fields(DETAIL)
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

    def test_settlement_type_options(self):
        from beeone_app.settlements.enums import SettlementType

        field = _fields(DETAIL)["settlement_type"]
        self.assertEqual(field.fieldtype, "Select")
        self.assertEqual(list(SettlementType.OPTIONS), ["debt", "advance"])
        self.assertEqual(field.options.split("\n"), ["debt", "advance"])

    def test_detail_rows_are_stored_in_order(self):
        template = make_bank_payment()
        contract = _contract(template.organization).name
        doc = _variant(template, operation_kind="supplier_payment", counterparty=frappe.db.get_value(
            "Counterparty Contract", contract, "counterparty"))
        doc.append("payment_details", _detail_row(contract, 60))
        doc.append("payment_details", _detail_row(contract, 40, settlement_type="advance"))
        doc.insert(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, doc.name).payment_details
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual([float(r.payment_amount) for r in stored], [60.0, 40.0])
        # А3: the debt part is min(payment, the debt to the supplier by the contract); without a debt all is an advance
        self.assertEqual([r.settlement_type for r in stored], ["advance", "advance"])
        self.assertEqual(stored[1].contract, contract)

    def test_detail_row_required_columns_enforced(self):
        template = make_bank_payment()
        contract = _contract(template.organization).name
        counterparty = frappe.db.get_value("Counterparty Contract", contract, "counterparty")
        # the columns with a default (settlement_type, rate, multiplicity) are filled by the framework: not omitted
        doc = _variant(template, operation_kind="supplier_payment", counterparty=counterparty)
        doc.append("payment_details", dict(_detail_row(contract), contract=None))
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)
        # the amounts have the checks of the docs (docs/гроші/списання-з-рахунку.md, ТЧ «Розшифровка платежу»)
        for omitted, message in (
            ("settlement_amount", "Сума розрахунків у рядку 1 має бути більшою за нуль"),
            ("payment_amount", "Сума платежу в рядку 1 має бути більшою за нуль"),
        ):
            with self.subTest(omitted=omitted):
                doc = _variant(template, operation_kind="supplier_payment", counterparty=counterparty)
                doc.append("payment_details", dict(_detail_row(contract), **{omitted: None}))
                with self.assertRaisesRegex(frappe.ValidationError, message):
                    doc.insert(ignore_permissions=True)
        # «ПДВ» is computed (А5): an empty value is filled on save
        doc = _variant(template, operation_kind="supplier_payment", counterparty=counterparty)
        doc.append("payment_details", dict(_detail_row(contract), vat_amount=None))
        doc.insert(ignore_permissions=True)
        self.assertIsNotNone(frappe.db.get_value(DETAIL, {"parent": doc.name}, "vat_amount"))
        # the other columns are optional at this level
        doc = _variant(template, operation_kind="supplier_payment", counterparty=counterparty)
        doc.append("payment_details", _detail_row(contract))
        doc.insert(ignore_permissions=True)

    # ------------------------------------------------------------------ taxes

    def test_taxes_columns(self):
        field = _fields()["taxes"]
        self.assertEqual((field.fieldtype, field.options), ("Table", TAX_ROW))
        self.assertEqual(_columns(TAX_ROW), TAX_COLUMNS)
        fields = _fields(TAX_ROW)
        for fieldname in TAX_COLUMNS:
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].reqd)
        self.assertEqual((fields["tax"].fieldtype, fields["tax"].options), ("Link", "Tax Kind"))
        self.assertEqual(fields["tax_period"].fieldtype, "Date")
        self.assertEqual(fields["amount"].fieldtype, "Currency")
        self.assertEqual(fields["charge_kind"].fieldtype, "Select")
        self.assertEqual(fields["charge_kind"].options.split("\n"), CHARGE_KINDS)

    def test_tax_rows_required_and_stored(self):
        from beeone_app.tests.factories.ledger import make_tax_kind

        template = make_bank_payment()
        tax = make_tax_kind().name
        row = {"tax": tax, "charge_kind": "ssc_self", "tax_period": "2026-02-01", "amount": 50}
        # the checks of the columns of «Податки» (docs/гроші/списання-з-рахунку.md, ТЧ Податки)
        for omitted, message in (
            ("tax", "У рядку 1 не вказано податок"),
            ("charge_kind", "У рядку 1 не вказано вид розрахунку з бюджетом"),
            ("amount", "Сума в рядку 1 має бути більшою за нуль"),
        ):
            with self.subTest(omitted=omitted):
                doc = _variant(template, operation_kind="tax_payment")
                doc.append("taxes", dict(row, **{omitted: None}))
                with self.assertRaisesRegex(frappe.ValidationError, message):
                    doc.insert(ignore_permissions=True)
        # «Період» is filled with the first day of the previous month of the document date (15.03.2026)
        doc = _variant(template, operation_kind="tax_payment")
        doc.append("taxes", dict(row, tax_period=None))
        doc.insert(ignore_permissions=True)
        self.assertEqual(str(frappe.get_doc(DOCTYPE, doc.name).taxes[0].tax_period), "2026-02-01")
        doc = _variant(template, operation_kind="tax_payment")
        doc.append("taxes", row)
        doc.append("taxes", dict(row, charge_kind="vat", amount=70))
        doc.insert(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, doc.name).taxes
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual([r.charge_kind for r in stored], ["ssc_self", "vat"])
        self.assertEqual([float(r.amount) for r in stored], [50.0, 70.0])
        self.assertEqual(stored[0].tax, tax)
        self.assertEqual(str(stored[0].tax_period), "2026-02-01")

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

    def test_numbering_per_organization_and_year(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        other = make_organization().name
        self._rule(organization, "СР")
        self._rule(other, "СБ")
        first = make_bank_payment(organization=organization)
        second = make_bank_payment(organization=organization)
        self.assertEqual(first.name, "СР-00000001-26")
        self.assertEqual(second.name, "СР-00000002-26")
        self.assertLessEqual(len(first.name), 20)
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "СР-00000003-26")
        # the counter of another organization is its own
        self.assertEqual(make_bank_payment(organization=other).name, "СБ-00000001-26")
        # a new year restarts the counter
        next_year = make_bank_payment(organization=organization, posting_date="2027-01-31")
        self.assertEqual(next_year.name, "СР-00000001-27")
        self.assertTrue(frappe.db.exists(DOCTYPE, next_year.name))

    def test_insert_minimal_doc_via_factory(self):
        first = make_bank_payment()
        second = make_bank_payment()
        for doc in (first, second):
            with self.subTest(name=doc.name):
                self.assertEqual(int(doc.docstatus), 0)
                self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
                self.assertLessEqual(len(doc.name), 20)
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertNotEqual(first.name, second.name)

    # ------------------------------------------------------------------ platform

    def test_in_posted_editable(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        from beeone_app.core.platform import get_posted_editable

        self.assertIn(DOCTYPE, get_posted_editable())
        for earlier in ("Cash Payment", "Cash Receipt", "Customer Order"):
            self.assertIn(earlier, get_posted_editable(), "the earlier registrations stay")

    def test_desk_entry(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["money"]))
        for earlier in ("Cash Flow Item", "Cash Payment", "Bank Statement Line"):
            self.assertIn(earlier, desk_names(platform.DESK["money"]), "the earlier registrations stay")
        from beeone_app.core.desk import get_desk_sections

        with self.as_user([ACCOUNTANT]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertIn(DOCTYPE, [i.get("doctype") for i in items])
        with self.as_user([STOREKEEPER]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertNotIn(DOCTYPE, [i.get("doctype") for i in items])

    # ------------------------------------------------------------------ permissions

    def test_permission_rows(self):
        rows = {perm.role: perm for perm in _meta().permissions if not int(perm.permlevel or 0)}
        for role in (ACCOUNTANT, HEAD, BUYER):
            with self.subTest(role=role):
                self.assertIn(role, rows)
        for role in (ACCOUNTANT, HEAD):
            for ptype in ("read", "create", "write", "submit", "cancel", "delete"):
                with self.subTest(role=role, ptype=ptype):
                    self.assertTrue(rows[role].get(ptype))
        self.assertTrue(rows[BUYER].get("read"))
        for ptype in ("create", "write", "submit", "cancel", "delete"):
            with self.subTest(buyer=ptype):
                self.assertFalse(rows[BUYER].get(ptype))
        self.assertNotIn(STOREKEEPER, rows)

    def test_permissions_accountant(self):
        # data of the factories is created before the role is switched
        template = make_bank_payment()
        _fund(template)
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

    def test_permissions_head(self):
        foreign = make_bank_payment()
        with self.as_user([HEAD]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "head edit"
            doc.save()
            doc.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 1)

    def test_permissions_buyer_reads_only(self):
        template = make_bank_payment()
        other = make_bank_payment()
        with self.as_user([BUYER]):
            self.assertIn(other.name, frappe.get_list(DOCTYPE, pluck="name"))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=other.name))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(buyer=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, other.name)
            doc.comment = "buyer edit"
            with self.assertRaises(frappe.PermissionError):
                doc.save()
            with self.assertRaises(frappe.PermissionError):
                doc.submit()

    def test_permissions_unrelated_roles_have_no_access(self):
        template = make_bank_payment()
        other = make_bank_payment()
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
        doc_a = make_bank_payment(organization=org_a)
        doc_b = make_bank_payment(organization=org_b)
        with _session_user([ACCOUNTANT], user_permissions=[("Organization", org_a)]) as user:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(doc_a.name, names)
            self.assertNotIn(doc_b.name, names)
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc_a.name, user=user))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")

    def test_owner_auto(self):
        template = make_bank_payment()
        with self.as_user([ACCOUNTANT]):
            doc = _clean_copy(template)
            doc.owner = "Administrator"
            doc.insert()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "owner"), frappe.session.user)

    # ------------------------------------------------------------------ factory

    def test_factory_make_bank_payment(self):
        doc = make_bank_payment()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.operation_kind, "other")
        self.assertEqual(int(doc.docstatus), 0)
        self.assertEqual(str(doc.posting_date), "2026-03-15")
        self.assertTrue(doc.posting_time)
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        account = frappe.db.get_value("Bank Account", doc.bank_account, ["owner", "currency"], as_dict=True)
        self.assertEqual(account.owner, doc.organization)
        self.assertEqual(doc.currency, account.currency)
        self.assertEqual(doc.currency, "UAH")
        self.assertEqual((float(doc.exchange_rate), int(doc.exchange_multiplicity)), (1.0, 1))
        self.assertEqual(frappe.db.get_value("Cash Flow Item", doc.cash_flow_item, "direction"), "payment")
        self.assertGreater(float(doc.document_amount), 0)
        for fieldname in REQUIRED:
            with self.subTest(required=fieldname):
                self.assertTrue(doc.get(fieldname) not in (None, ""))
        # the kind «other» needs its fields
        self.assertTrue(doc.income_expense_item and doc.business_line and doc.payment_purpose)
        # every call creates a new organization unless one is given
        self.assertNotEqual(make_bank_payment().organization, doc.organization)

    def test_factory_accepts_overrides(self):
        first = make_bank_payment()
        doc = make_bank_payment(
            organization=first.organization, comment="override", payment_purpose="Інше призначення",
            posting_date="2026-05-05", document_amount=250,
        )
        self.assertEqual(doc.organization, first.organization)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "override")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "payment_purpose"), "Інше призначення")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, doc.name, "posting_date")), "2026-05-05")
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "document_amount")), 250.0)

    # ------------------------------------------------------------------ translations

    def test_translations(self):
        path = APP / "money" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertIn("Cash Flow Item", rows, "existing rows must stay")
        for key, expected in ((DOCTYPE, "Списання з рахунку"), (DETAIL, "Розшифровка платежу"), (TAX_ROW, "Податки")):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                # Frappe applies only plain rows or DocType contexts; a module tag in the third column is never looked up (0ab259d4)
                self.assertEqual(rows[key][1], expected)
                self.assertEqual(rows[key][2:], [])
                self.assertEqual(frappe._(key, lang="uk", context="money"), expected)
        # every label resolves in the context of the module money: a row without context or a row of money
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 2 and row[1].strip() and (len(row) == 2 or row[2] == "money"):
                        known.add(row[0])
        labels = {}
        for doctype in (DOCTYPE, DETAIL, TAX_ROW):
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype != "Column Break":
                    labels[(doctype, field.fieldname)] = field.label
                    with self.subTest(label=field.label):
                        self.assertIn(field.label, known)
        for (doctype, fieldname), expected in (
            ((DOCTYPE, "document_amount"), "Сума документа"),
            ((DOCTYPE, "payment_details"), "Розшифровка платежу"),
            ((DOCTYPE, "taxes"), "Податки"),
            ((DOCTYPE, "payment_purpose"), "Призначення платежу"),
            ((TAX_ROW, "charge_kind"), "Вид розрахунку з бюджетом"),
            ((DETAIL, "payment_amount"), "Сума платежу"),
            ((DETAIL, "settlement_amount"), "Сума розрахунків"),
        ):
            with self.subTest(expected=fieldname):
                self.assertEqual(frappe._(labels[(doctype, fieldname)], lang="uk", context="money"), expected)
