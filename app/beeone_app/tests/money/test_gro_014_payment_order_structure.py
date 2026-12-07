# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""GRO-014: Payment Order (Платіжне доручення, ПД) and its tables «Розшифровка платежу» and «Податки» — structure.

Source of truth: docs/гроші/платіжне-доручення.md (sections: Види операцій, Нумерація і дата, Поля шапки, Табличні
частини, Підсумки документа, Права), docs/компанія/нумерація.md, docs/звітність/перерахування.md. Where the task text
differs from the docs, the tests follow the docs (the differences are listed in the handoff):
- numbering is the platform one (``numbering``, as in Bank Payment), not a ``naming_series`` ПД-.YYYY.-.#####: the name
  carries the two-digit year, ПД-26-00000001;
- the taxes table links to «Податки і збори» whose identifier is ``Tax Kind`` (not ``Tax``);
- ``payment_purpose`` is «Рядок(420)»: Data with length 420 (the length check is behaviour, GRO-205);
- the conditional mandatory fields (docs column «Обов'язкове»: ``counterparty``, ``loan_contract``) are expressed by
  ``mandatory_depends_on`` and have no static ``reqd``; ``vat_rate`` is mandatory only for a VAT payer, so no ``reqd``;
- ``idx`` is the framework column of a child table (not a stored field of the meta).

Not covered (behaviour belongs to GRO-200…GRO-211): defaults, filling, checks, states, the basis, print forms, list.
The fields ``payroll_sheet`` and ``bank_payment`` are tested as absent (added by GRO-203 and GRO-208).
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Payment Order"
DETAIL = "Payment Order Detail"
TAX_ROW = "Payment Order Tax"
APP = Path(__file__).resolve().parents[2]
CONTROLLER = "beeone_app.money.doctype.payment_order.payment_order"
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")

ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
BUYER = "Закупівельник"
STOREKEEPER = "Комірник"

KINDS = ["supplier_payment", "customer_refund", "tax_payment", "payroll", "loan_repayment", "other"]
STATES = ["prepared", "sent", "paid", "rejected"]
CHARGE_KINDS = ["single_tax", "pit", "military_levy", "ssc_self", "income_tax", "vat"]
BASIS_TYPES = {
    "Supplier Invoice for Payment", "Purchase Receipt", "Supplier Order", "Payment Request",
    "Sales Invoice for Payment",
}

HEADER_TYPES = {
    "posting_date": "Date",
    "operation_kind": "Select",
    "organization": "Link",
    "bank_account": "Link",
    "currency": "Link",
    "counterparty": "Link",
    "counterparty_bank_account": "Link",
    "loan_contract": "Link",
    "cash_flow_item": "Link",
    "document_amount": "Currency",
    "payment_purpose": "Data",
    "payment_priority": "Select",
    "payment_date": "Date",
    "order_state": "Select",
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
    "loan_contract": "Counterparty Contract",
    "cash_flow_item": "Cash Flow Item",
    "payment_details": DETAIL,
    "taxes": TAX_ROW,
}
REQUIRED = {
    "posting_date", "operation_kind", "organization", "bank_account", "currency", "counterparty_bank_account",
    "cash_flow_item", "document_amount", "payment_purpose", "payment_priority", "order_state",
}
CONDITIONAL = {
    "counterparty": {"supplier_payment", "customer_refund", "tax_payment", "payroll", "loan_repayment"},
    "loan_contract": {"loan_repayment"},
}

DETAIL_COLUMNS = {"contract", "basis_document_type", "basis_document", "payment_amount", "vat_rate", "vat_amount"}
DETAIL_REQUIRED = {"contract", "payment_amount", "vat_amount"}
TAX_COLUMNS = {"tax", "charge_kind", "tax_period", "amount"}


def _meta(doctype=DOCTYPE):
    return frappe.get_meta(doctype)


def _fields(doctype=DOCTYPE):
    return {f.fieldname: f for f in _meta(doctype).fields if f.fieldname}


def _columns(doctype):
    return {f.fieldname for f in _meta(doctype).fields if f.fieldtype not in LAYOUT}


def _clean_copy(source):
    return frappe.copy_doc(source, ignore_no_copy=False)


def _condition(expression, **doc):
    if not expression:
        return False
    assert str(expression).startswith("eval:"), f"not an eval expression: {expression}"
    python = str(expression)[5:].replace("===", "==").replace("!==", "!=").replace("&&", " and ").replace("||", " or ")
    return bool(frappe.safe_eval(python, None, {"doc": frappe._dict(doc)}))


def make_payment_order(**values):
    try:
        from beeone_app.tests.factories.money import make_payment_order as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_payment_order is missing") from exc
    return factory(**values)


def _contract(organization, counterparty=None, kind="with_supplier"):
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

    counterparty = counterparty or make_counterparty(is_supplier=1).name
    return make_counterparty_contract(counterparty=counterparty, organization=organization, contract_kind=kind)


@contextmanager
def _session_user(roles, user_permissions=()):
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


def _variant(template, **changes):
    doc = _clean_copy(template)
    doc.set("payment_details", [])
    doc.set("taxes", [])
    for key, value in changes.items():
        doc.set(key, value)
    return doc


class TestGro014PaymentOrderStructure(BeeOneTestCase):
    """Structure contract for the Payment Order document (GRO-014)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")

    def test_doctype_exists_not_submittable(self):
        meta = _meta()
        self.assertEqual(meta.module, "Money")
        self.assertEqual(int(meta.is_submittable or 0), 0)
        self.assertFalse(meta.istable)
        self.assertEqual(meta.autoname, "numbering")
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.PaymentOrder, BeeOneDocument))
        for child, path in (
            (DETAIL, "beeone_app.money.doctype.payment_order_detail.payment_order_detail"),
            (TAX_ROW, "beeone_app.money.doctype.payment_order_tax.payment_order_tax"),
        ):
            with self.subTest(child=child):
                self.assertEqual(frappe.db.get_value("DocType", child, "istable"), 1)
                self.assertEqual(frappe.db.get_value("DocType", child, "module"), "Money")
                importlib.import_module(path)
        field = _fields()["deletion_mark"]
        self.assertEqual(field.fieldtype, "Check")
        self.assertFalse(int(field.default or 0))
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, make_payment_order().name, "deletion_mark") or 0), 0)

    def test_header_fields_types(self):
        fields = _fields()
        for fieldname, fieldtype in HEADER_TYPES.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                expected = (fieldtype,) if isinstance(fieldtype, str) else fieldtype
                self.assertIn(fields[fieldname].fieldtype, expected)
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in REQUIRED)
        self.assertEqual(int(fields["document_amount"].precision or 2), 2)
        self.assertEqual(int(fields["payment_purpose"].length), 420)
        self.assertEqual(fields["payment_priority"].options.split("\n"), ["1", "2", "3", "4", "5", "6"])
        self.assertEqual({n for n, f in fields.items() if f.fieldtype == "Table"}, {"payment_details", "taxes"})

    def test_operation_kind_options(self):
        from beeone_app.money.enums import PAYMENT_ORDER_KIND

        field = _fields()["operation_kind"]
        self.assertEqual([v for v, _ in PAYMENT_ORDER_KIND], KINDS)
        # a mandatory Select has no blank first option
        self.assertEqual(field.options.split("\n"), KINDS)
        for absent in ("cash_withdrawal", "currency_exchange"):
            self.assertNotIn(absent, field.options.split("\n"))

    def test_order_state_options(self):
        from beeone_app.money.enums import PAYMENT_ORDER_STATE

        field = _fields()["order_state"]
        self.assertEqual([v for v, _ in PAYMENT_ORDER_STATE], STATES)
        self.assertEqual(field.options.split("\n"), STATES)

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
                    self.assertEqual(_condition(fields[fieldname].mandatory_depends_on, operation_kind=kind), kind in kinds)
        for fieldname in ("payment_date", "comment"):
            self.assertFalse(fields[fieldname].reqd)
            self.assertFalse(fields[fieldname].mandatory_depends_on)

    def test_payment_details_columns(self):
        field = _fields()["payment_details"]
        self.assertEqual((field.fieldtype, field.options), ("Table", DETAIL))
        self.assertEqual(_columns(DETAIL), DETAIL_COLUMNS)
        fields = _fields(DETAIL)
        for fieldname in DETAIL_COLUMNS:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in DETAIL_REQUIRED)
        self.assertEqual((fields["contract"].fieldtype, fields["contract"].options), ("Link", "Counterparty Contract"))
        self.assertEqual(fields["basis_document"].fieldtype, "Dynamic Link")
        self.assertEqual(fields["basis_document"].options, "basis_document_type")
        self.assertEqual(fields["basis_document_type"].fieldtype, "Select")
        self.assertEqual({v for v in (fields["basis_document_type"].options or "").split("\n") if v}, BASIS_TYPES)
        self.assertEqual((fields["vat_rate"].fieldtype, fields["vat_rate"].options), ("Link", "VAT Rate"))
        for fieldname in ("payment_amount", "vat_amount"):
            self.assertEqual(fields[fieldname].fieldtype, "Currency")

    def test_detail_rows_stored_and_required_enforced(self):
        template = make_payment_order()
        contract = _contract(template.organization).name
        counterparty = frappe.db.get_value("Counterparty Contract", contract, "counterparty")
        from beeone_app.tests.factories.company import make_bank_account

        row = {"contract": contract, "payment_amount": 60, "vat_amount": 10}
        # the receiver's account belongs to the counterparty; Σ rows = the document amount (docs, «Перевірки при записі»)
        recipient = make_bank_account(owner=counterparty, owner_type="counterparty").name
        doc = _variant(template, operation_kind="supplier_payment", counterparty=counterparty,
                       counterparty_bank_account=recipient, document_amount=100)
        doc.append("payment_details", row)
        doc.append("payment_details", dict(row, payment_amount=40, vat_amount=0))
        doc.insert(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, doc.name).payment_details
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual([float(r.payment_amount) for r in stored], [60.0, 40.0])
        self.assertEqual(stored[0].contract, contract)
        # the checks of the columns (docs/гроші/платіжне-доручення.md, ТЧ «Розшифровка платежу»)
        for omitted, message in (
            ("contract", "У рядку 1 не вибрано договір"),
            ("payment_amount", "Сума платежу в рядку 1 має бути більшою за нуль"),
        ):
            with self.subTest(omitted=omitted):
                bad = _variant(template, operation_kind="supplier_payment", counterparty=counterparty,
                               counterparty_bank_account=recipient, document_amount=60)
                bad.append("payment_details", dict(row, **{omitted: None}))
                with self.assertRaisesRegex(frappe.ValidationError, message):
                    bad.insert(ignore_permissions=True)
        # «ПДВ» is computed (А5 ПКО): an empty value is filled on save
        computed = _variant(template, operation_kind="supplier_payment", counterparty=counterparty,
                            counterparty_bank_account=recipient, document_amount=60)
        computed.append("payment_details", dict(row, vat_amount=None))
        computed.insert(ignore_permissions=True)
        self.assertIsNotNone(frappe.db.get_value(DETAIL, {"parent": computed.name}, "vat_amount"))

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

        template = make_payment_order()
        tax = make_tax_kind().name
        row = {"tax": tax, "charge_kind": "ssc_self", "tax_period": "2026-02-01", "amount": 50}
        # «Сплата податків»: the document amount is Σ «Сума» of the taxes (docs/гроші/платіжне-доручення.md)
        for omitted in ("tax", "tax_period"):
            with self.subTest(omitted=omitted):
                doc = _variant(template, operation_kind="tax_payment", document_amount=50)
                doc.append("taxes", dict(row, **{omitted: None}))
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        # an empty «Сума» of the row breaks «Σ = сума»
        doc = _variant(template, operation_kind="tax_payment", document_amount=50)
        doc.append("taxes", dict(row, amount=None))
        with self.assertRaisesRegex(frappe.ValidationError, "Сума документа не дорівнює сумі розшифровки платежу"):
            doc.insert(ignore_permissions=True)
        doc = _variant(template, operation_kind="tax_payment", document_amount=120)
        doc.append("taxes", row)
        doc.append("taxes", dict(row, charge_kind="vat", amount=70))
        doc.insert(ignore_permissions=True)
        stored = frappe.get_doc(DOCTYPE, doc.name).taxes
        self.assertEqual([r.idx for r in stored], [1, 2])
        self.assertEqual([r.charge_kind for r in stored], ["ssc_self", "vat"])
        self.assertEqual([float(r.amount) for r in stored], [50.0, 70.0])
        self.assertEqual(stored[0].tax, tax)

    def test_payroll_sheet_and_bank_payment(self):
        """Added by GRO-203 / GRO-208 (docs/гроші/платіжне-доручення.md): «Відомість» for the kind payroll and the
        service link «Списання з рахунку»."""
        fields = _fields()
        sheet = fields["payroll_sheet"]
        self.assertEqual((sheet.fieldtype, sheet.options), ("Link", "Payroll Statement"))
        self.assertEqual(sheet.mandatory_depends_on, "eval:doc.operation_kind==='payroll'")
        payment = fields["bank_payment"]
        self.assertEqual((payment.fieldtype, payment.options), ("Link", "Bank Payment"))
        self.assertFalse(payment.reqd)
        self.assertTrue(payment.read_only, "a service field")

    def test_required_header_enforced_on_save(self):
        template = make_payment_order()
        _clean_copy(template).insert(ignore_permissions=True)
        for omitted in ("organization", "bank_account", "cash_flow_item", "counterparty_bank_account", "payment_purpose"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        # the date has its own check of the header on save
        doc = _clean_copy(template)
        doc.posting_date = None
        with self.assertRaisesRegex(frappe.ValidationError, "Не заповнено поле „Дата“"):
            doc.insert(ignore_permissions=True)

    def test_insert_via_factory(self):
        first = make_payment_order()
        second = make_payment_order()
        for doc in (first, second):
            with self.subTest(name=doc.name):
                self.assertEqual(int(doc.docstatus), 0)
                self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
                self.assertLessEqual(len(doc.name), 20)
                self.assertEqual(doc.order_state, "prepared")
                self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "order_state"), "prepared")
        self.assertNotEqual(first.name, second.name)
        self.assertEqual(first.operation_kind, "other")
        self.assertEqual(first.currency, "UAH")
        self.assertEqual(frappe.db.get_value("Cash Flow Item", first.cash_flow_item, "direction"), "payment")
        self.assertEqual(float(first.document_amount), 100.0)
        self.assertEqual(first.payment_purpose, "Тест")

    def test_numbering_per_organization_and_year(self):
        from beeone_app.tests.factories.company import make_numbering_setting, make_organization

        organization = make_organization().name
        other = make_organization().name
        for scope, prefix in ((organization, "ПД"), (other, "ПО")):
            make_numbering_setting(
                ref_doctype=DOCTYPE, scope=scope, scope_field="organization", date_field="posting_date",
                prefix=prefix, digits=8, scope_chars=0, reset="yearly",
            )
        first = make_payment_order(organization=organization)
        second = make_payment_order(organization=organization)
        self.assertEqual(first.name, "ПД-00000001-26")
        self.assertEqual(second.name, "ПД-00000002-26")
        self.assertLessEqual(len(first.name), 20)
        self.assertEqual(make_payment_order(organization=other).name, "ПО-00000001-26")
        self.assertEqual(make_payment_order(organization=organization, posting_date="2027-01-31").name, "ПД-00000001-27")

    def test_not_in_posted_editable(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertNotIn(DOCTYPE, platform.POSTED_EDITABLE)
        from beeone_app.core.platform import get_posted_editable

        self.assertNotIn(DOCTYPE, get_posted_editable())
        for earlier in ("Cash Payment", "Cash Receipt", "Bank Payment"):
            self.assertIn(earlier, get_posted_editable(), "the earlier registrations stay")

    def test_desk_entry(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["money"]))
        for earlier in ("Cash Flow Item", "Cash Payment", "Bank Payment"):
            self.assertIn(earlier, desk_names(platform.DESK["money"]), "the earlier registrations stay")
        from beeone_app.core.desk import get_desk_sections

        with self.as_user([ACCOUNTANT]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertIn(DOCTYPE, [i.get("doctype") for i in items])
        with self.as_user([STOREKEEPER]):
            items = get_desk_sections(user=frappe.session.user).get("money", [])
        self.assertNotIn(DOCTYPE, [i.get("doctype") for i in items])

    def test_roles_permissions(self):
        template = make_payment_order()
        other = make_payment_order()
        # accountant and head: read, create, change, delete
        for role in (ACCOUNTANT, HEAD):
            with self.subTest(role=role), self.as_user([role]):
                own = _clean_copy(template)
                own.insert()
                own.comment = f"edited by {role}"
                own.save()
                self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "comment"), f"edited by {role}")
                self.assertIn(other.name, frappe.get_list(DOCTYPE, pluck="name"))
                for ptype in ("read", "create", "write", "delete"):
                    self.assertTrue(frappe.has_permission(DOCTYPE, ptype), f"{role}: {ptype}")
                frappe.delete_doc(DOCTYPE, own.name)
                self.assertFalse(frappe.db.exists(DOCTYPE, own.name))
        # buyer: read and create, no delete
        with self.as_user([BUYER]):
            self.assertIn(other.name, frappe.get_list(DOCTYPE, pluck="name"))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=other.name))
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            created = _clean_copy(template)
            created.insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, created.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "delete"))
            with self.assertRaises(frappe.PermissionError):
                frappe.delete_doc(DOCTYPE, other.name)
        # without a role: no access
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
        doc_a = make_payment_order(organization=org_a)
        doc_b = make_payment_order(organization=org_b)
        with _session_user([ACCOUNTANT], user_permissions=[("Organization", org_a)]) as user:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(doc_a.name, names)
            self.assertNotIn(doc_b.name, names)
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc_a.name, user=user))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b.name, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")

    def test_translations(self):
        path = APP / "money" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertIn("Cash Flow Item", rows, "existing rows must stay")
        for key, expected in ((DOCTYPE, "Платіжне доручення"), (DETAIL, "Розшифровка платежу"), (TAX_ROW, "Податки")):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                # Frappe applies only plain rows or DocType contexts; a module tag in the third column is never looked up (0ab259d4)
                self.assertEqual(rows[key][1], expected)
                self.assertEqual(rows[key][2:], [])
                self.assertEqual(frappe._(key, lang="uk", context="money"), expected)
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 2 and row[1].strip() and (len(row) == 2 or row[2] == "money"):
                        known.add(row[0])
        for doctype in (DOCTYPE, DETAIL, TAX_ROW):
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype != "Column Break":
                    with self.subTest(label=field.label):
                        self.assertIn(field.label, known)
