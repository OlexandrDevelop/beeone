# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-105: Cash Receipt (Надходження в касу) — table «Розшифровка платежу»: тип розрахунків, курс, кратність, сума
розрахунків, сума платежу, ставка ПДВ, ПДВ; totals of the document.

Source of truth: docs/гроші/надходження-в-касу.md («Табличні частини», «Підсумки документа», «Поведінка полів › ТЧ
Розшифровка платежу › Тип розрахунків … ПДВ», алгоритми А2, А3, А5).

Choices fixed by the tests (the task text is silent or conflicts with the docs):
- the pure functions live in ``beeone_app/money/amounts.py``: ``settlement_amount(payment, rate, mult, srate, smult)``,
  ``settlement_rate_back(payment, rate, mult, settlement_amount, smult)`` (the argument order follows the formula of А2:
  ``payment × rate / mult / settlement_amount × smult``), ``vat_amount(payment, rate_percent)``,
  ``split_debt_advance(payment, debt)``; the task text writes ``split_debt_advance(row)`` in one test and
  ``split_debt_advance(payment, debt)`` in the list of functions: the pure form (payment, debt) is used, it returns
  ``[("debt", x), ("advance", y)]`` without the empty parts;
- the rounding of the amounts is half-up to 0.01 (checked on values that float ``round`` rounds the other way);
- a row handler is registered as ``payment_details.<field>`` (``api.field_changed``), rows are changed with
  ``change_row``;
- «лише читання» of ``settlement_amount`` (same currencies), ``settlement_type`` (mode «за договором») and ``vat_amount``
  is checked as the server behaviour: a typed value is put back by the handler (the child schema is outside the write
  set of the task); ``vat_amount`` also has ``read_only`` in the schema;
- the rate of the VAT is read from «VAT Rate» (``rate`` for ``taxable``; ``exempt`` / ``not_object`` give 0);
- the debt by a contract «за договором» is the sum of «Customer Settlements» ``amount_currency`` of type «debt» by the
  contract (registers are not touched by this task, the split itself is the pure function; the row shows ``debt``).

Deferred, because the objects they need do not exist (no stubs): the visibility of the columns of the settlement rate
and of the VAT rate (there is no form-metadata API for the contract currency and the functional option
``use_vat_accounting``; the child schema has no ``depends_on``); the default ``vat_rate`` from ``default_vat_rate`` of
the contract / the order (neither «Counterparty Contract» nor «Customer Order» has this field); the split of the row
into two register records at posting (GRO-110).
"""

import json
from pathlib import Path

import frappe

from beeone_app.core import forms
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.forms import change, change_row, copy, new

DOCTYPE = "Cash Receipt"
TABLE = "payment_details"
DATE = "2026-03-15"
CHILD_JSON = Path(__file__).resolve().parents[2] / "money/doctype/cash_receipt_payment_detail/cash_receipt_payment_detail.json"


def _factory(module, name):
    try:
        import importlib

        return getattr(importlib.import_module(f"beeone_app.tests.factories.{module}"), name)
    except (ImportError, AttributeError) as exc:
        raise AssertionError(f"Factory {name} is missing") from exc


def make_cash_receipt(**values):
    return _factory("money", "make_cash_receipt")(**values)


def _amounts():
    try:
        import importlib

        return importlib.import_module("beeone_app.money.amounts")
    except ImportError as exc:
        raise AssertionError("beeone_app/money/amounts.py is missing") from exc


def _base_currency():
    """The accounting currency; set to UAH when the stack has none."""
    from beeone_app.company.settings import get_setting
    from beeone_app.tests.factories.company import make_currency, make_beeone_settings

    base = get_setting("accounting_currency")
    if not base:
        base = make_currency("UAH").name
        make_beeone_settings(accounting_currency=base, accounting_start_date="2026-01-01")
    return base


def _organization(currency):
    """(organization, its only cash box) of the currency."""
    from beeone_app.tests.factories.company import make_cash_box, make_organization

    organization = make_organization().name
    # the first organization of an empty database gets «Основна каса» (KOM-080): the test box is the only one
    frappe.db.delete("Cash Box", {"organization": organization})
    box = make_cash_box(organization=organization, currency=currency).name
    return organization, box


def _set_user_organization(user, organization):
    from beeone_app.tests.factories.company import make_user_default

    if frappe.db.exists("User Default", user):
        doc = frappe.get_doc("User Default", user)
        doc.organization = organization
        doc.save(ignore_permissions=True)
    else:
        make_user_default(user=user, organization=organization)


def _vat(kind="taxable", rate=20):
    """The VAT rate of the kind and the percent: the existing one or a new one."""
    from beeone_app.tests.factories.products import make_vat_rate

    found = frappe.db.get_value("VAT Rate", {"vat_kind": kind, "rate": rate, "disabled": 0}, "name")
    return found or make_vat_rate(vat_kind=kind, rate=rate).name


def _row(**values):
    """A new plain row of the table with no links; amounts are 0 unless given."""
    row = {
        "settlement_type": "debt",
        "settlement_rate": 1,
        "settlement_multiplicity": 1,
        "payment_amount": 0,
        "settlement_amount": 0,
        "vat_amount": 0,
    }
    row.update(values)
    return row


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _num(value):
    return float(value or 0)


class TestGro105CashReceiptRowsAmounts(HiveFirmTestCase):
    """Behaviour of the columns Тип розрахунків … ПДВ of the Cash Receipt rows and of the totals."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        self.base = _base_currency()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_contracts=1, plan_payment_in_orders=1, use_vat_accounting=1)
        # the settings cache survives the rollback of the test
        self.addCleanup(clear_settings_cache)

    # ------------------------------------------------------------------ helpers

    def _counterparty(self, kind="customer_payment"):
        from beeone_app.tests.factories.counterparties import make_counterparty

        return make_counterparty(
            is_customer=int(kind == "customer_payment"), is_supplier=int(kind == "supplier_refund")
        ).name

    def _contract(self, counterparty, organization, **values):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        values.setdefault("settlement_currency", self.base)
        return make_counterparty_contract(
            counterparty=counterparty, organization=organization, contract_kind="with_customer", **values
        ).name

    def _document(self, currency=None, rate=None, multiplicity=1):
        """A new unsaved customer payment of a fresh organization whose cash box has the currency (the base one by
        default); a rate of a foreign currency is registered on DATE. Returns (document, counterparty)."""
        from beeone_app.tests.factories.company import make_currency_rate

        currency = currency or self.base
        if rate is not None:
            make_currency_rate(currency=currency, rate_date=DATE, rate=rate, multiplicity=multiplicity)
        organization, box = _organization(currency)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        self.assertEqual((doc.organization, doc.cash_box), (organization, box))
        change(doc, "posting_date", DATE)
        doc.counterparty = self._counterparty()
        return doc

    def _foreign_currency(self, rate, multiplicity=1):
        from beeone_app.tests.factories.company import enable_options, make_currency, make_currency_rate

        # a cash box or a contract in another currency needs the accounting in currencies (KOM-080, KNT-021)
        enable_options("use_multi_currency")
        currency = make_currency().name
        make_currency_rate(currency=currency, rate_date=DATE, rate=rate, multiplicity=multiplicity)
        return currency

    def _cross_document(self, doc_rate=40, contract_rate=44, contract_multiplicity=1):
        """A document in a foreign currency and a row of a contract in another foreign currency; the contract is set
        (the handler of GRO-104 fills the rate of the settlement). Returns (document, contract)."""
        doc_currency = self._foreign_currency(doc_rate)
        contract_currency = self._foreign_currency(contract_rate, contract_multiplicity)
        doc = self._document(doc_currency)
        self.assertEqual((_num(doc.exchange_rate), int(doc.exchange_multiplicity)), (float(doc_rate), 1))
        contract = self._contract(doc.counterparty, doc.organization, settlement_currency=contract_currency)
        doc.append(TABLE, _row(contract=contract))
        change_row(doc, TABLE, 0, "contract", contract)
        return doc, contract

    def _plain_document(self, payment=0, vat_rate=None):
        """A document in the base currency with one row of a contract in the base currency."""
        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization)
        values = {"contract": contract}
        if vat_rate:
            values["vat_rate"] = vat_rate
        doc.append(TABLE, _row(**values))
        if payment:
            change_row(doc, TABLE, 0, "payment_amount", payment)
        return doc

    # ------------------------------------------------------------------ pure functions (А2, А3, А5)

    def test_amounts_settlement_amount_half_up(self):
        amounts = _amounts()
        self.assertEqual(float(amounts.settlement_amount(110, 40, 1, 44, 1)), 100.00)
        self.assertEqual(float(amounts.settlement_amount(100, 40, 1, 4.5, 10)), 8888.89)
        # 1 / 8 = 0.125: half-up gives 0.13, float round gives 0.12
        self.assertEqual(float(amounts.settlement_amount(1, 1, 8, 1, 1)), 0.13)

    def test_amounts_settlement_rate_back(self):
        amounts = _amounts()
        self.assertAlmostEqual(float(amounts.settlement_rate_back(110, 40, 1, 120, 1)), 36.6667, delta=0.00005)

    def test_amounts_vat_amount(self):
        amounts = _amounts()
        self.assertEqual(float(amounts.vat_amount(1200, 20)), 200.00)
        self.assertEqual(float(amounts.vat_amount(100, 20)), 16.67)
        self.assertEqual(float(amounts.vat_amount(1200, 0)), 0)
        # 2.25 × 100 / 200 = 1.125: half-up gives 1.13, float round gives 1.12
        self.assertEqual(float(amounts.vat_amount(2.25, 100)), 1.13)

    def test_amounts_split_debt_advance(self):
        amounts = _amounts()
        self.assertEqual(
            [(kind, float(part)) for kind, part in amounts.split_debt_advance(1000, 700)],
            [("debt", 700.0), ("advance", 300.0)],
        )
        self.assertEqual(
            [(kind, float(part)) for kind, part in amounts.split_debt_advance(1000, 0)], [("advance", 1000.0)]
        )
        self.assertEqual(
            [(kind, float(part)) for kind, part in amounts.split_debt_advance(500, 700)], [("debt", 500.0)]
        )
        self.assertEqual(
            [(kind, float(part)) for kind, part in amounts.split_debt_advance(500, -20)], [("advance", 500.0)]
        )

    # ------------------------------------------------------------------ А2: сума розрахунків

    def test_payment_amount_recalculates_row(self):
        # the base currency of the document and of the contract
        doc = self._plain_document()
        change_row(doc, TABLE, 0, "payment_amount", 1000)
        row = _rows(doc)[0]
        self.assertEqual(_num(row.settlement_amount), 1000.00)
        self.assertEqual(_num(row.settlement_rate), _num(doc.exchange_rate))
        # a foreign currency of the document and of the contract: the rate of the document is the settlement rate
        currency = self._foreign_currency(40)
        doc = self._document(currency)
        contract = self._contract(doc.counterparty, doc.organization, settlement_currency=currency)
        doc.append(TABLE, _row(contract=contract))
        change_row(doc, TABLE, 0, "payment_amount", 1000)
        row = _rows(doc)[0]
        self.assertEqual(_num(row.settlement_amount), 1000.00)
        self.assertEqual((_num(row.settlement_rate), int(row.settlement_multiplicity)), (40.0, 1))
        self.assertEqual(_num(doc.document_amount), 1000.00)

    def test_a2_cross_currency(self):
        doc, contract = self._cross_document(doc_rate=40, contract_rate=44)
        change_row(doc, TABLE, 0, "payment_amount", 110)
        row = _rows(doc)[0]
        self.assertEqual((_num(row.settlement_rate), int(row.settlement_multiplicity)), (44.0, 1))
        self.assertEqual(_num(row.settlement_amount), round(110 * 40 / 44, 2))
        self.assertEqual(_num(row.settlement_amount), 100.00)

    def test_a2_multiplicity(self):
        doc, contract = self._cross_document(doc_rate=40, contract_rate=4.5, contract_multiplicity=10)
        row = _rows(doc)[0]
        self.assertEqual((_num(row.settlement_rate), int(row.settlement_multiplicity)), (4.5, 10))
        change_row(doc, TABLE, 0, "payment_amount", 100)
        # 100 × 40 / (4.5 / 10)
        self.assertEqual(_num(_rows(doc)[0].settlement_amount), 8888.89)

    def test_a2_reverse_on_settlement_amount_change(self):
        doc, contract = self._cross_document(doc_rate=40, contract_rate=44)
        change_row(doc, TABLE, 0, "payment_amount", 110)
        self.assertEqual(_num(doc.document_amount), 110.00)
        change_row(doc, TABLE, 0, "settlement_amount", 120)
        row = _rows(doc)[0]
        self.assertAlmostEqual(_num(row.settlement_rate), 36.6667, delta=0.00005)
        self.assertEqual(_num(row.settlement_amount), 120.00)
        self.assertEqual(_num(row.payment_amount), 110.00)
        self.assertEqual(_num(doc.document_amount), 110.00, "document_amount is not changed by the reverse calculation")

    def test_settlement_rate_change_recalculates_amount(self):
        doc, contract = self._cross_document(doc_rate=40, contract_rate=44)
        change_row(doc, TABLE, 0, "payment_amount", 110)
        change_row(doc, TABLE, 0, "settlement_rate", 50)
        self.assertEqual(_num(_rows(doc)[0].settlement_amount), round(110 * 40 / 50, 2))
        change_row(doc, TABLE, 0, "settlement_multiplicity", 10)
        # 110 × 40 / (50 / 10)
        self.assertEqual(_num(_rows(doc)[0].settlement_amount), 880.00)

    def test_settlement_amount_editable_only_for_different_currencies(self):
        # the same currencies: the typed amount is put back
        doc = self._plain_document(payment=500)
        change_row(doc, TABLE, 0, "settlement_amount", 7)
        row = _rows(doc)[0]
        self.assertEqual(_num(row.settlement_amount), 500.00)
        self.assertEqual(_num(row.payment_amount), 500.00)
        # different currencies: the typed amount is kept
        doc, contract = self._cross_document()
        change_row(doc, TABLE, 0, "payment_amount", 110)
        change_row(doc, TABLE, 0, "settlement_amount", 120)
        self.assertEqual(_num(_rows(doc)[0].settlement_amount), 120.00)

    # ------------------------------------------------------------------ А3: тип розрахунків

    def test_a3_split_by_contract_mode(self):
        from beeone_app.tests.factories.settlements import make_customer_settlements_row

        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization, settlement_mode="by_contract")
        make_customer_settlements_row(doc.counterparty, contract, 700)
        doc.append(TABLE, _row(contract=contract, settlement_type="advance"))
        change_row(doc, TABLE, 0, "payment_amount", 1000)
        # the split is calculated at the posting; until then the row shows «Борг»
        self.assertEqual(_rows(doc)[0].settlement_type, "debt")
        self.assertEqual(
            [(kind, float(part)) for kind, part in _amounts().split_debt_advance(1000, 700)],
            [("debt", 700.0), ("advance", 300.0)],
        )

    def test_a3_no_debt_all_advance(self):
        self.assertEqual(
            [(kind, float(part)) for kind, part in _amounts().split_debt_advance(1000, 0)], [("advance", 1000.0)]
        )

    def test_a3_document_mode_debt_type_editable(self):
        from beeone_app.tests.factories.sales import make_invoice_for_payment, make_sales_shipment

        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization, settlement_mode="by_documents")
        values = {
            "organization": doc.organization,
            "counterparty": doc.counterparty,
            "contract": contract,
            "currency": self.base,
        }
        shipment = make_sales_shipment(**values).name
        invoice = make_invoice_for_payment(**values).name
        doc.append(
            TABLE,
            _row(
                contract=contract,
                settlement_document_type="Sales Shipment",
                settlement_document=shipment,
                invoice_type="Sales Invoice for Payment",
                invoice=invoice,
            ),
        )
        change_row(doc, TABLE, 0, "settlement_type", "advance")
        row = _rows(doc)[0]
        self.assertEqual(row.settlement_type, "advance", "the type is editable in the mode «за розрахунковими документами»")
        self.assertFalse(row.settlement_document, "«Аванс» clears the settlement document")
        self.assertEqual(row.invoice, invoice, "«Аванс» keeps the invoice")

    def test_settlement_type_readonly_in_contract_mode(self):
        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization, settlement_mode="by_contract")
        doc.append(TABLE, _row(contract=contract, payment_amount=100, settlement_amount=100))
        change_row(doc, TABLE, 0, "settlement_type", "advance")
        self.assertEqual(_rows(doc)[0].settlement_type, "debt")

    # ------------------------------------------------------------------ А5: ПДВ

    def test_vat_a5_20_percent(self):
        doc = self._plain_document(payment=1200, vat_rate=_vat("taxable", 20))
        self.assertEqual(_num(_rows(doc)[0].vat_amount), 200.00)

    def test_vat_a5_rounding(self):
        doc = self._plain_document(payment=100, vat_rate=_vat("taxable", 20))
        self.assertEqual(_num(_rows(doc)[0].vat_amount), 16.67)

    def test_vat_zero_and_exempt(self):
        for kind, rate in (("taxable", 0), ("exempt", 0), ("not_object", 0)):
            with self.subTest(kind=kind, rate=rate):
                doc = self._plain_document(payment=1200, vat_rate=_vat(kind, rate))
                self.assertEqual(_num(_rows(doc)[0].vat_amount), 0)

    def test_vat_rate_change_recalculates_vat(self):
        doc = self._plain_document(payment=1200, vat_rate=_vat("taxable", 20))
        self.assertEqual(_num(_rows(doc)[0].vat_amount), 200.00)
        change_row(doc, TABLE, 0, "vat_rate", _vat("taxable", 7))
        self.assertEqual(_num(_rows(doc)[0].vat_amount), 78.50)
        self.assertEqual(_num(doc.total_vat), 78.50)

    def test_vat_amount_readonly_and_bounds(self):
        fields = {f["fieldname"]: f for f in json.loads(CHILD_JSON.read_text(encoding="utf-8"))["fields"]}
        self.assertTrue(fields["vat_amount"].get("read_only"))
        doc = self._plain_document(payment=1200, vat_rate=_vat("taxable", 20))
        # a typed value is put back
        change_row(doc, TABLE, 0, "vat_amount", 999)
        self.assertEqual(_num(_rows(doc)[0].vat_amount), 200.00)
        # 0 <= VAT <= payment for every rate and amount
        for kind, rate in (("taxable", 20), ("taxable", 7), ("taxable", 14), ("taxable", 0), ("exempt", 0)):
            vat = _vat(kind, rate)
            for payment in (0.01, 1, 33.33, 1200):
                with self.subTest(rate=rate, kind=kind, payment=payment):
                    change_row(doc, TABLE, 0, "vat_rate", vat)
                    change_row(doc, TABLE, 0, "payment_amount", payment)
                    value = _num(_rows(doc)[0].vat_amount)
                    self.assertGreaterEqual(value, 0)
                    self.assertLessEqual(value, payment)

    # ------------------------------------------------------------------ підсумки документа

    def _two_rows_document(self):
        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization)
        vat = _vat("taxable", 20)
        for amount in (1200, 600):
            doc.append(TABLE, _row(contract=contract, vat_rate=vat))
        change_row(doc, TABLE, 0, "payment_amount", 1200)
        change_row(doc, TABLE, 1, "payment_amount", 600)
        return doc

    def test_document_total_and_vat_total(self):
        doc = self._two_rows_document()
        self.assertEqual([_num(row.vat_amount) for row in _rows(doc)], [200.00, 100.00])
        self.assertEqual(_num(doc.document_amount), 1800.00)
        self.assertEqual(round(_num(doc.total_vat), 2), 300.00)

    def test_totals_recalc_on_row_delete(self):
        doc = self._two_rows_document()
        doc.remove(_rows(doc)[1])
        forms.recalculate_totals(doc)
        self.assertEqual(_num(doc.document_amount), 1200.00)
        self.assertEqual(round(_num(doc.total_vat), 2), 200.00)

    def test_server_insert_recalculates_totals(self):
        organization, box = _organization(self.base)
        counterparty = self._counterparty()
        contract = self._contract(counterparty, organization)
        vat = _vat("taxable", 20)
        rows = [
            _row(contract=contract, payment_amount=1200, settlement_amount=1200, vat_rate=vat, vat_amount=200),
            _row(contract=contract, payment_amount=600, settlement_amount=600, vat_rate=vat, vat_amount=100),
        ]
        doc = make_cash_receipt(
            organization=organization, cash_box=box, counterparty=counterparty, payment_details=rows, document_amount=1
        )
        doc.reload()
        self.assertEqual(_num(doc.document_amount), 1800.00)
        forms.recalculate_totals(doc)
        self.assertEqual(round(_num(doc.total_vat), 2), 300.00)

    # ------------------------------------------------------------------ copy

    def test_copy_recalculates_vat(self):
        from beeone_app.tests.factories.company import make_currency_rate

        doc_currency = self._foreign_currency(40)
        contract_currency = self._foreign_currency(44)
        today = frappe.utils.today()
        make_currency_rate(currency=doc_currency, rate_date=today, rate=50, multiplicity=1)
        make_currency_rate(currency=contract_currency, rate_date=today, rate=55, multiplicity=1)
        organization, box = _organization(doc_currency)
        counterparty = self._counterparty()
        contract = self._contract(counterparty, organization, settlement_currency=contract_currency)
        row = _row(
            contract=contract,
            payment_amount=1100,
            settlement_rate=44,
            settlement_amount=1000,
            vat_rate=_vat("taxable", 20),
            vat_amount=0,
        )
        original = make_cash_receipt(
            organization=organization, cash_box=box, counterparty=counterparty, payment_details=[row], exchange_rate=40
        )
        duplicate = copy(original)
        self.assertEqual(_num(duplicate.exchange_rate), 50.0)
        new_row = _rows(duplicate)[0]
        self.assertEqual(_num(new_row.settlement_rate), 55.0)
        self.assertEqual(_num(new_row.settlement_amount), round(1100 * 50 / 55, 2))
        self.assertEqual(_num(new_row.vat_amount), 183.33)
        self.assertEqual(round(_num(duplicate.total_vat), 2), 183.33)
