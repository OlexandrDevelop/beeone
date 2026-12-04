# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-104: Cash Receipt (Надходження в касу) — table «Розшифровка платежу»: №, договір, замовлення, документ
розрахунків, рахунок на оплату.

Source of truth: docs/гроші/надходження-в-касу.md («Табличні частини», «Поведінка полів › ТЧ Розшифровка платежу ›
№, Договір, Замовлення, Документ розрахунків, Рахунок на оплату», А2, А3), docs/02-перелік-обʼєктів.md (identifiers
of the documents).

Choices fixed by the tests (the task text is silent or conflicts with the docs):
- the task text names the DocTypes ``Purchase Order``, ``Sales Invoice``, ``Work Completion Act``; the docs
  (docs/02-перелік-обʼєктів.md) name them ``Supplier Order``, ``Sales Shipment``, ``Service Act``; the tests follow the
  docs and use the DocTypes that exist in the schema of the row (``Customer Order`` / ``Supplier Order``,
  ``Sales Shipment``, ``Sales Invoice for Payment`` / ``Supplier Invoice for Payment``);
- a row handler is registered as ``payment_details.<field>`` (``api.field_changed``), the rows are changed with
  ``change_row``;
- a new row is created by typing ``document_amount`` into a document without rows (GRO-103 creates the same way the
  first row of a counterparty): that row gets the only contract of the counterparty in the organization by the kind of
  the document;
- the «повідомлення користувачу» of the contract change is a ``frappe.msgprint`` (``frappe.local.message_log``);
- the type of the order / the invoice of a row is taken from the kind of the document when only the link is changed:
  customer_payment → ``Customer Order`` / ``Sales Invoice for Payment``, supplier_refund → ``Supplier Order`` /
  ``Supplier Invoice for Payment``;
- the balance by an order is the sum of ``amount_currency`` of «Payment Calendar» by ``planning_document``, by a
  settlement document — the sum of «Customer Settlements» ``amount_currency`` of type «debt» by the document, by an
  invoice — the sum of «Invoices for Payment Register» by the invoice;
- after the contract changes, ``settlement_type`` of a row of a contract «за договором» is «debt» (until the posting
  splits the row, А3).

Deferred, because the objects they need do not exist (no stubs): the default of the contract from ``main_contract`` of
the counterparty (the Counterparty schema has no such field); the substitution of the only contract «Основний» when
``use_contracts`` is off, the visibility of the columns by ``use_contracts``, by the setting of the orders and the
read-only state of ``settlement_document`` by ``settlement_mode`` (there is no form-metadata API for functional
options and no read-only-by-mode rule in the schema); the defaults of a row entered on a basis (``fill_from_basis`` of
GRO-115); the wrappers ``beeone_app/money/settlements_lookup.py`` are not imported by the tests: the balances are
checked through the behaviour of the rows. The schema of the row lists the option ``Work Completion Act`` for
``settlement_document_type`` where the docs have ``Service Act``: it is reported in the handoff, the child schema is
outside the write set of the task.
"""

import frappe

from beeone_app.core import api
from beeone_app.core.forms import NeedConfirmation
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.forms import change, change_row, copy, new

DOCTYPE = "Cash Receipt"
TABLE = "payment_details"
CASHIER = "Касир"
ACCOUNTANT = "Бухгалтер-обліковець"
STOREKEEPER = "Комірник"
DATE = "2026-03-15"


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


def _confirmed(doc, fieldname, value):
    """Change a field and answer every confirmation the handlers ask."""
    keys = []
    for _ in range(6):
        try:
            if keys:
                api.field_changed(doc, fieldname, confirmed=list(keys))
            else:
                change(doc, fieldname, value)
            return
        except NeedConfirmation as ex:
            keys.append(ex.key)
    raise AssertionError(f"the confirmations of {fieldname} do not end")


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


class TestGro104CashReceiptRowsLinks(HiveFirmTestCase):
    """Behaviour of the columns № / Договір / Замовлення / Документ розрахунків / Рахунок of the Cash Receipt rows."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        self.base = _base_currency()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_contracts=1, plan_payment_in_orders=1)
        # the settings cache survives the rollback of the test
        self.addCleanup(clear_settings_cache)

    # ------------------------------------------------------------------ helpers

    def _counterparty(self, kind):
        from beeone_app.tests.factories.counterparties import make_counterparty

        return make_counterparty(
            is_customer=int(kind == "customer_payment"), is_supplier=int(kind == "supplier_refund")
        ).name

    def _contract(self, counterparty, organization, kind="customer_payment", **values):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        values.setdefault("settlement_currency", self.base)
        return make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_customer" if kind == "customer_payment" else "with_supplier",
            **values,
        ).name

    def _document(self, kind="customer_payment"):
        """A new unsaved document of a fresh organization; its counterparty is set without the handler (no rows)."""
        organization, box = _organization(self.base)
        _set_user_organization(frappe.session.user, organization)
        doc = new(DOCTYPE)
        self.assertEqual((doc.organization, doc.cash_box), (organization, box))
        if kind != "customer_payment":
            _confirmed(doc, "operation_kind", kind)
        doc.posting_date = DATE
        doc.counterparty = self._counterparty(kind)
        return doc

    def _order(self, doc, contract, kind="customer_payment"):
        from beeone_app.tests.factories.purchases import make_supplier_order
        from beeone_app.tests.factories.sales import make_customer_order

        make = make_customer_order if kind == "customer_payment" else make_supplier_order
        return make(
            organization=doc.organization, counterparty=doc.counterparty, contract=contract, currency=self.base
        ).name

    def _shipment(self, doc, contract, order=None):
        from beeone_app.tests.factories.sales import make_sales_shipment

        values = {
            "organization": doc.organization,
            "counterparty": doc.counterparty,
            "contract": contract,
            "currency": self.base,
        }
        if order:
            values["customer_order"] = order
        return make_sales_shipment(**values).name

    def _invoice(self, doc, contract, order=None):
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        values = {
            "organization": doc.organization,
            "counterparty": doc.counterparty,
            "contract": contract,
            "currency": self.base,
        }
        if order:
            values["customer_order"] = order
        return make_invoice_for_payment(**values).name

    def _debt(self, doc, contract, shipment, amount, paid=0):
        from beeone_app.tests.factories.settlements import make_customer_settlements_row

        make_customer_settlements_row(
            doc.counterparty, contract, amount + paid, settlement_document=("Sales Shipment", shipment)
        )
        if paid:
            make_customer_settlements_row(
                doc.counterparty, contract, paid, direction="expense", settlement_document=("Sales Shipment", shipment)
            )

    # ------------------------------------------------------------------ № (idx)

    def test_idx_autonumber_and_renumber(self):
        organization, box = _organization(self.base)
        counterparty = self._counterparty("customer_payment")
        contract = self._contract(counterparty, organization)
        rows = [make_cash_receipt_payment_detail(contract=contract, payment_amount=amount) for amount in (10, 20, 30)]
        doc = make_cash_receipt(
            organization=organization, cash_box=box, counterparty=counterparty, payment_details=rows
        )
        self.assertEqual([row.idx for row in _rows(doc)], [1, 2, 3])
        doc.remove(_rows(doc)[1])
        doc.save(ignore_permissions=True)
        doc.reload()
        self.assertEqual([row.idx for row in _rows(doc)], [1, 2])
        self.assertEqual([float(row.payment_amount) for row in _rows(doc)], [10.0, 30.0])

    # ------------------------------------------------------------------ Договір: заповнення

    def test_contract_default_single(self):
        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization)
        change(doc, "document_amount", 500)
        self.assertEqual([row.contract for row in _rows(doc)], [contract])
        self.assertEqual(float(_rows(doc)[0].payment_amount), 500.0)

    def test_contract_default_not_set_when_several_or_foreign(self):
        from beeone_app.tests.factories.company import make_organization

        # two contracts of the organization: the user chooses (main_contract is deferred, see the module docstring)
        doc = self._document()
        self._contract(doc.counterparty, doc.organization)
        self._contract(doc.counterparty, doc.organization)
        change(doc, "document_amount", 500)
        self.assertEqual([row.get("contract") for row in _rows(doc)], [None])
        # the only contract is of another organization, or of another kind
        doc = self._document()
        self._contract(doc.counterparty, make_organization().name)
        self._contract(doc.counterparty, doc.organization, "supplier_refund")
        change(doc, "document_amount", 500)
        self.assertEqual([row.get("contract") for row in _rows(doc)], [None])

    def test_contract_default_for_supplier_refund(self):
        doc = self._document("supplier_refund")
        self._contract(doc.counterparty, doc.organization, "customer_payment")
        contract = self._contract(doc.counterparty, doc.organization, "supplier_refund")
        # the contract «З постачальником» is the only one of the kind
        change(doc, "document_amount", 300)
        self.assertEqual([row.contract for row in _rows(doc)], [contract])

    # ------------------------------------------------------------------ Договір: при зміні

    def test_contract_change_recalculates_settlement_rate(self):
        from beeone_app.tests.factories.company import enable_options, make_currency, make_currency_rate

        # a contract in another currency needs the accounting in currencies (KNT-021)
        enable_options("use_multi_currency")
        foreign = make_currency().name
        make_currency_rate(currency=foreign, rate_date=DATE, rate=40, multiplicity=1)
        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization, settlement_currency=foreign)
        doc.append(TABLE, _row(payment_amount=100, settlement_amount=100))
        change_row(doc, TABLE, 0, "contract", contract)
        row = _rows(doc)[0]
        self.assertEqual((float(row.settlement_rate), int(row.settlement_multiplicity)), (40.0, 1))
        self.assertEqual(float(row.settlement_amount), 2.5)

    def test_contract_change_clears_foreign_links(self):
        doc = self._document()
        contract_a = self._contract(doc.counterparty, doc.organization)
        contract_b = self._contract(doc.counterparty, doc.organization)
        order = self._order(doc, contract_a)
        shipment = self._shipment(doc, contract_a, order)
        invoice = self._invoice(doc, contract_a, order)
        doc.append(
            TABLE,
            _row(
                contract=contract_a,
                order_type="Customer Order",
                order=order,
                settlement_document_type="Sales Shipment",
                settlement_document=shipment,
                invoice_type="Sales Invoice for Payment",
                invoice=invoice,
            ),
        )
        shown = len(frappe.local.message_log)
        change_row(doc, TABLE, 0, "contract", contract_b)
        row = _rows(doc)[0]
        self.assertEqual(row.contract, contract_b)
        self.assertFalse(row.order, "the order of the old contract stays")
        self.assertFalse(row.settlement_document, "the settlement document of the old contract stays")
        self.assertFalse(row.invoice, "the invoice of the old contract stays")
        self.assertGreater(len(frappe.local.message_log), shown, "the user gets no message")

    def test_contract_change_keeps_links_of_the_new_contract(self):
        doc = self._document()
        contract_a = self._contract(doc.counterparty, doc.organization)
        contract_b = self._contract(doc.counterparty, doc.organization)
        order_b = self._order(doc, contract_b)
        doc.append(TABLE, _row(contract=contract_a, order_type="Customer Order", order=order_b))
        change_row(doc, TABLE, 0, "contract", contract_b)
        self.assertEqual(_rows(doc)[0].order, order_b)

    def test_contract_change_updates_settlement_type(self):
        doc = self._document()
        contract_a = self._contract(doc.counterparty, doc.organization)
        contract_b = self._contract(doc.counterparty, doc.organization, settlement_mode="by_contract")
        doc.append(TABLE, _row(contract=contract_a, settlement_type="advance"))
        change_row(doc, TABLE, 0, "contract", contract_b)
        self.assertEqual(_rows(doc)[0].settlement_type, "debt")

    # ------------------------------------------------------------------ Замовлення

    def test_order_change_fills_contract(self):
        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization)
        order = self._order(doc, contract)
        doc.append(TABLE, _row(order_type="Customer Order"))
        change_row(doc, TABLE, 0, "order", order)
        self.assertEqual(_rows(doc)[0].contract, contract)
        # a filled contract is not replaced
        other = self._contract(doc.counterparty, doc.organization)
        doc.append(TABLE, _row(contract=other, order_type="Customer Order"))
        change_row(doc, TABLE, 1, "order", order)
        self.assertEqual(_rows(doc)[1].contract, other)

    def test_order_change_fills_payment_amount_from_calendar(self):
        from beeone_app.tests.factories.money import post_payment_calendar

        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization)
        order = self._order(doc, contract)
        # planned 1500, 300 of it is already paid: the balance of the plan is 1200
        for kind, amount in (("receipt", 1500), ("expense", 300)):
            post_payment_calendar(
                doc.organization, order, DATE, amount_currency=amount, kind=kind,
                counterparty=doc.counterparty, contract=contract,
            )
        doc.append(TABLE, _row(contract=contract, order_type="Customer Order"))
        change_row(doc, TABLE, 0, "order", order)
        self.assertEqual(float(_rows(doc)[0].payment_amount), 1200.0)
        # a typed amount is kept
        doc.append(TABLE, _row(contract=contract, order_type="Customer Order", payment_amount=500, settlement_amount=500))
        change_row(doc, TABLE, 1, "order", order)
        self.assertEqual(float(_rows(doc)[1].payment_amount), 500.0)

    def test_order_type_by_kind(self):
        for kind, order_type in (("customer_payment", "Customer Order"), ("supplier_refund", "Supplier Order")):
            with self.subTest(kind=kind):
                doc = self._document(kind)
                contract = self._contract(doc.counterparty, doc.organization, kind)
                order = self._order(doc, contract, kind)
                doc.append(TABLE, _row(contract=contract))
                change_row(doc, TABLE, 0, "order", order)
                row = _rows(doc)[0]
                self.assertEqual(row.order_type, order_type)
                self.assertEqual(row.order, order)

    # ------------------------------------------------------------------ Документ розрахунків

    def test_settlement_document_change(self):
        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization, settlement_mode="by_documents")
        order = self._order(doc, contract)
        shipment = self._shipment(doc, contract, order)
        # the shipment is 1000, 200 of it is paid: the unpaid debt is 800
        self._debt(doc, contract, shipment, 800, paid=200)
        doc.append(TABLE, _row(settlement_type="advance", settlement_document_type="Sales Shipment"))
        change_row(doc, TABLE, 0, "settlement_document", shipment)
        row = _rows(doc)[0]
        self.assertEqual(row.contract, contract)
        self.assertEqual(row.order, order)
        self.assertEqual(float(row.payment_amount), 800.0)
        self.assertEqual(row.settlement_type, "debt")

    # ------------------------------------------------------------------ Рахунок на оплату

    def test_invoice_change_fills_from_register(self):
        from beeone_app.tests.factories.sales import make_invoices_register_row

        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization)
        order = self._order(doc, contract)
        invoice = self._invoice(doc, contract, order)
        # invoiced 1000, 400 of it is paid: 600 is left to pay
        make_invoices_register_row(invoice, 1000)
        make_invoices_register_row(invoice, 400, direction="expense")
        doc.append(TABLE, _row(invoice_type="Sales Invoice for Payment"))
        change_row(doc, TABLE, 0, "invoice", invoice)
        row = _rows(doc)[0]
        self.assertEqual(row.contract, contract)
        self.assertEqual(row.order, order)
        self.assertEqual(float(row.payment_amount), 600.0)

    # ------------------------------------------------------------------ копіювання

    def test_copy_keeps_links(self):
        from beeone_app.tests.factories.sales import make_invoices_register_row

        organization, box = _organization(self.base)
        counterparty = self._counterparty("customer_payment")
        contract = self._contract(counterparty, organization)
        holder = frappe._dict(organization=organization, counterparty=counterparty)
        order = self._order(holder, contract)
        shipment = self._shipment(holder, contract, order)
        invoice = self._invoice(holder, contract, order)
        # the save checks the links of the row (docs: Замовлення, Документ розрахунків, Рахунок на оплату): the order
        # and the invoice are posted, the shipment has a debt and the invoice has an unpaid balance
        for doctype, name in (("Customer Order", order), ("Sales Invoice for Payment", invoice)):
            frappe.get_doc(doctype, name).submit()
        self._debt(holder, contract, shipment, 1000)
        make_invoices_register_row(invoice, 1000)
        row = make_cash_receipt_payment_detail(
            contract=contract,
            order_type="Customer Order",
            order=order,
            settlement_document_type="Sales Shipment",
            settlement_document=shipment,
            invoice_type="Sales Invoice for Payment",
            invoice=invoice,
        )
        original = make_cash_receipt(
            organization=organization, cash_box=box, counterparty=counterparty, payment_details=[row]
        )
        duplicate = copy(original)
        self.assertEqual(len(_rows(duplicate)), 1)
        copied = _rows(duplicate)[0]
        self.assertEqual(
            (copied.contract, copied.order, copied.settlement_document, copied.invoice),
            (contract, order, shipment, invoice),
        )
        self.assertEqual(
            (copied.order_type, copied.settlement_document_type, copied.invoice_type),
            ("Customer Order", "Sales Shipment", "Sales Invoice for Payment"),
        )

    # ------------------------------------------------------------------ ролі

    def test_row_links_under_roles(self):
        """The accountant and the cashier get the same behaviour; a role without access to the document gets none."""
        from beeone_app.tests.factories.company import make_user

        for role in (ACCOUNTANT, CASHIER):
            with self.subTest(role=role):
                doc = self._document()
                contract = self._contract(doc.counterparty, doc.organization)
                order = self._order(doc, contract)
                doc.append(TABLE, _row(order_type="Customer Order"))
                frappe.set_user(make_user(roles=[role]).name)
                try:
                    change_row(doc, TABLE, 0, "order", order)
                finally:
                    frappe.set_user("Administrator")
                self.assertEqual(_rows(doc)[0].contract, contract)
        doc = self._document()
        contract = self._contract(doc.counterparty, doc.organization)
        doc.append(TABLE, _row(contract=contract))
        frappe.set_user(make_user(roles=[STOREKEEPER]).name)
        try:
            with self.assertRaises(frappe.PermissionError):
                change_row(doc, TABLE, 0, "contract", contract)
        finally:
            frappe.set_user("Administrator")
