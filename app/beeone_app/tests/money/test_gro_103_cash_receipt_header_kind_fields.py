# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-103: Cash Receipt (Надходження в касу) — header fields that depend on the operation kind: counterparty,
advance holder, bank account, cash flow item, income/expense item, business line, document amount, accepted from,
basis, attachment, cashier, comment; the totals of the document.

Source of truth: docs/гроші/надходження-в-касу.md («Підсумки документа»; «Поведінка полів › Шапка»: Контрагент,
Підзвітна особа, Банківський рахунок, Стаття руху грошових коштів, Стаття доходів і витрат, Напрям діяльності,
Сума документа, Прийнято від, Підстава, Додаток, Касир, Коментар), docs/гроші/регістр-розрахунки-з-підзвітними.md.

Choices fixed by the tests (the task text is silent or ambiguous):
- «найменування контрагента» is ``Counterparty.counterparty_name``; «ПІБ» of the advance holder is the short name «Прізвище І. Б.» of the employee (``Employee._short_name()``), not ``title`` that adds the personnel number;
- the balance of the advance holder is the sum of ``amount_currency`` of «Advance Holder Settlements» by
  organization / employee / currency of the document over all settlement documents;
- the total VAT is the computed, not stored, attribute ``doc.total_vat`` set by the totals handler: the schema has no
  header field for it (docs, «Підсумки документа»);
- the read-only state of ``document_amount`` is ``read_only_depends_on`` of the field (a Frappe ``eval:`` expression
  of ``doc.operation_kind``); the visibility by kind is ``depends_on``;
- the confirmation when the counterparty changes is answered the way the form does: with the key the exception carries;
  the text of that confirmation is not fixed by the docs, so it is not asserted;
- the cashier is taken from the cash box when the field is empty and is never overwritten when it is filled.

Deferred, because the objects they need do not exist (no stubs): the default of ``business_line`` from
``default_business_line`` and the constants ``cash_flow_item_*`` (BeeOne Settings has no such fields yet, KOM-107);
the main bank account of the organization (``Bank Account`` has no «main» flag) — only the copy of ``bank_account`` is
checked; the visibility by the option ``use_advance_holders`` (there is no form-metadata API for functional options) —
only the visibility by kind is checked; ``accepted_from`` and ``basis`` of a document entered on a basis (documents
on a basis are other tasks). Restrictions of choice and checks at save belong to GRO-106/107, the rows to GRO-104/105.
"""

import json
from pathlib import Path

import frappe

from beeone_app.core import api, forms
from beeone_app.core.forms import NeedConfirmation
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.forms import change, change_row, copy, new

DOCTYPE = "Cash Receipt"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "money" / "doctype" / "cash_receipt" / "cash_receipt.json"
CASHIER = "Касир"
ACCOUNTANT = "Бухгалтер-обліковець"
STOREKEEPER = "Комірник"
TABLE_KINDS = ("customer_payment", "supplier_refund")
ALL_KINDS = ("customer_payment", "supplier_refund", "advance_holder_return", "from_bank", "other")


def _factory(module, name):
    try:
        import importlib

        return getattr(importlib.import_module(f"beeone_app.tests.factories.{module}"), name)
    except (ImportError, AttributeError) as exc:
        raise AssertionError(f"Factory {name} is missing") from exc


def make_cash_receipt(**values):
    return _factory("money", "make_cash_receipt")(**values)


def make_cash_receipt_payment_detail(**values):
    return _factory("money", "make_cash_receipt_payment_detail")(**values)


def _fields():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    with JSON_PATH.open(encoding="utf-8") as stream:
        return {f["fieldname"]: f for f in json.load(stream)["fields"]}


def _js(expression, **doc):
    """Evaluate a Frappe depends_on expression (`eval:...`) against a plain dict."""
    assert expression and expression.startswith("eval:"), f"not an eval: expression: {expression!r}"
    body = expression[5:].replace("&&", " and ").replace("||", " or ")
    body = body.replace("===", "==").replace("!==", "!=")
    body = "".join(" not " if ch == "!" and body[i + 1:i + 2] != "=" else ch for i, ch in enumerate(body))
    body = body.replace("true", "True").replace("false", "False")
    return bool(eval(body, {"__builtins__": {}}, {"doc": frappe._dict(doc)}))


def _base_currency():
    """The accounting currency; set to UAH when the stack has none."""
    from beeone_app.company.settings import get_setting
    from beeone_app.tests.factories.company import make_currency, make_beeone_settings

    base = get_setting("accounting_currency")
    if not base:
        base = make_currency("UAH").name
        make_beeone_settings(accounting_currency=base, accounting_start_date="2026-01-01")
    return base


def _organization(currency, **box_values):
    """(organization, its only cash box) of the currency."""
    from beeone_app.tests.factories.company import make_cash_box, make_organization

    organization = make_organization().name
    # the first organization of an empty database gets «Основна каса» (KOM-080): the test box is the only one
    frappe.db.delete("Cash Box", {"organization": organization})
    box = make_cash_box(organization=organization, currency=currency, **box_values).name
    return organization, box


def _set_user_organization(user, organization):
    from beeone_app.tests.factories.company import make_user_default

    if frappe.db.exists("User Default", user):
        doc = frappe.get_doc("User Default", user)
        doc.organization = organization
        doc.save(ignore_permissions=True)
    else:
        make_user_default(user=user, organization=organization)


def _confirmed(doc, fieldname, value):
    """Change a field and answer every confirmation the handlers ask; returns the asked texts."""
    asked, keys = [], []
    for _ in range(6):
        try:
            if keys:
                api.field_changed(doc, fieldname, confirmed=list(keys))
            else:
                change(doc, fieldname, value)
            return asked
        except NeedConfirmation as ex:
            asked.append(ex.text)
            keys.append(ex.key)
    raise AssertionError(f"the confirmations of {fieldname} do not end: {asked}")


def _rows(doc):
    return list(doc.get("payment_details") or [])


def _row_contracts(doc):
    return [row.contract for row in _rows(doc) if row.get("contract")]


class TestGro103CashReceiptHeaderKindFields(HiveFirmTestCase):
    """Behaviour of the kind-dependent fields of the Cash Receipt header (GRO-103)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        self.base = _base_currency()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import enable_options

        # every operation kind is checked, «Від підзвітної особи» needs the accounting of advance holders (KOM-100)
        enable_options("use_advance_holders")

        # the settings cache survives the rollback of the test
        self.addCleanup(clear_settings_cache)

    def _new_document(self, **values):
        """A new (unsaved) Cash Receipt of a fresh organization with one cash box in the accounting currency."""
        organization, box = _organization(self.base)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE, **values)
        self.assertEqual((doc.organization, doc.cash_box), (organization, box))
        return doc

    def _contract(self, counterparty, organization, kind="with_customer"):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        return make_counterparty_contract(
            counterparty=counterparty, organization=organization, contract_kind=kind
        ).name

    def _counterparty(self, kind="customer_payment"):
        from beeone_app.tests.factories.counterparties import make_counterparty

        return make_counterparty(
            is_customer=int(kind == "customer_payment"), is_supplier=int(kind == "supplier_refund")
        )

    def _table_receipt(self, *rows):
        """A saved customer payment whose rows (dicts of amounts) are under one contract of its own counterparty and
        organization: the contract of a row must belong to them (GRO-107)."""
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        counterparty = self._counterparty().name
        contract = self._contract(counterparty, organization)
        return make_cash_receipt(
            kind="customer_payment", document_amount=0, organization=organization, counterparty=counterparty,
            payment_details=[make_cash_receipt_payment_detail(contract=contract, **row) for row in rows],
        )

    def _advance_debt(self, doc, issued, repaid=0):
        """Post the issue of `issued` (and the repayment of `repaid`) to the advance holder of the document."""
        from beeone_app.tests.factories.company import make_beeone_settings
        from beeone_app.tests.factories.money import make_cash_payment, post_advance_settlement

        make_beeone_settings(use_advance_holders=1)
        employee = doc.advance_holder
        issue = make_cash_payment(
            operation_kind="advance_issue", organization=doc.organization, advance_holder=employee,
            cash_box=doc.cash_box,
        )
        if issued:
            post_advance_settlement(doc.organization, employee, doc.currency, issue.name, issued)
        if repaid:
            post_advance_settlement(doc.organization, employee, doc.currency, issue.name, repaid, kind="expense")

    def _advance_document(self):
        """A new advance_holder_return with a new employee of the organization chosen as the advance holder."""
        from beeone_app.tests.factories.company import make_beeone_settings
        from beeone_app.tests.factories.payroll import make_employee

        make_beeone_settings(use_advance_holders=1)
        doc = self._new_document()
        _confirmed(doc, "operation_kind", "advance_holder_return")
        employee = make_employee(organization=doc.organization)
        return doc, employee

    # ------------------------------------------------------------------ counterparty

    def test_counterparty_change_clears_rows(self):
        doc = make_cash_receipt(kind="customer_payment")
        old_contracts = _row_contracts(doc)
        self.assertTrue(old_contracts)
        new_counterparty = self._counterparty().name
        # two contracts, so that none of them is substituted into the first row
        self._contract(new_counterparty, doc.organization)
        self._contract(new_counterparty, doc.organization)
        with self.assertRaises(NeedConfirmation):
            change(doc, "counterparty", new_counterparty)
        _confirmed(doc, "counterparty", new_counterparty)
        self.assertEqual(doc.counterparty, new_counterparty)
        for contract in _row_contracts(doc):
            self.assertNotIn(contract, old_contracts, "a contract of the old counterparty stays in the rows")

    def test_counterparty_change_without_rows_does_not_ask(self):
        doc = self._new_document()
        change(doc, "counterparty", self._counterparty().name)
        self.assertEqual(_row_contracts(doc), [])

    def test_counterparty_single_contract(self):
        for kind, contract_kind in (("customer_payment", "with_customer"), ("supplier_refund", "with_supplier")):
            with self.subTest(kind=kind):
                doc = self._new_document()
                _confirmed(doc, "operation_kind", kind)
                counterparty = self._counterparty(kind).name
                contract = self._contract(counterparty, doc.organization, contract_kind)
                change(doc, "counterparty", counterparty)
                self.assertEqual(_row_contracts(doc), [contract])
                self.assertEqual(len(_rows(doc)), 1, "one first row is created")

    def test_counterparty_several_or_foreign_contracts_not_substituted(self):
        from beeone_app.tests.factories.company import make_organization

        # two contracts of the organization
        doc = self._new_document()
        counterparty = self._counterparty().name
        self._contract(counterparty, doc.organization)
        self._contract(counterparty, doc.organization)
        change(doc, "counterparty", counterparty)
        self.assertEqual(_row_contracts(doc), [], "two contracts: the user chooses")
        # the only contract belongs to another organization
        doc = self._new_document()
        counterparty = self._counterparty().name
        self._contract(counterparty, make_organization().name)
        change(doc, "counterparty", counterparty)
        self.assertEqual(_row_contracts(doc), [], "a contract of another organization")
        # the only contract is not «З покупцем»
        doc = self._new_document()
        counterparty = self._counterparty().name
        self._contract(counterparty, doc.organization, "with_supplier")
        change(doc, "counterparty", counterparty)
        self.assertEqual(_row_contracts(doc), [], "a contract of another kind")

    def test_counterparty_sets_accepted_from(self):
        doc = self._new_document()
        self.assertFalse(doc.accepted_from)
        counterparty = self._counterparty()
        change(doc, "counterparty", counterparty.name)
        self.assertEqual(doc.accepted_from, counterparty.counterparty_name)
        # a filled field is not changed
        other = self._counterparty()
        doc.accepted_from = "Іванов"
        change(doc, "counterparty", other.name)
        self.assertEqual(doc.accepted_from, "Іванов")

    def test_counterparty_hidden_for_other_kinds(self):
        expression = _fields()["counterparty"].get("depends_on")
        for kind in ALL_KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(_js(expression, operation_kind=kind), kind in TABLE_KINDS)

    # ------------------------------------------------------------------ advance holder

    def test_advance_holder_sets_accepted_from_and_amount(self):
        doc, employee = self._advance_document()
        doc.advance_holder = employee.name
        # 700 issued, 200 returned already: the debt is 500
        self._advance_debt(doc, 700, repaid=200)
        self.assertEqual(float(doc.document_amount or 0), 0)
        change(doc, "advance_holder", employee.name)
        self.assertEqual(doc.accepted_from, employee._short_name())
        self.assertEqual(float(doc.document_amount), 500.00)

    def test_advance_holder_balance_sums_all_issues(self):
        doc, employee = self._advance_document()
        doc.advance_holder = employee.name
        self._advance_debt(doc, 300)
        self._advance_debt(doc, 120.5)
        change(doc, "advance_holder", employee.name)
        self.assertEqual(float(doc.document_amount), 420.50)

    def test_advance_holder_no_balance_keeps_amount(self):
        for issued, repaid in ((0, 250), (100, 100)):
            with self.subTest(issued=issued, repaid=repaid):
                doc, employee = self._advance_document()
                doc.advance_holder = employee.name
                self._advance_debt(doc, issued, repaid=repaid)
                doc.document_amount = 70
                change(doc, "advance_holder", employee.name)
                self.assertEqual(float(doc.document_amount), 70.00)
                self.assertEqual(doc.accepted_from, employee._short_name())
                # an empty amount stays empty when there is no debt
                doc.document_amount = 0
                change(doc, "advance_holder", employee.name)
                self.assertEqual(float(doc.document_amount), 0.00)

    def test_advance_holder_filled_amount_not_overwritten(self):
        doc, employee = self._advance_document()
        doc.advance_holder = employee.name
        self._advance_debt(doc, 500)
        doc.document_amount = 70
        change(doc, "advance_holder", employee.name)
        self.assertEqual(float(doc.document_amount), 70.00, "the amount is set only when it is empty")

    def test_advance_holder_visibility(self):
        expression = _fields()["advance_holder"].get("depends_on")
        for kind in ALL_KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(_js(expression, operation_kind=kind), kind == "advance_holder_return")

    # ------------------------------------------------------------------ bank account

    def test_bank_account_copied_as_in_original(self):
        original = make_cash_receipt(kind="from_bank")
        self.assertTrue(original.bank_account)
        duplicate = copy(original)
        self.assertEqual(duplicate.bank_account, original.bank_account)
        self.assertEqual(duplicate.operation_kind, "from_bank")

    def test_bank_account_visibility(self):
        expression = _fields()["bank_account"].get("depends_on")
        for kind in ALL_KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(_js(expression, operation_kind=kind), kind == "from_bank")

    # ------------------------------------------------------------------ cash flow item

    def test_cash_flow_item_default_by_kind(self):
        from beeone_app.money.install import create_cash_flow_items

        create_cash_flow_items()
        doc = self._new_document()
        from beeone_app.money.data.cash_flow_items import get_predefined

        expected = {
            "advance_holder_return": "advance_holder_return",
            "from_bank": "transfer",
            "other": "other_receipts",
        }
        for kind, predefined_id in expected.items():
            with self.subTest(kind=kind):
                _confirmed(doc, "operation_kind", kind)
                self.assertEqual(doc.cash_flow_item, get_predefined(predefined_id))

    def test_cash_flow_item_copied_as_in_original(self):
        from beeone_app.tests.factories.money import make_cash_flow_item

        item = make_cash_flow_item(direction="receipt").name
        original = make_cash_receipt(kind="other", cash_flow_item=item)
        duplicate = copy(original)
        self.assertEqual(duplicate.cash_flow_item, item)

    # ------------------------------------------------------------------ income/expense item and business line

    def test_income_expense_item_visibility(self):
        fields = _fields()
        for fieldname in ("income_expense_item", "business_line"):
            expression = fields[fieldname].get("depends_on")
            for kind in ALL_KINDS:
                with self.subTest(fieldname=fieldname, kind=kind):
                    self.assertEqual(_js(expression, operation_kind=kind), kind == "other")

    def test_income_expense_item_cleared_for_other_kinds(self):
        for kind in ("customer_payment", "supplier_refund", "advance_holder_return", "from_bank"):
            with self.subTest(kind=kind):
                doc = make_cash_receipt(kind="other")
                self.assertTrue(doc.income_expense_item and doc.business_line)
                _confirmed(doc, "operation_kind", kind)
                self.assertFalse(doc.income_expense_item)
                self.assertFalse(doc.business_line)

    def test_income_expense_item_copied_as_in_original(self):
        original = make_cash_receipt(kind="other")
        duplicate = copy(original)
        self.assertEqual(duplicate.income_expense_item, original.income_expense_item)
        self.assertEqual(duplicate.business_line, original.business_line)

    # ------------------------------------------------------------------ document amount

    def test_document_amount_readonly_for_table_kinds(self):
        expression = _fields()["document_amount"].get("read_only_depends_on")
        for kind in ALL_KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(_js(expression, operation_kind=kind), kind in TABLE_KINDS)

    def test_document_amount_readonly_server_side(self):
        """The amount of a kind with the table is the sum of the rows; a typed amount does not replace it."""
        doc = self._table_receipt({"payment_amount": 100})
        forms.recalculate_totals(doc)
        change(doc, "document_amount", 999)
        self.assertEqual(float(doc.document_amount), 100.00)
        self.assertEqual(len(_rows(doc)), 1, "a row is created only when the table is empty")
        # the kinds without the table keep the typed amount
        other = make_cash_receipt(kind="other", document_amount=10)
        change(other, "document_amount", 999)
        self.assertEqual(float(other.document_amount), 999.00)

    def test_document_amount_sum_of_rows(self):
        doc = self._table_receipt({"payment_amount": 100})
        doc.append("payment_details", make_cash_receipt_payment_detail(
            contract=_rows(doc)[0].contract, payment_amount=250.50))
        forms.recalculate_totals(doc)
        self.assertEqual(float(doc.document_amount), 350.50)
        # a change of an amount in a row
        change_row(doc, "payment_details", 0, "payment_amount", 120)
        self.assertEqual(float(doc.document_amount), 370.50)
        # a removed row
        doc.remove(_rows(doc)[1])
        forms.recalculate_totals(doc)
        self.assertEqual(float(doc.document_amount), 120.00)
        # the sum is stored at save
        doc.save(ignore_permissions=True)
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "document_amount")), 120.00)

    def test_document_amount_sum_for_supplier_refund(self):
        doc = make_cash_receipt(kind="supplier_refund", document_amount=0, payment_details=[])
        for amount in (10.10, 20.20):
            doc.append("payment_details", make_cash_receipt_payment_detail(
                contract=self._contract(doc.counterparty, doc.organization, "with_supplier"), payment_amount=amount))
        forms.recalculate_totals(doc)
        self.assertEqual(float(doc.document_amount), 30.30)

    def test_document_amount_not_recalculated_for_other_kinds(self):
        for kind in ("advance_holder_return", "from_bank", "other"):
            with self.subTest(kind=kind):
                doc = make_cash_receipt(kind=kind, document_amount=345.67)
                forms.recalculate_totals(doc)
                self.assertEqual(float(doc.document_amount), 345.67)

    def test_total_vat_is_sum_of_rows(self):
        from beeone_app.tests.factories.products import make_vat_rate

        # the VAT of a row is computed from its rate on save (GRO-105): 20 % within 100 is 16.67, within 50 — 8.33
        rate = frappe.db.get_value("VAT Rate", {"vat_kind": "taxable", "rate": 20, "disabled": 0}, "name") or make_vat_rate(rate=20).name
        doc = self._table_receipt({"payment_amount": 100, "vat_rate": rate, "vat_amount": 16.67})
        doc.append("payment_details", make_cash_receipt_payment_detail(
            contract=_rows(doc)[0].contract, payment_amount=50, vat_rate=rate, vat_amount=8.33))
        forms.recalculate_totals(doc)
        self.assertEqual(round(float(doc.total_vat), 2), 25.00)
        doc.remove(_rows(doc)[1])
        forms.recalculate_totals(doc)
        self.assertEqual(round(float(doc.total_vat), 2), 16.67)
        # it is a computed attribute: the schema has no header field for it
        self.assertNotIn("total_vat", _fields())
        self.assertFalse(frappe.get_meta(DOCTYPE).has_field("total_vat"))

    def test_document_amount_creates_row(self):
        doc = self._new_document()
        self.assertEqual(_rows(doc), [])
        change(doc, "document_amount", 1000)
        rows = _rows(doc)
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0].payment_amount), 1000.00)
        self.assertEqual(float(doc.document_amount), 1000.00)

    def test_document_amount_does_not_create_row_for_other_kinds(self):
        doc = self._new_document()
        _confirmed(doc, "operation_kind", "from_bank")
        change(doc, "document_amount", 1000)
        self.assertEqual(_rows(doc), [])
        self.assertEqual(float(doc.document_amount), 1000.00)

    def test_document_amount_default_copy(self):
        doc = self._new_document()
        self.assertEqual(float(doc.document_amount or 0), 0)
        original = make_cash_receipt(kind="from_bank", document_amount=777.77)
        self.assertEqual(float(copy(original).document_amount), 777.77)
        table = self._table_receipt({"payment_amount": 100}, {"payment_amount": 50})
        self.assertEqual(float(copy(table).document_amount), 150.00)

    # ------------------------------------------------------------------ accepted from, basis, attachment, comment

    def test_accepted_from_default_empty(self):
        doc = self._new_document()
        self.assertFalse(doc.accepted_from)

    def test_accepted_from_copied_as_in_original(self):
        original = make_cash_receipt(kind="from_bank", accepted_from="Сидоренко С. С.")
        self.assertEqual(copy(original).accepted_from, "Сидоренко С. С.")

    def test_basis_attachment_comment_copy(self):
        doc = self._new_document()
        for fieldname in ("basis", "attachment", "comment"):
            self.assertFalse(doc.get(fieldname), f"{fieldname} of a new document is not empty")
        original = make_cash_receipt(
            kind="other", basis="Оплата за договором", attachment="Накладна 3 арк.", comment="Коментар до ПКО",
        )
        duplicate = copy(original)
        self.assertEqual(duplicate.basis, "Оплата за договором")
        self.assertEqual(duplicate.attachment, "Накладна 3 арк.")
        self.assertEqual(duplicate.comment, "Коментар до ПКО")

    # ------------------------------------------------------------------ cashier

    def test_cashier_default_from_cash_box(self):
        from beeone_app.tests.factories.company import make_cash_box
        from beeone_app.tests.factories.payroll import make_employee

        doc = self._new_document()
        self.assertFalse(doc.cashier, "the box of the test has no cashier")
        first = make_employee(organization=doc.organization).name
        second = make_employee(organization=doc.organization).name
        first_box = make_cash_box(organization=doc.organization, currency=self.base, cashier=first).name
        second_box = make_cash_box(organization=doc.organization, currency=self.base, cashier=second).name
        # empty: taken from the box
        change(doc, "cash_box", first_box)
        self.assertEqual(doc.cashier, first)
        # filled: not overwritten
        change(doc, "cash_box", second_box)
        self.assertEqual(doc.cashier, first)

    def test_cashier_chosen_manually_not_overwritten(self):
        from beeone_app.tests.factories.company import make_cash_box
        from beeone_app.tests.factories.payroll import make_employee

        doc = self._new_document()
        chosen = make_employee(organization=doc.organization).name
        boxes_cashier = make_employee(organization=doc.organization).name
        doc.cashier = chosen
        box = make_cash_box(organization=doc.organization, currency=self.base, cashier=boxes_cashier).name
        change(doc, "cash_box", box)
        self.assertEqual(doc.cashier, chosen)

    def test_cashier_copied_as_in_original(self):
        from beeone_app.tests.factories.payroll import make_employee

        organization, box = _organization(self.base)
        cashier = make_employee(organization=organization).name
        original = make_cash_receipt(kind="other", organization=organization, cash_box=box, cashier=cashier)
        self.assertEqual(copy(original).cashier, cashier)

    # ------------------------------------------------------------------ roles

    def test_kind_fields_under_roles(self):
        """The accountant and the cashier get the same behaviour; a role without access to the document gets none."""
        from beeone_app.tests.factories.company import make_user

        for role in (ACCOUNTANT, CASHIER):
            with self.subTest(role=role):
                doc, employee = self._advance_document()
                doc.advance_holder = employee.name
                self._advance_debt(doc, 300)
                counterparty = self._counterparty()
                holder_doc = doc
                customer_doc = self._new_document()
                user = make_user(roles=[role]).name
                frappe.set_user(user)
                try:
                    change(customer_doc, "counterparty", counterparty.name)
                    change(holder_doc, "advance_holder", employee.name)
                finally:
                    frappe.set_user("Administrator")
                self.assertEqual(customer_doc.accepted_from, counterparty.counterparty_name)
                self.assertEqual(holder_doc.accepted_from, employee._short_name())
                self.assertEqual(float(holder_doc.document_amount), 300.00)
        doc = self._new_document()
        counterparty = self._counterparty().name
        stranger = make_user(roles=[STOREKEEPER]).name
        frappe.set_user(stranger)
        try:
            with self.assertRaises(frappe.PermissionError):
                change(doc, "counterparty", counterparty)
        finally:
            frappe.set_user("Administrator")
