# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-191: Opening Balance Entry — the «Дата» field and the shared algorithms А2–А5.

Single source of truth: docs/компанія/введення-початкових-залишків.md
Sections: Нумерація і дата; Підсумки документа; Поведінка полів › Шапка › Дата; Алгоритми А2, А3, А4, А5.

Specification vs environment (specification is not changed):
- currencies other than the accounting one are created fresh per test (unique codes), so the rate
  dates below cannot clash with rows already in the shared database;
- «automatically created main contract» (use_contracts off): no Counterparty code creates it yet,
  so the test creates the single contract itself and checks that А5 returns it, not a stub;
- the form emulator passes no previous value to handlers; messages are read from the message log.
"""

import importlib
import json

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import (
    make_currency,
    make_currency_rate,
    make_beeone_settings,
    make_opening_balance_entry,
    make_organization,
    opening_context,
)
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.products import make_item
from beeone_app.tests.forms import change, copy, new

DOCTYPE = "Opening Balance Entry"
UAH = "UAH"


class _Calc:
    """The calc module is imported on first use, so a missing module fails each test, not the discovery."""

    def __getattr__(self, name):
        module = importlib.import_module("beeone_app.company.doctype.opening_balance_entry.opening_balance_calc")
        return getattr(module, name)


calc = _Calc()


def _messages() -> list[str]:
    """Texts of the messages shown to the user since the last clear."""
    texts = []
    for entry in getattr(frappe.local, "message_log", None) or []:
        if isinstance(entry, str):
            try:
                entry = json.loads(entry)
            except ValueError:
                entry = {"message": entry}
        texts.append(str(entry.get("message", "")))
    return texts


def _usd(rates: dict[str, float] | None = None) -> str:
    """A fresh foreign currency with rates {date: rate}; returns its code."""
    code = make_currency().name
    for rate_date, rate in (rates or {}).items():
        make_currency_rate(currency=code, rate_date=rate_date, rate=rate, multiplicity=1)
    return code


def _start_date(value):
    """Set accounting_start_date directly (the field is mandatory on save, «reset» is a database state)."""
    from beeone_app.company.settings import clear_settings_cache

    opening_context()
    frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", value)
    clear_settings_cache()


def _contract(kind: str, **values):
    values.setdefault("settlement_currency", UAH)
    return make_counterparty_contract(contract_kind=kind, **values)


class TestKom191OpeningBalanceDateAndAlgorithms(HiveFirmTestCase):
    # ------------------------------------------------------------------ А2

    def test_accounting_amount_rounding(self):
        self.assertEqual(calc.accounting_amount(100, 41.5, 1), 4150.00)
        self.assertEqual(calc.accounting_amount(100, 41.5, 10), 415.00)
        self.assertEqual(calc.accounting_amount(10.01, 1.005, 1), 10.06)

    def test_accounting_amount_accounting_currency(self):
        self.assertEqual(calc.accounting_amount(250.55, 1, 1), 250.55)

    # ------------------------------------------------------------------ А3

    def test_rate_on_accounting_currency(self):
        opening_context()
        self.assertEqual(calc.rate_on(UAH, "2026-01-31"), (1, 1))

    def test_rate_on_last_rate_not_after_date(self):
        opening_context()
        usd = _usd({"2026-01-20": 41.0, "2026-02-05": 42.0})
        self.assertEqual(calc.rate_on(usd, "2026-01-31"), (41.0, 1))
        self.assertEqual(calc.rate_on(usd, "2026-02-05"), (42.0, 1))

    def test_rate_on_missing_returns_none(self):
        opening_context()
        eur = _usd()
        self.assertIsNone(calc.rate_on(eur, "2026-01-31"))

    # ------------------------------------------------------------------ А5

    def test_main_contract_customer(self):
        opening_context()
        make_beeone_settings(use_contracts=1)
        org1, org2 = make_organization().name, make_organization().name
        party = make_counterparty(is_customer=1)
        young = _contract("with_customer", counterparty=party.name, organization=org1)
        old = _contract("with_customer", counterparty=party.name, organization=org1)
        other = _contract("with_customer", counterparty=party.name, organization=org2)
        frappe.db.set_value("Counterparty Contract", young.name, "creation", "2026-06-01 10:00:00")
        frappe.db.set_value("Counterparty Contract", old.name, "creation", "2026-01-01 10:00:00")
        frappe.db.set_value("Counterparty Contract", other.name, "creation", "2025-01-01 10:00:00")
        self.assertEqual(calc.main_contract(party.name, org1, "customer"), old.name)
        self.assertEqual(calc.main_contract(party.name, org2, "customer"), other.name)

    def test_main_contract_skips_foreign_currency(self):
        opening_context()
        make_beeone_settings(use_contracts=1, use_multi_currency=1)
        org = make_organization().name
        party = make_counterparty(is_customer=1)
        _contract("with_customer", counterparty=party.name, organization=org, settlement_currency=_usd())
        self.assertIsNone(calc.main_contract(party.name, org, "customer"))

    def test_main_contract_without_use_contracts(self):
        opening_context()
        make_beeone_settings(use_contracts=0, use_multi_currency=1)
        org = make_organization().name
        party = make_counterparty(is_customer=1)
        main = _contract("with_customer", counterparty=party.name, organization=org)
        _contract("with_customer", counterparty=party.name, organization=org, settlement_currency=_usd())
        self.assertEqual(calc.main_contract(party.name, org, "customer"), main.name)

    def test_main_contract_kind_commission(self):
        opening_context()
        make_beeone_settings(use_contracts=1)
        org = make_organization().name
        party = make_counterparty(is_customer=1)
        agent = _contract("with_commission_agent", counterparty=party.name, organization=org)
        consignor = _contract("with_consignor", counterparty=party.name, organization=org)
        supplier = _contract("with_supplier", counterparty=party.name, organization=org)
        self.assertEqual(calc.main_contract(party.name, org, "commission_out"), agent.name)
        self.assertEqual(calc.main_contract(party.name, org, "commission_in"), consignor.name)
        self.assertEqual(calc.main_contract(party.name, org, "supplier"), supplier.name)

    # ------------------------------------------------------------------ А4

    def _doc(self, kind: str, **tables):
        opening_context()
        doc = new(DOCTYPE, operation_kind=kind)
        for table, rows in tables.items():
            for row in rows:
                doc.append(table, row)
        return doc

    def test_document_amount_inventory(self):
        doc = self._doc("inventory", inventory=[{"amount": 100.00}, {"amount": 250.50}])
        calc.recalc_document_amount(doc)
        self.assertEqual(doc.document_amount, 350.50)

    def test_document_amount_cash_uses_accounting_amount(self):
        doc = self._doc("cash", cash=[{"currency": "USD", "amount": 100, "exchange_rate": 41,
                                       "exchange_multiplicity": 1, "amount_accounting": 4100.00}])
        calc.recalc_document_amount(doc)
        self.assertEqual(doc.document_amount, 4100.00)

    def test_document_amount_assets_uses_initial_cost(self):
        doc = self._doc("fixed_assets", fixed_assets=[{"initial_cost": 10000.00,
                                                       "accumulated_depreciation": 2500.00}])
        calc.recalc_document_amount(doc)
        self.assertEqual(doc.document_amount, 10000.00)

    def test_document_amount_settlements_abs(self):
        doc = self._doc("customer_settlements",
                        customer_settlements=[{"amount": 1000.00}, {"amount": -300.00}])
        calc.recalc_document_amount(doc)
        self.assertEqual(doc.document_amount, 1300.00)

    def test_document_amount_ignores_other_tables(self):
        doc = self._doc("inventory", inventory=[{"amount": 100.00}],
                        cash=[{"currency": UAH, "amount": 500, "amount_accounting": 500}])
        calc.recalc_document_amount(doc)
        self.assertEqual(doc.document_amount, 100.00)

    def test_document_amount_commission_uses_commission_stock(self):
        doc = self._doc("commission_out", commission_stock=[{"amount": 70.25}, {"amount": 10.00}],
                        inventory=[{"amount": 999.00}])
        calc.recalc_document_amount(doc)
        self.assertEqual(doc.document_amount, 80.25)

    def test_totals_recomputed_on_server_insert(self):
        item = make_item()
        doc = make_opening_balance_entry(
            document_amount=1,
            inventory=[{"item": item.name, "qty": 1, "conversion_factor": 1, "price": 100.00, "amount": 100.00}],
        )
        self.assertEqual(doc.document_amount, 100.00)
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "document_amount"), 100.00)

    # ------------------------------------------------------------------ date defaults

    def test_default_date_before_accounting_start(self):
        _start_date("2026-02-01")
        doc = new(DOCTYPE)
        self.assertEqual(str(doc.posting_date), "2026-01-31")
        self.assertEqual(str(doc.posting_time), "23:59:59")

    def test_default_date_without_start_date(self):
        _start_date(None)
        with self.on_date("2026-03-15"):
            doc = new(DOCTYPE)
        self.assertEqual(str(doc.posting_date), "2026-03-15")

    def test_copy_keeps_date(self):
        _start_date("2026-02-01")
        source = new(DOCTYPE)
        source.posting_date, source.posting_time = "2026-01-15", "10:20:30"
        _start_date("2026-03-01")
        copied = copy(source)
        self.assertEqual(str(copied.posting_date), "2026-01-15")
        self.assertEqual(str(copied.posting_time), "10:20:30")

    # ------------------------------------------------------------------ date change

    def _cash_doc(self, currency: str, rate: float, posting_date="2026-01-31"):
        opening_context()
        doc = new(DOCTYPE, operation_kind="cash", posting_date=posting_date)
        doc.append("cash", {"cash_type": "cash", "currency": currency, "amount": 100,
                            "exchange_rate": rate, "exchange_multiplicity": 1,
                            "amount_accounting": round(100 * rate, 2)})
        return doc

    def test_date_change_rereads_rates(self):
        usd = _usd({"2026-01-20": 41.0, "2026-02-05": 42.0})
        doc = self._cash_doc(usd, 41)
        change(doc, "posting_date", "2026-02-10")
        row = doc.cash[0]
        self.assertEqual(row.exchange_rate, 42)
        self.assertEqual(row.exchange_multiplicity, 1)
        self.assertEqual(row.amount_accounting, 4200.00)
        self.assertEqual(doc.document_amount, 4200.00)

    def test_date_change_rereads_settlement_amount(self):
        usd = _usd({"2026-01-20": 41.0, "2026-02-05": 42.0})
        opening_context()
        doc = new(DOCTYPE, operation_kind="customer_settlements", posting_date="2026-01-31")
        doc.append("customer_settlements", {"currency": usd, "exchange_rate": 41, "exchange_multiplicity": 1,
                                            "amount_currency": 10, "amount": 410})
        change(doc, "posting_date", "2026-02-10")
        row = doc.customer_settlements[0]
        self.assertEqual(row.exchange_rate, 42)
        self.assertEqual(row.amount, 420.00)
        self.assertEqual(doc.document_amount, 420.00)

    def test_date_change_missing_rate_warns(self):
        usd = _usd({"2026-01-20": 41.0})
        doc = self._cash_doc(usd, 41)
        frappe.clear_messages()
        change(doc, "posting_date", "2025-01-01")
        row = doc.cash[0]
        self.assertFalse(row.exchange_rate)
        self.assertFalse(row.exchange_multiplicity)
        self.assertIn(f"Не встановлено курс валюти «{usd}» на 01.01.2025", _messages())

    def test_date_change_accounting_currency_rows_unchanged(self):
        doc = self._cash_doc(UAH, 1)
        frappe.clear_messages()
        change(doc, "posting_date", "2026-02-10")
        row = doc.cash[0]
        self.assertEqual(row.exchange_rate, 1)
        self.assertEqual(row.exchange_multiplicity, 1)
        self.assertEqual(row.amount_accounting, 100.00)
        self.assertEqual(_messages(), [])

    def test_posting_time_change_does_not_reread_rates(self):
        usd = _usd({"2026-01-20": 41.0, "2026-02-05": 42.0})
        doc = self._cash_doc(usd, 41)
        change(doc, "posting_time", "12:00:00")
        self.assertEqual(doc.cash[0].exchange_rate, 41)
