# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-120: Cash Payment (Видаток з каси) — header behaviour: creation, copy, date, kind, organization, cash box,
currency, rate (algorithms А1, А2, А4).

Source of truth: docs/гроші/видаток-з-каси.md (Поведінка полів › Шапка: Номер, Дата, Вид операції, Організація,
Каса, Валюта, Курс і Кратність; Алгоритми), docs/гроші/надходження-в-касу.md (А1, А2), docs/компанія/курси-валют.md,
docs/компанія/налаштування-користувачів.md, docs/компанія/константи.md.

Choices fixed by the tests (the task text is silent or ambiguous):
- the user's own organization is ``User Default.organization`` of the session user (the constant
  ``default_organization`` is only the fallback); «основна каса» is ``Organization.main_cash_box``
  (docs/компанія/організації.md): the box of every organization of the tests is its main box, because on a clean
  database the first organization also gets the box «Основна каса» (docs/компанія/каси.md);
- the tests use foreign currencies, so the accounting in currencies (``use_multi_currency``) is on;
- the confirmation of a date change with amounts is asked with the text of the task, «Перерахувати курси?»; the
  texts of the other confirmations are not fixed (the docs give none), the tests answer them with the key the
  exception carries;
- the item of А4 is the predefined item (``beeone_app.money.data.cash_flow_items``); the constants
  ``cash_flow_item_*`` are not fields of BeeOne Settings yet, and when they appear their value wins;
- a missing rate (А1) is an error of the save, as in Cash Receipt; the date in the message is ISO;
- the rate of a foreign currency is written by the tests for a freshly made currency, so they do not depend on the
  data of the shared stack.

Deferred, because the objects they need do not exist (no stubs): the warning «У касі „{к}“ залишок {х} — менше за
суму документа» (the form API ``api.field_changed`` returns only the document and the changed fields — no channel
for warnings), the hidden/visible metadata for ``organization`` (``use_multiple_organizations``) and the rate fields
(``use_multi_currency``) — there is no form-metadata API —, ``name`` read-only for the cashier and the change of the
number by the head (no number-change action exists). Contact data, rows (GRO-123/124),
the server checks (GRO-122/125) and the fields of GRO-121 are not tested here.
"""

import frappe

from beeone_app.core import api
from beeone_app.core.forms import NeedConfirmation
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.forms import change, copy, new

DOCTYPE = "Cash Payment"
CASHIER = "Касир"
ACCOUNTANT = "Бухгалтер-обліковець"
STOREKEEPER = "Комірник"

CONFIRM_DATE = "Перерахувати курси?"

# kind -> predefined id of the Cash Flow Item (А4)
CASH_FLOW_ITEMS = {
    "supplier_payment": "supplier_payments",
    "customer_refund": "customer_receipts",
    "payroll": "payroll",
    "advance_issue": "advance_holder_issue",
    "to_bank": "transfer",
    "other": "other_payments",
}


def _factory(module, name):
    try:
        import importlib

        return getattr(importlib.import_module(f"beeone_app.tests.factories.{module}"), name)
    except (ImportError, AttributeError) as exc:
        raise AssertionError(f"Factory {name} is missing") from exc


def make_cash_payment(**values):
    return _factory("money", "make_cash_payment")(**values)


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
    """A new currency with its rates: (rate_date, rate) pairs."""
    from beeone_app.tests.factories.company import make_currency, make_currency_rate

    currency = make_currency().name
    for rate_date, rate in rates:
        make_currency_rate(currency=currency, rate_date=rate_date, rate=rate, multiplicity=1)
    return currency


def _organization(currency, **box_values):
    """(organization, its main cash box) of the currency."""
    from beeone_app.tests.factories.company import make_cash_box, make_organization

    organization = make_organization().name
    box = make_cash_box(organization=organization, currency=currency, **box_values).name
    frappe.db.set_value("Organization", organization, "main_cash_box", box)
    return organization, box


def _set_user_organization(user, organization):
    from beeone_app.tests.factories.company import make_user_default

    if frappe.db.exists("User Default", user):
        doc = frappe.get_doc("User Default", user)
        doc.organization = organization
        doc.save(ignore_permissions=True)
    else:
        make_user_default(user=user, organization=organization)


def _expected_cash_flow_item(kind):
    """А4: the predefined item of the kind."""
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


class TestGro120CashPaymentHeaderBasic(HiveFirmTestCase):
    """Behaviour of the Cash Payment header (GRO-120)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_multi_currency=1)
        self.base = _base_currency()
        # the settings cache survives the rollback of the test
        from beeone_app.company.settings import clear_settings_cache

        self.addCleanup(clear_settings_cache)
        self.today = str(frappe.utils.today())

    def _supplier_document(self, *, currency=None, rate=1, posting_date="2026-03-15", contract_currency=None,
                           settlement_rate=1, amounts=(100,), **values):
        """A saved supplier_payment of an organization with one cash box in `currency` and a row per amount."""
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

        currency = currency or self.base
        organization, box = _organization(currency)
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
        return make_cash_payment(
            organization=organization, cash_box=box, counterparty=counterparty, payment_details=rows,
            posting_date=posting_date, exchange_rate=rate, document_amount=sum(amounts), **values,
        )

    # ------------------------------------------------------------------ creation

    def test_on_create_defaults(self):
        currency = _foreign_currency(("2026-01-01", 40.0), (self.today, 41.5))
        organization, box = _organization(currency)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        self.assertEqual(doc.operation_kind, "supplier_payment")
        self.assertEqual(doc.organization, organization)
        self.assertEqual(doc.cash_box, box)
        self.assertEqual(doc.currency, currency)
        self.assertEqual(float(doc.document_amount or 0), 0)
        self.assertEqual(float(doc.exchange_rate), 41.5)
        self.assertEqual(int(doc.exchange_multiplicity), 1)
        self.assertEqual(doc.cash_flow_item, _expected_cash_flow_item("supplier_payment"))

    def test_on_create_date_is_now(self):
        organization, _box = _organization(self.base)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        self.assertEqual(str(doc.posting_date), self.today)
        self.assertTrue(doc.posting_time)

    def test_on_create_rate_for_base_currency(self):
        organization, box = _organization(self.base)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        self.assertEqual((doc.cash_box, doc.currency), (box, self.base))
        self.assertEqual((float(doc.exchange_rate), int(doc.exchange_multiplicity)), (1.0, 1))

    def test_on_create_cashier_from_cash_box(self):
        from beeone_app.tests.factories.payroll import make_employee

        organization, _box = _organization(self.base)
        cashier = make_employee(organization=organization).name
        frappe.db.set_value("Cash Box", {"organization": organization}, "cashier", cashier)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        self.assertEqual(doc.cashier, cashier)

    def test_on_create_under_roles(self):
        """The accountant and the cashier get the same defaults; a role without access gets no form."""
        from beeone_app.tests.factories.company import make_user

        currency = _foreign_currency(("2026-01-01", 40.0))
        organization, box = _organization(currency)
        for role in (ACCOUNTANT, CASHIER):
            with self.subTest(role=role):
                user = make_user(roles=[role]).name
                # a new user may already have its settings record
                _set_user_organization(user, organization)
                frappe.set_user(user)
                try:
                    doc = api.new_doc_defaults(DOCTYPE)
                finally:
                    frappe.set_user("Administrator")
                self.assertEqual((doc.organization, doc.cash_box, doc.currency), (organization, box, currency))
                self.assertEqual(doc.operation_kind, "supplier_payment")
                self.assertEqual(float(doc.exchange_rate), 40.0)
        stranger = make_user(roles=[STOREKEEPER]).name
        frappe.set_user(stranger)
        try:
            with self.assertRaises(frappe.PermissionError):
                api.new_doc_defaults(DOCTYPE)
        finally:
            frappe.set_user("Administrator")

    # ------------------------------------------------------------------ copy

    def test_copy_clears_name_and_id_document(self):
        currency = _foreign_currency(("2026-01-01", 40.0), (self.today, 42.0))
        original = self._supplier_document(
            currency=currency, rate=40.0, posting_date="2026-01-10", id_document="Договір 5", basis="Оплата рахунку",
        )
        duplicate = copy(original)
        self.assertFalse(duplicate.name, "the number of the copy is given at its first save")
        self.assertFalse(duplicate.id_document)
        self.assertEqual(duplicate.basis, "Оплата рахунку")
        self.assertEqual(str(duplicate.posting_date), self.today)
        self.assertEqual(float(duplicate.exchange_rate), 42.0)
        self.assertEqual(int(duplicate.exchange_multiplicity), 1)
        self.assertEqual(duplicate.operation_kind, "supplier_payment")
        self.assertEqual(duplicate.cash_box, original.cash_box)
        self.assertEqual(duplicate.organization, original.organization)

    # ------------------------------------------------------------------ date

    def test_date_change_recalculates_rate(self):
        currency = _foreign_currency(("2026-11-01", 40.0), ("2026-11-10", 41.5))
        organization, box = _organization(currency)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        doc.posting_date = "2026-11-01"
        change(doc, "posting_date", "2026-11-10")
        self.assertEqual(float(doc.exchange_rate), 41.5)
        self.assertEqual(int(doc.exchange_multiplicity), 1)
        change(doc, "posting_date", "2026-11-05")
        self.assertEqual(float(doc.exchange_rate), 40.0, "the last rate on or before the date")

    def test_date_change_asks_confirmation_when_rows_have_amounts(self):
        currency = _foreign_currency(("2026-01-15", 39.5), ("2026-02-01", 41.0))
        contract_currency = _foreign_currency(("2026-01-01", 20.0), ("2026-02-01", 25.0))
        doc = self._supplier_document(
            currency=currency, rate=39.5, posting_date="2026-01-20", contract_currency=contract_currency,
            settlement_rate=20.0, amounts=(100,),
        )
        self.assertEqual(_rows(doc)[0].payment_amount, 100)
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "posting_date", "2026-02-01")
        self.assertEqual(ctx.exception.text, CONFIRM_DATE)
        asked = _confirmed(doc, "posting_date", "2026-02-01")
        self.assertEqual(asked, [CONFIRM_DATE])
        self.assertEqual(float(doc.exchange_rate), 41.0)
        row = _rows(doc)[0]
        self.assertEqual(float(row.settlement_rate), 25.0)
        # А2: 100 × 41 / 25
        self.assertEqual(float(row.settlement_amount), 164.0)

    # ------------------------------------------------------------------ rate (А1)

    def test_base_currency_rate_is_one(self):
        doc = self._supplier_document(currency=self.base, rate=1)
        doc.exchange_rate = 7
        doc.exchange_multiplicity = 3
        _confirmed(doc, "posting_date", "2026-03-20")
        self.assertEqual((float(doc.exchange_rate), int(doc.exchange_multiplicity)), (1.0, 1))

    def test_rate_missing_error(self):
        missing = _foreign_currency()
        organization, box = _organization(missing)
        with self.assertRaises(frappe.ValidationError) as ctx:
            make_cash_payment(organization=organization, cash_box=box, posting_date="2026-01-01", exchange_rate=1,
                              operation_kind="other")
        self.assertIn(f"Не задано курс валюти {missing} на 2026-01-01", str(ctx.exception))

    def test_rate_before_date_is_found(self):
        """Counter-check of the error: a rate of an earlier date makes the same document valid."""
        currency = _foreign_currency(("2026-03-01", 40.0))
        organization, box = _organization(currency)
        doc = make_cash_payment(organization=organization, cash_box=box, posting_date="2026-03-10", exchange_rate=40,
                                operation_kind="other")
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    # ------------------------------------------------------------------ kind

    def test_operation_kind_sets_cash_flow_item(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_advance_holders=1, use_payroll=1)
        doc = make_cash_payment(operation_kind="other")
        for kind in ("supplier_payment", "customer_refund", "payroll", "advance_issue", "to_bank", "other"):
            with self.subTest(kind=kind):
                _confirmed(doc, "operation_kind", kind)
                self.assertEqual(doc.operation_kind, kind)
                self.assertEqual(doc.cash_flow_item, _expected_cash_flow_item(kind))

    def test_operation_kind_clears_foreign_fields(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_advance_holders=1)
        doc = self._supplier_document()
        self.assertTrue(doc.counterparty)
        _confirmed(doc, "operation_kind", "advance_issue")
        self.assertEqual(doc.operation_kind, "advance_issue")
        self.assertFalse(doc.counterparty)

    def test_operation_kind_clears_fields_of_other_kind(self):
        doc = make_cash_payment(operation_kind="other")
        self.assertTrue(doc.income_expense_item and doc.business_line)
        change(doc, "operation_kind", "to_bank")
        self.assertFalse(doc.income_expense_item)
        self.assertFalse(doc.business_line)

    def test_operation_kind_clears_table_with_confirmation(self):
        doc = self._supplier_document(amounts=(60, 40))
        self.assertEqual(len(_rows(doc)), 2)
        with self.assertRaises(NeedConfirmation):
            change(doc, "operation_kind", "to_bank")
        self.assertEqual(len(_rows(doc)), 2, "nothing is cleared before the confirmation")
        _confirmed(doc, "operation_kind", "to_bank")
        self.assertEqual(doc.operation_kind, "to_bank")
        self.assertEqual(_rows(doc), [])

    def test_operation_kind_without_rows_does_not_ask(self):
        doc = make_cash_payment(operation_kind="other")
        self.assertEqual(_rows(doc), [])
        change(doc, "operation_kind", "to_bank")
        self.assertEqual(doc.operation_kind, "to_bank")

    # ------------------------------------------------------------------ organization

    def test_organization_change_clears_cash_box_and_bank_account(self):
        from beeone_app.tests.factories.company import make_beeone_settings
        from beeone_app.tests.factories.payroll import make_payroll_statement

        make_beeone_settings(use_payroll=1)
        doc = make_cash_payment(operation_kind="to_bank")
        old_box = doc.cash_box
        self.assertTrue(doc.bank_account)
        doc.payroll_sheet = make_payroll_statement(organization=doc.organization).name
        other_org, other_box = _organization(self.base)
        _confirmed(doc, "organization", other_org)
        self.assertEqual(doc.organization, other_org)
        self.assertNotEqual(doc.cash_box, old_box)
        self.assertEqual(doc.cash_box, other_box, "the main cash box of the new organization")
        self.assertFalse(doc.bank_account)
        self.assertFalse(doc.payroll_sheet)

    def test_organization_change_clears_foreign_contracts(self):
        doc = self._supplier_document(amounts=(100,))
        old_contract = _rows(doc)[0].contract
        self.assertTrue(old_contract)
        other_org, other_box = _organization(self.base)
        _confirmed(doc, "organization", other_org)
        self.assertEqual(doc.cash_box, other_box)
        for row in _rows(doc):
            self.assertFalse(row.contract, "a contract of the old organization stays in the row")

    # ------------------------------------------------------------------ cash box and currency

    def test_cash_box_change_sets_currency_and_rate(self):
        from beeone_app.tests.factories.company import make_cash_box

        usd = _foreign_currency(("2026-03-01", 39.0), ("2026-03-14", 40.5))
        doc = self._supplier_document(currency=self.base, rate=1, posting_date="2026-03-15")
        usd_box = make_cash_box(organization=doc.organization, currency=usd).name
        _confirmed(doc, "cash_box", usd_box)
        self.assertEqual((doc.cash_box, doc.currency), (usd_box, usd))
        self.assertEqual((float(doc.exchange_rate), int(doc.exchange_multiplicity)), (40.5, 1))

    def test_cash_box_change_same_currency_does_not_ask(self):
        from beeone_app.tests.factories.company import make_cash_box

        doc = self._supplier_document(currency=self.base)
        second = make_cash_box(organization=doc.organization, currency=self.base).name
        change(doc, "cash_box", second)
        self.assertEqual((doc.cash_box, doc.currency), (second, self.base))
        self.assertEqual((float(doc.exchange_rate), int(doc.exchange_multiplicity)), (1.0, 1))

    def test_currency_is_read_only(self):
        self.assertTrue(frappe.get_meta(DOCTYPE).get_field("currency").read_only)
        doc = self._supplier_document(currency=self.base)
        other = _foreign_currency(("2026-01-01", 40.0))
        try:
            change(doc, "currency", other)
        except (frappe.ValidationError, frappe.PermissionError):
            pass
        self.assertEqual(doc.currency, self.base, "the currency changes only through the cash box")

    # ------------------------------------------------------------------ rate change (А2)

    def test_rate_change_recalculates_settlement_amount(self):
        currency = _foreign_currency(("2026-01-01", 40.0))
        contract_currency = _foreign_currency(("2026-01-01", 20.0))
        doc = self._supplier_document(
            currency=currency, rate=40.0, posting_date="2026-03-15", contract_currency=contract_currency,
            settlement_rate=20.0, amounts=(100,),
        )
        change(doc, "exchange_rate", 41.0)
        row = _rows(doc)[0]
        # А2: 100 × 41 / 20
        self.assertEqual(float(row.settlement_amount), 205.0)
        self.assertEqual(float(row.settlement_rate), 20.0)

    def test_rate_change_same_currency_keeps_settlement_amount(self):
        currency = _foreign_currency(("2026-01-01", 40.0))
        doc = self._supplier_document(currency=currency, rate=40.0, settlement_rate=40.0, amounts=(100,))
        change(doc, "exchange_rate", 41.0)
        self.assertEqual(float(_rows(doc)[0].settlement_amount), 100.0)
