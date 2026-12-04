# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-160: Bank Payment (Списання з рахунку) — behaviour of the main header fields: number, date, operation kind,
organization, bank account, currency, rate and multiplicity (algorithms А1, А2).

Source of truth: docs/гроші/списання-з-рахунку.md (Поведінка полів › Шапка), docs/гроші/надходження-в-касу.md#алгоритми
(А1, А2), docs/компанія/курси-валют.md, docs/компанія/константи.md.

Choices fixed by the tests (the task text is silent or ambiguous):
- the user's own organization is ``User Default.organization`` of the session user (the constant
  ``default_organization`` is only the fallback); «основний рахунок» is the user's ``User Default.bank_account`` when it
  is an open account of the organization, otherwise the only open account of the organization: every organization of
  the tests has exactly one open account (``Organization.main_bank_account`` does not exist);
- the confirmation texts of the task («Перерахувати курси?», «Очистити несумісні поля й рядки?») are checked as text;
  the confirmations the docs do not word are answered with the key the exception carries;
- the item of the kind is the predefined item (``beeone_app.money.data.cash_flow_items``);
- a missing rate (А1) is an error of the save with the ISO date; the rate of a foreign currency is written by the tests
  for a freshly made currency, so they do not depend on the data of the shared stack;
- the check of the choice of the kind (``use_payroll``, ``use_multi_currency``) is server-side: the change of the field
  or the save of the document raises ``frappe.ValidationError``;
- «унікальність у межах організації й року»: a number that already exists is rejected; a document of another year gets
  its own number and is saved.

Deferred, because the objects they need do not exist (no stubs): the warning about the account balance on a new
date/account (the form API returns no warnings channel), hidden/visible metadata (``use_multiple_organizations``), the
read-only ``name`` and ``posting_*`` in a closed period (GRO-165), ``payment_order`` (no such field in the DocType yet),
``Organization.main_bank_account``, the kinds-only choice lists (``@choice``) beyond the server check. The counterparty,
the purpose (GRO-161), the kind fields and the amount (GRO-162), the tables (GRO-163/164) are not tested here.
"""

import frappe

from beeone_app.core import api
from beeone_app.core.forms import NeedConfirmation
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.forms import change, copy, new

DOCTYPE = "Bank Payment"
ACCOUNTANT = "Бухгалтер-обліковець"
BUYER = "Закупівельник"
STOREKEEPER = "Комірник"

CONFIRM_DATE = "Перерахувати курси?"
CONFIRM_CLEAR = "Очистити несумісні поля й рядки?"

# kind -> predefined id of the Cash Flow Item
CASH_FLOW_ITEMS = {
    "supplier_payment": "supplier_payments",
    "customer_refund": "customer_receipts",
    "tax_payment": "taxes",
    "payroll": "payroll",
    "cash_withdrawal": "transfer",
    "currency_exchange": "currency_exchange",
    "loan_repayment": "loans",
    "other": "other_payments",
}


def _factory(module, name):
    try:
        import importlib

        return getattr(importlib.import_module(f"beeone_app.tests.factories.{module}"), name)
    except (ImportError, AttributeError) as exc:
        raise AssertionError(f"Factory {name} is missing") from exc


def make_bank_payment(**values):
    return _factory("money", "make_bank_payment")(**values)


def _loan(organization):
    """(creditor, its contract of kind «Інший», Loan): the repayment needs «Кредит (позика)» (GRO-335)."""
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

    creditor = make_counterparty(is_customer=0, is_other_party=1).name
    contract = make_counterparty_contract(counterparty=creditor, organization=organization, contract_kind="other").name
    loan = _factory("money", "make_loan")(lender=creditor, contract=contract).name
    return creditor, contract, loan


def make_cash_payment_detail(**values):
    return _factory("money", "make_cash_payment_detail")(**values)


def _base_currency():
    """The accounting currency; set to UAH when the stack has none."""
    from beeone_app.company.settings import get_setting
    from beeone_app.tests.factories.company import make_currency, make_beeone_settings

    base = get_setting("accounting_currency")
    if not base:
        base = make_currency("UAH").name
        make_beeone_settings(accounting_currency=base, accounting_start_date="2026-01-01")
    return base


def _foreign_currency(*rates):
    """A new currency with its rates: (rate_date, rate) pairs; the accounting in currencies is switched on."""
    from beeone_app.tests.factories.company import enable_options, make_currency, make_currency_rate

    enable_options("use_multi_currency")
    currency = make_currency().name
    for rate_date, rate in rates:
        make_currency_rate(currency=currency, rate_date=rate_date, rate=rate, multiplicity=1)
    return currency


def _organization(currency):
    """(organization, its only open bank account) of the currency."""
    from beeone_app.tests.factories.company import make_bank_account, make_organization

    organization = make_organization().name
    account = make_bank_account(owner=organization, currency=currency).name
    return organization, account


def _set_user_organization(user, organization, bank_account=None):
    from beeone_app.tests.factories.company import make_user_default

    if frappe.db.exists("User Default", user):
        doc = frappe.get_doc("User Default", user)
        doc.organization = organization
        doc.bank_account = bank_account
        doc.save(ignore_permissions=True)
    else:
        make_user_default(user=user, organization=organization, bank_account=bank_account)


def _expected_cash_flow_item(kind):
    from beeone_app.money.data.cash_flow_items import get_predefined
    from beeone_app.money.install import create_cash_flow_items

    create_cash_flow_items()
    return get_predefined(CASH_FLOW_ITEMS[kind])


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


class TestGro160BankPaymentHeader(HiveFirmTestCase):
    """Behaviour of the main fields of the Bank Payment header (GRO-160)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        self.base = _base_currency()
        from beeone_app.company.settings import clear_settings_cache

        self.addCleanup(clear_settings_cache)
        self.today = str(frappe.utils.today())

    def _supplier_document(self, *, currency=None, rate=1, posting_date="2026-03-15", contract_currency=None,
                           settlement_rate=1, amounts=(100,), **values):
        """A saved supplier_payment of an organization with one account in `currency` and a row per amount."""
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

        currency = currency or self.base
        organization, account = _organization(currency)
        counterparty = make_counterparty(is_supplier=1).name
        contract = make_counterparty_contract(
            counterparty=counterparty, organization=organization, contract_kind="with_supplier",
            settlement_currency=contract_currency or currency,
        ).name
        rows = [
            make_cash_payment_detail(
                contract=contract, payment_amount=amount, settlement_amount=amount, settlement_rate=settlement_rate,
            )
            for amount in amounts
        ]
        return make_bank_payment(
            operation_kind="supplier_payment", organization=organization, bank_account=account,
            counterparty=counterparty, payment_details=rows, posting_date=posting_date, exchange_rate=rate,
            document_amount=sum(amounts), **values,
        )

    # ------------------------------------------------------------------ creation

    def test_on_create_defaults(self):
        organization, account = _organization(self.base)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        self.assertEqual(doc.operation_kind, "supplier_payment")
        self.assertEqual(doc.organization, organization)
        self.assertEqual(doc.bank_account, account)
        self.assertEqual(doc.cash_flow_item, _expected_cash_flow_item("supplier_payment"))
        self.assertEqual(str(doc.posting_date), self.today)
        self.assertTrue(doc.posting_time)
        self.assertFalse(doc.currency_deal_kind, "«buy» is set only when the kind «currency_exchange» is chosen")

    def test_on_create_main_account_of_the_user(self):
        from beeone_app.tests.factories.company import make_bank_account

        organization, _first = _organization(self.base)
        second = make_bank_account(owner=organization, currency=self.base).name
        _set_user_organization(frappe.session.user, organization, bank_account=second)
        doc = new(DOCTYPE)
        self.assertEqual(doc.bank_account, second)

    def test_on_create_currency_from_account(self):
        currency = _foreign_currency(("2026-01-01", 40.0), (self.today, 41.5))
        organization, account = _organization(currency)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        self.assertEqual((doc.bank_account, doc.currency), (account, currency))
        self.assertEqual(float(doc.exchange_rate), 41.5)
        self.assertEqual(int(doc.exchange_multiplicity), 1)

    def test_on_create_under_roles(self):
        """The accountant gets the defaults and saves a document; the buyer (read only) cannot save; a role without
        access gets no form."""
        from beeone_app.tests.factories.company import make_user, make_user_default

        currency = _foreign_currency(("2026-01-01", 40.0))
        organization, account = _organization(currency)
        user = make_user(roles=[ACCOUNTANT]).name
        make_user_default(user=user, organization=organization)
        frappe.set_user(user)
        try:
            doc = api.new_doc_defaults(DOCTYPE)
            self.assertEqual((doc.organization, doc.bank_account, doc.currency), (organization, account, currency))
            self.assertEqual(doc.operation_kind, "supplier_payment")
            self.assertEqual(float(doc.exchange_rate), 40.0)
        finally:
            frappe.set_user("Administrator")
        buyer = make_user(roles=[BUYER]).name
        frappe.set_user(buyer)
        try:
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": DOCTYPE, "posting_date": "2026-03-15", "posting_time": "10:00:00",
                    "operation_kind": "other", "organization": organization, "bank_account": account,
                    "currency": currency, "exchange_rate": 40, "exchange_multiplicity": 1,
                    "cash_flow_item": _expected_cash_flow_item("other"), "document_amount": 1,
                }).insert()
        finally:
            frappe.set_user("Administrator")
        stranger = make_user(roles=[STOREKEEPER]).name
        frappe.set_user(stranger)
        try:
            with self.assertRaises(frappe.PermissionError):
                api.new_doc_defaults(DOCTYPE)
        finally:
            frappe.set_user("Administrator")

    # ------------------------------------------------------------------ kind

    def test_operation_kind_changes_cash_flow_item(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_payroll=1, use_multi_currency=1)
        organization, _account = _organization(self.base)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        for kind in CASH_FLOW_ITEMS:
            with self.subTest(kind=kind):
                _confirmed(doc, "operation_kind", kind)
                self.assertEqual(doc.operation_kind, kind)
                self.assertEqual(doc.cash_flow_item, _expected_cash_flow_item(kind))

    def test_operation_kind_change_clears_foreign_fields_with_confirmation(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        organization, account = _organization(self.base)
        counterparty, loan, credit = _loan(organization)
        doc = make_bank_payment(
            operation_kind="loan_repayment", organization=organization, bank_account=account,
            counterparty=counterparty, loan=credit, loan_contract=loan, interest_amount=10, document_amount=100,
        )
        self.assertEqual(float(doc.interest_amount), 10)
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "operation_kind", "other")
        self.assertEqual(ctx.exception.text, CONFIRM_CLEAR)
        self.assertEqual(doc.loan_contract, loan, "nothing is cleared before the confirmation")
        asked = _confirmed(doc, "operation_kind", "other")
        self.assertEqual(asked, [CONFIRM_CLEAR])
        self.assertEqual(doc.operation_kind, "other")
        self.assertFalse(doc.loan_contract)
        self.assertEqual(float(doc.interest_amount or 0), 0)

    def test_operation_kind_change_clears_tabular_parts(self):
        doc = self._supplier_document(amounts=(60, 40))
        self.assertEqual(len(_rows(doc)), 2)
        with self.assertRaises(NeedConfirmation):
            change(doc, "operation_kind", "tax_payment")
        self.assertEqual(len(_rows(doc)), 2, "nothing is cleared before the confirmation")
        _confirmed(doc, "operation_kind", "tax_payment")
        self.assertEqual(doc.operation_kind, "tax_payment")
        self.assertEqual(_rows(doc), [])

    def test_payroll_kind_not_allowed_without_use_payroll(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_payroll=0)
        doc = make_bank_payment(operation_kind="other")
        with self.assertRaises(frappe.ValidationError):
            _confirmed(doc, "operation_kind", "payroll")
            doc.save()

    def test_payroll_kind_allowed_with_use_payroll(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_payroll=1)
        doc = make_bank_payment(operation_kind="other")
        _confirmed(doc, "operation_kind", "payroll")
        self.assertEqual(doc.operation_kind, "payroll")

    def test_currency_exchange_kind_requires_multi_currency(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_multi_currency=0)
        doc = make_bank_payment(operation_kind="other")
        with self.assertRaises(frappe.ValidationError):
            _confirmed(doc, "operation_kind", "currency_exchange")
            doc.save()

    def test_currency_exchange_kind_allowed_with_multi_currency(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_multi_currency=1)
        doc = make_bank_payment(operation_kind="other")
        _confirmed(doc, "operation_kind", "currency_exchange")
        self.assertEqual(doc.operation_kind, "currency_exchange")
        self.assertEqual(doc.cash_flow_item, _expected_cash_flow_item("currency_exchange"))

    # ------------------------------------------------------------------ organization

    def test_organization_change_clears_account_and_contracts(self):
        doc = self._supplier_document(amounts=(100,))
        old_account = doc.bank_account
        self.assertTrue(_rows(doc)[0].contract)
        other_org, other_account = _organization(self.base)
        _confirmed(doc, "organization", other_org)
        self.assertEqual(doc.organization, other_org)
        self.assertNotEqual(doc.bank_account, old_account)
        self.assertEqual(doc.bank_account, other_account, "the main account of the new organization")
        self.assertFalse(doc.loan_contract)
        for row in _rows(doc):
            self.assertFalse(row.contract, "a contract of the old organization stays in the row")

    def test_organization_change_clears_loan_contract_and_cash_box(self):
        from beeone_app.tests.factories.company import make_cash_box

        organization, account = _organization(self.base)
        counterparty, loan, credit = _loan(organization)
        doc = make_bank_payment(
            operation_kind="loan_repayment", organization=organization, bank_account=account,
            counterparty=counterparty, loan=credit, loan_contract=loan, document_amount=100,
        )
        self.assertEqual(doc.loan_contract, loan)
        other_org, _other_account = _organization(self.base)
        _confirmed(doc, "organization", other_org)
        self.assertFalse(doc.loan_contract)
        self.assertFalse(doc.cash_box)

    # ------------------------------------------------------------------ account, currency, rate

    def test_bank_account_change_sets_currency_and_rate(self):
        from beeone_app.tests.factories.company import make_bank_account

        eur = _foreign_currency(("2026-03-01", 40.0), ("2026-03-14", 41.5))
        # a saved document has an amount > 0 («Сума документа має бути більшою за нуль»)
        doc = self._supplier_document(currency=self.base, rate=1, posting_date="2026-03-15")
        eur_account = make_bank_account(owner=doc.organization, currency=eur).name
        _confirmed(doc, "bank_account", eur_account)
        self.assertEqual((doc.bank_account, doc.currency), (eur_account, eur))
        self.assertEqual(float(doc.exchange_rate), 41.5)
        self.assertEqual(int(doc.exchange_multiplicity), 1)

    def test_bank_account_change_clears_currency_account_of_same_currency(self):
        from beeone_app.tests.factories.company import make_bank_account, make_beeone_settings

        make_beeone_settings(use_multi_currency=1)
        usd = _foreign_currency(("2026-01-01", 40.0))
        doc = self._supplier_document(currency=self.base, rate=1)
        usd_account = make_bank_account(owner=doc.organization, currency=usd).name
        doc.currency_account = usd_account
        _confirmed(doc, "bank_account", usd_account)
        self.assertEqual(doc.currency, usd)
        self.assertFalse(doc.currency_account, "the account in the currency of the document account is cleared")

    def test_uah_account_rate_is_one(self):
        doc = self._supplier_document(currency=self.base, rate=1)
        doc.exchange_rate = 7
        doc.exchange_multiplicity = 3
        _confirmed(doc, "posting_date", "2026-03-20")
        self.assertEqual((float(doc.exchange_rate), int(doc.exchange_multiplicity)), (1.0, 1))

    def test_rate_missing_error(self):
        missing = _foreign_currency()
        organization, account = _organization(missing)
        with self.assertRaises(frappe.ValidationError) as ctx:
            make_bank_payment(organization=organization, bank_account=account, posting_date="2026-03-01")
        self.assertIn(f"Не задано курс валюти {missing} на 2026-03-01", str(ctx.exception))

    def test_rate_uses_latest_before_date(self):
        currency = _foreign_currency(("2026-03-01", 40.0), ("2026-03-10", 41.0))
        organization, account = _organization(currency)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        doc.posting_date = "2026-03-01"
        change(doc, "posting_date", "2026-03-05")
        self.assertEqual(float(doc.exchange_rate), 40.0)
        change(doc, "posting_date", "2026-03-15")
        self.assertEqual(float(doc.exchange_rate), 41.0)

    def test_date_change_asks_confirmation_and_recalculates_rates(self):
        currency = _foreign_currency(("2026-03-01", 40.0), ("2026-03-10", 41.0))
        doc = self._supplier_document(currency=currency, rate=40.0, posting_date="2026-03-05", amounts=(100,))
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "posting_date", "2026-03-15")
        self.assertEqual(ctx.exception.text, CONFIRM_DATE)
        asked = _confirmed(doc, "posting_date", "2026-03-15")
        self.assertEqual(asked, [CONFIRM_DATE])
        self.assertEqual(float(doc.exchange_rate), 41.0)

    def test_exchange_rate_change_recalculates_settlement_amount(self):
        contract_currency = _foreign_currency(("2026-01-01", 41.5))
        doc = self._supplier_document(
            currency=self.base, rate=1, contract_currency=contract_currency, settlement_rate=41.5, amounts=(4150,),
        )
        row = _rows(doc)[0]
        # А2 for the document of the accounting currency: 4150 × 1 / 41.5
        change(doc, "exchange_rate", 1)
        self.assertEqual(float(row.settlement_amount), 100.0)
        eur = _foreign_currency(("2026-01-01", 40.0))
        doc2 = self._supplier_document(
            currency=eur, rate=40.0, contract_currency=contract_currency, settlement_rate=20.0, amounts=(100,),
        )
        change(doc2, "exchange_rate", 41.0)
        # А2: 100 × 41 / 20
        self.assertEqual(float(_rows(doc2)[0].settlement_amount), 205.0)
        doc2.exchange_multiplicity = 2
        api.field_changed(doc2, "exchange_multiplicity")
        # А2: 100 × (41 / 2) / 20
        self.assertEqual(float(_rows(doc2)[0].settlement_amount), 102.5)

    # ------------------------------------------------------------------ copy

    def test_copy_clears_statement_line_and_keeps_kind(self):
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories.money import make_bank_statement_line

        organization, account = _organization(self.base)
        counterparty = make_counterparty(is_customer=1).name
        contract = make_counterparty_contract(counterparty=counterparty, organization=organization).name
        line = make_bank_statement_line(bank_account=account).name
        original = make_bank_payment(
            operation_kind="customer_refund", organization=organization, bank_account=account,
            counterparty=counterparty, statement_line=line, document_amount=100,
            payment_details=[make_cash_payment_detail(contract=contract)],
        )
        self.assertEqual(original.statement_line, line)
        duplicate = copy(original)
        self.assertFalse(duplicate.statement_line)
        self.assertEqual(duplicate.operation_kind, "customer_refund")
        self.assertFalse(duplicate.name, "the number of the copy is given at its first save")
        self.assertEqual(int(duplicate.docstatus or 0), 0)
        self.assertFalse(duplicate.get("payment_order"))

    # ------------------------------------------------------------------ checks at save

    def test_account_not_of_organization_rejected(self):
        organization, _account = _organization(self.base)
        _other_org, foreign_account = _organization(self.base)
        with self.assertRaises(frappe.ValidationError) as ctx:
            make_bank_payment(organization=organization, bank_account=foreign_account)
        self.assertIn("Рахунок не належить організації", str(ctx.exception))

    def test_closed_account_rejected(self):
        from beeone_app.tests.factories.company import make_bank_account

        organization, _account = _organization(self.base)
        closed = make_bank_account(
            owner=organization, currency=self.base, is_closed=1, closing_date="2026-01-31"
        ).name
        with self.assertRaises(frappe.ValidationError) as ctx:
            make_bank_payment(organization=organization, bank_account=closed)
        self.assertIn("Рахунок закрито", str(ctx.exception))

    def test_currency_must_match_account(self):
        other = _foreign_currency(("2026-01-01", 40.0))
        organization, account = _organization(self.base)
        with self.assertRaises(frappe.ValidationError) as ctx:
            make_bank_payment(organization=organization, bank_account=account, currency=other)
        self.assertIn("Валюта документа має збігатися з валютою рахунку", str(ctx.exception))

    def test_name_unique_within_org_year(self):
        doc = make_bank_payment(posting_date="2026-03-15")
        duplicate = frappe.get_doc(doc.as_dict(no_default_fields=True) | {"doctype": DOCTYPE, "name": doc.name})
        with self.assertRaises(frappe.ValidationError):
            duplicate.insert(ignore_permissions=True)
        other_year = make_bank_payment(
            organization=doc.organization, bank_account=doc.bank_account, posting_date="2025-03-15"
        )
        self.assertNotEqual(other_year.name, doc.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, other_year.name))

    def test_posting_date_required(self):
        organization, account = _organization(self.base)
        with self.assertRaises(frappe.ValidationError) as ctx:
            make_bank_payment(organization=organization, bank_account=account, posting_date=None)
        self.assertIn("Не заповнено поле „Дата“", str(ctx.exception))
