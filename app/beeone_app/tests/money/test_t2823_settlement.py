# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2823: the money documents and their entries — audit 2026-12-11.

AC1 the split of a payment into the debt and the advance takes the balance at the moment of the document (a back-dated
payment does not clear a later debt) in all four money documents; an overpayment of a settlement document «за
документами» is an advance. AC2 a payment closes the currency debt (362 / 632) at its book value, the difference goes to
714 / 945 on the date of the payment (А5). AC3 the currency revenue in the part of an advance is at the rate of the
advance; «Інші розрахунки» carry the currency on both sides. AC4 the rounding difference of a document goes to the
largest entry (fix_rounding, А3); the money is rounded half-up.

Source of truth: docs/бухоблік/проводки-документів.md (А3, А4, А5), docs/гроші/надходження-в-касу.md (А3: «борг за договором
на момент документа»), docs/гроші/видаток-з-каси.md (А3), НП(С)БО 21 п. 6, 8.
"""

from decimal import Decimal

import frappe
from frappe.beeone.registers.record_set import RecordSet, register_write

from beeone_app.tests.factories import make_tag
from beeone_app.tests.ledger.t2267_harness import entries, make_doc, posting_case_class

PostingCase = posting_case_class()
FX = "Курсова різниця при розрахунках"


def put_settlement(register, organization, counterparty, contract, settlement_type, amount, date, document=None, time="10:00:00"):
    """One movement of a settlement register by a fictitious registrar: a receipt for a positive amount."""
    row = {
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "settlement_type": settlement_type,
        "amount_currency": amount,
        "amount": amount,
        "direction": "receipt" if amount > 0 else "expense",
        "posting_date": date,
        "posting_time": time,
        "settlement_document_type": document[0] if document else None,
        "settlement_document": document[1] if document else None,
    }
    with register_write():
        RecordSet(register, "Ledger Operation", f"T2823-{make_tag(8)}").replace([row])


def put_currency_entry(organization, date, dr, cr, amount, currency, currency_amount, dr_subconto=(), cr_subconto=()):
    """One Ledger Entry with the currency on the side of the subconto given; ``*_subconto`` — [(kind, value)]."""
    row = {"organization": organization, "account_dr": dr, "account_cr": cr, "amount": amount, "posting_date": date,
           "posting_time": "09:00:00"}
    for side, values in (("dr", dr_subconto), ("cr", cr_subconto)):
        for slot, (kind, value) in enumerate(values, 1):
            row[f"subconto_{side}_{slot}"] = value
            row[f"subconto_{side}_kind_{slot}"] = kind
        if values:
            row[f"currency_{side}"] = currency
            row[f"currency_amount_{side}"] = currency_amount
    with register_write():
        RecordSet("Ledger Entry", "Ledger Operation", f"T2823-{make_tag(8)}").replace([row])


class SettlementCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_bank_account, make_cash_box, make_currency
        from beeone_app.tests.factories.counterparties import make_counterparty_contract
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.money import make_cash_flow_item

        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        self.usd = make_currency("USD").name
        self.box = make_cash_box(organization=self.payer).name
        self.bank = make_bank_account(owner=self.payer).name
        self.flow = make_cash_flow_item(direction="receipt").name

        def contract(counterparty, kind, mode, currency=None):
            return make_counterparty_contract(
                counterparty=counterparty, organization=self.payer, contract_kind=kind,
                settlement_currency=currency or self.currency, settlement_mode=mode,
            ).name

        self.customer_whole = contract(self.customer, "with_customer", "by_contract")
        self.supplier_whole = contract(self.supplier, "with_supplier", "by_contract")
        self.customer_usd = contract(self.customer, "with_customer", "by_documents", self.usd)
        self.supplier_usd = contract(self.supplier, "with_supplier", "by_documents", self.usd)
        self.customer_usd_whole = contract(self.customer, "with_customer", "by_contract", self.usd)

    def real(self, doctype, kind, rows, **values):
        """An unsaved money document of the DocType with the rows of the details (named: its own movements are left out)."""
        data = {
            "doctype": doctype,
            "organization": self.payer,
            "operation_kind": kind,
            "posting_date": "2026-11-10",
            "posting_time": "10:00:00",
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "payment_details": rows,
            **values,
        }
        doc = frappe.get_doc(data)
        doc.name = f"T2823-{make_tag(6)}"
        doc.creation = "2026-11-10 10:00:00"
        return doc

    def detail(self, contract, amount, **values):
        return {"contract": contract, "payment_amount": amount, "settlement_amount": amount, "settlement_rate": 1,
                "settlement_multiplicity": 1, **values}


# ---------------------------------------------------------------- AC1


class TestBalanceAtTheMomentOfTheDocument(SettlementCase):
    """A debt of 100 before the payment of 300 on 10.11 and a debt of 500 after it: 100 is cleared, 200 is an advance."""

    def _customer_debts(self):
        put_settlement("Customer Settlements", self.payer, self.customer, self.customer_whole, "debt", 100, "2026-11-01")
        put_settlement("Customer Settlements", self.payer, self.customer, self.customer_whole, "debt", 500, "2026-11-20")
        # later on the same day: not before the document either
        put_settlement("Customer Settlements", self.payer, self.customer, self.customer_whole, "debt", 70, "2026-11-10", time="18:00:00")

    def _supplier_debts(self):
        put_settlement("Supplier Settlements", self.payer, self.supplier, self.supplier_whole, "debt", 100, "2026-11-01")
        put_settlement("Supplier Settlements", self.payer, self.supplier, self.supplier_whole, "debt", 500, "2026-11-20")

    @staticmethod
    def split(rows):
        return sorted((row["settlement_type"], abs(row["amount_currency"])) for row in rows)

    def test_bank_receipt(self):
        self._customer_debts()
        doc = self.real("Bank Receipt", "customer_payment", [self.detail(self.customer_whole, 300)], counterparty=self.customer,
                        bank_account=self.bank, document_amount=300)
        self.assertEqual(self.split(doc.settlement_movements()), [("advance", 200), ("debt", 100)])

    def test_cash_receipt(self):
        from beeone_app.money.doctype.cash_receipt import movements

        self._customer_debts()
        doc = self.real("Cash Receipt", "customer_payment", [self.detail(self.customer_whole, 300)], counterparty=self.customer,
                        cash_box=self.box, document_amount=300)
        self.assertEqual(self.split(movements.settlement_rows(doc)), [("advance", 200), ("debt", 100)])

    def test_bank_payment(self):
        self._supplier_debts()
        doc = self.real("Bank Payment", "supplier_payment", [self.detail(self.supplier_whole, 300)], counterparty=self.supplier,
                        bank_account=self.bank, document_amount=300)
        self.assertEqual(self.split(doc.supplier_settlement_movements()), [("advance", 200), ("debt", 100)])

    def test_cash_payment(self):
        self._supplier_debts()
        doc = self.real("Cash Payment", "supplier_payment", [self.detail(self.supplier_whole, 300)], counterparty=self.supplier,
                        cash_box=self.box, document_amount=300)
        self.assertEqual(self.split(doc.supplier_settlement_movements()), [("advance", 200), ("debt", 100)])

    def test_a_later_payment_sees_the_debts_before_it(self):
        self._customer_debts()
        doc = self.real("Bank Receipt", "customer_payment", [self.detail(self.customer_whole, 300)], counterparty=self.customer,
                        bank_account=self.bank, document_amount=300, posting_date="2026-11-25")
        self.assertEqual(self.split(doc.settlement_movements()), [("debt", 300)])


class TestOverpaymentByDocuments(SettlementCase):
    """«За документами»: 150 paid against a shipment with a debt of 100 — 100 clears its debt, 50 is the advance of the payment."""

    def setUp(self):
        super().setUp()
        self.contract_docs = self.contract(self.payer, self.customer, "with_customer")
        put_settlement("Customer Settlements", self.payer, self.customer, self.contract_docs, "debt", 100, "2026-11-01",
                       document=("Sales Shipment", "ВН-T2823-1"))

    def _row(self):
        return self.detail(self.contract_docs, 150, settlement_type="debt", settlement_document_type="Sales Shipment",
                           settlement_document="ВН-T2823-1")

    def assertOverpayment(self, rows, doc):
        found = sorted((row["settlement_type"], abs(row["amount_currency"]), row["settlement_document"]) for row in rows)
        self.assertEqual(found, [("advance", 50, doc.name), ("debt", 100, "ВН-T2823-1")])
        self.assertEqual(sum(abs(row["amount"]) for row in rows), 150)

    def test_bank_receipt(self):
        doc = self.real("Bank Receipt", "customer_payment", [self._row()], counterparty=self.customer, bank_account=self.bank,
                        document_amount=150)
        self.assertOverpayment(doc.settlement_movements(), doc)

    def test_cash_receipt(self):
        from beeone_app.money.doctype.cash_receipt import movements

        doc = self.real("Cash Receipt", "customer_payment", [self._row()], counterparty=self.customer, cash_box=self.box,
                        document_amount=150)
        self.assertOverpayment(movements.settlement_rows(doc), doc)

    def test_an_advance_row_is_not_split(self):
        doc = self.real("Bank Receipt", "customer_payment", [self.detail(self.contract_docs, 150, settlement_type="advance")],
                        counterparty=self.customer, bank_account=self.bank, document_amount=150)
        self.assertEqual([(r["settlement_type"], abs(r["amount_currency"])) for r in doc.settlement_movements()], [("advance", 150)])


# ---------------------------------------------------------------- AC2


class TestExchangeDifferenceOnSettlement(SettlementCase):
    """100 USD of debt booked at 40 (4000) paid at 42 (4200)."""

    def _book(self, account, contract, counterparty, receivable=True, document="ВН-T2823-FX"):
        subconto = [("counterparty", counterparty), ("contract", contract), ("settlement_document", document)]
        if receivable:
            put_currency_entry(self.payer, "2026-11-01", account, "702", 4000, self.usd, 100, dr_subconto=subconto)
        else:
            put_currency_entry(self.payer, "2026-11-01", "281", account, 4000, self.usd, 100, cr_subconto=subconto)

    def _movement(self, contract, counterparty, settlement_type="debt", document="ВН-T2823-FX", amount=4200, currency=100):
        return {"settlement_type": settlement_type, "direction": "expense", "amount": -amount, "amount_currency": -currency,
                "counterparty": counterparty, "contract": contract, "settlement_document_type": "Sales Shipment",
                "settlement_document": document}

    def _receipt(self, **values):
        data = {"operation_kind": "customer_payment", "currency": self.usd, "exchange_rate": 42, "exchange_multiplicity": 1,
                "cash_box": self.box, "cash_flow_item": self.flow, "document_amount": 100, "counterparty": self.customer, **values}
        return make_doc("Cash Receipt", self.payer, **data)

    def _settlements_account(self, contract):
        from beeone_app.ledger.resolver import account_for

        return account_for("settlements", self.payer, contract=contract, currency=True).account

    def test_receivable_paid_at_a_higher_rate_gives_714(self):
        account = self._settlements_account(self.customer_usd)
        self._book(account, self.customer_usd, self.customer)
        result = entries(self._receipt(), {"Customer Settlements": [self._movement(self.customer_usd, self.customer)]})
        payment = [e for e in result if e.get("content") != FX]
        fx = [e for e in result if e.get("content") == FX]
        self.assertEqual([(e["account_cr"], Decimal(str(e["amount"])), Decimal(str(e["currency_amount_cr"]))) for e in payment],
                         [(account, Decimal(4200), Decimal(100))])
        self.assertEqual(len(fx), 1)
        self.assertEqual((fx[0]["account_dr"], fx[0]["account_cr"], Decimal(str(fx[0]["amount"]))), (account, "714", Decimal(200)))
        self.assertEqual(fx[0]["subconto_dr"]["settlement_document"][1], "ВН-T2823-FX")
        self.assertEqual(Decimal(str(fx[0]["currency_amount_dr"])), 0)

    def test_partial_payment_values_its_part(self):
        account = self._settlements_account(self.customer_usd)
        self._book(account, self.customer_usd, self.customer)
        result = entries(self._receipt(document_amount=25),
                         {"Customer Settlements": [self._movement(self.customer_usd, self.customer, amount=1050, currency=25)]})
        fx = [e for e in result if e.get("content") == FX]
        # 25 USD of the book value 4000 / 100: 1000; paid 1050
        self.assertEqual((fx[0]["account_cr"], Decimal(str(fx[0]["amount"]))), ("714", Decimal(50)))

    def test_payable_paid_at_a_higher_rate_gives_945(self):
        account = self._settlements_account(self.supplier_usd)
        self._book(account, self.supplier_usd, self.supplier, receivable=False)
        doc = make_doc("Cash Payment", self.payer, operation_kind="supplier_payment", currency=self.usd, exchange_rate=42,
                       exchange_multiplicity=1, cash_box=self.box, cash_flow_item=self.flow, document_amount=100,
                       counterparty=self.supplier)
        result = entries(doc, {"Supplier Settlements": [self._movement(self.supplier_usd, self.supplier)]})
        fx = [e for e in result if e.get("content") == FX]
        self.assertEqual(len(fx), 1)
        self.assertEqual((fx[0]["account_dr"], fx[0]["account_cr"], Decimal(str(fx[0]["amount"]))), ("945", account, Decimal(200)))

    def test_bank_payment_gives_the_difference_too(self):
        account = self._settlements_account(self.supplier_usd)
        self._book(account, self.supplier_usd, self.supplier, receivable=False)
        doc = frappe.get_doc({
            "doctype": "Bank Payment", "organization": self.payer, "operation_kind": "supplier_payment", "currency": self.usd,
            "exchange_rate": 38, "exchange_multiplicity": 1, "bank_account": self.bank, "document_amount": 100,
            "counterparty": self.supplier, "posting_date": "2026-11-10", "posting_time": "10:00:00", "reflect_in_ledger": 1,
            "payment_details": [self.detail(self.supplier_usd, 100)],
        })
        doc.name, doc.creation = f"T2823-{make_tag(6)}", "2026-11-10 10:00:00"
        result = entries(doc, {"Supplier Settlements": [self._movement(self.supplier_usd, self.supplier, amount=3800)]})
        fx = [e for e in result if e.get("content") == FX]
        # a payable paid at a lower rate: in favour of the enterprise
        self.assertEqual((fx[0]["account_dr"], fx[0]["account_cr"], Decimal(str(fx[0]["amount"]))), (account, "714", Decimal(200)))

    def test_an_entry_after_the_payment_is_not_the_book_value(self):
        account = self._settlements_account(self.customer_usd)
        subconto = [("counterparty", self.customer), ("contract", self.customer_usd), ("settlement_document", "ВН-T2823-FX")]
        put_currency_entry(self.payer, "2026-11-20", account, "702", 4000, self.usd, 100, dr_subconto=subconto)
        result = entries(self._receipt(), {"Customer Settlements": [self._movement(self.customer_usd, self.customer)]})
        self.assertEqual([e for e in result if e.get("content") == FX], [])

    def test_an_advance_gives_no_difference(self):
        account = self._settlements_account(self.customer_usd)
        self._book(account, self.customer_usd, self.customer)
        movement = self._movement(self.customer_usd, self.customer, settlement_type="advance")
        result = entries(self._receipt(), {"Customer Settlements": [movement]})
        self.assertEqual([e for e in result if e.get("content") == FX], [])

    def test_a_contract_settled_as_a_whole_values_the_contract(self):
        account = self._settlements_account(self.customer_usd_whole)
        subconto = [("counterparty", self.customer), ("contract", self.customer_usd_whole)]
        put_currency_entry(self.payer, "2026-11-01", account, "702", 4000, self.usd, 100, dr_subconto=subconto)
        movement = self._movement(self.customer_usd_whole, self.customer, document=None)
        movement.update(settlement_document_type=None)
        result = entries(self._receipt(), {"Customer Settlements": [movement]})
        fx = [e for e in result if e.get("content") == FX]
        self.assertEqual((fx[0]["account_cr"], Decimal(str(fx[0]["amount"]))), ("714", Decimal(200)))


# ---------------------------------------------------------------- AC3


class TestRevenueAtTheRateOfTheAdvance(SettlementCase):
    """A shipment of 200 USD at 42 under a contract with an advance of 100 USD received at 39."""

    def _shipment(self, **values):
        data = {
            "operation_kind": "sale", "counterparty": self.customer, "contract": self.customer_usd_whole, "currency": self.usd,
            "exchange_rate": 42, "exchange_multiplicity": 1, "warehouse": self.warehouse, "document_amount": 200,
            "inventory": [
                {"item": self.item, "stock_owner": "own", "qty": 1, "amount": 120, "total": 120, "idx": 1},
                {"item": self.item, "stock_owner": "own", "qty": 1, "amount": 80, "total": 80, "idx": 2},
            ],
        }
        data.update(values)
        return make_doc("Sales Shipment", self.non_payer, **data)

    def _settlements(self, advance=True):
        common = {"counterparty": self.customer, "contract": self.customer_usd_whole}
        rows = []
        if advance:
            rows.append({**common, "settlement_type": "advance", "direction": "expense", "amount": -3900, "amount_currency": -100,
                         "settlement_document_type": "Bank Receipt", "settlement_document": "НР-T2823-1"})
            rows.append({**common, "settlement_type": "debt", "direction": "receipt", "amount": 4200, "amount_currency": 100})
        else:
            rows.append({**common, "settlement_type": "debt", "direction": "receipt", "amount": 8400, "amount_currency": 200})
        return {"Customer Settlements": rows}

    def _revenue(self, result):
        return [Decimal(str(e["amount"])) for e in result if e["rule_code"] == "ВН-1"]

    def setUp(self):
        super().setUp()
        self.customer_usd_whole = self.contract_usd(self.non_payer)

    def contract_usd(self, organization):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        return make_counterparty_contract(counterparty=self.customer, organization=organization, contract_kind="with_customer",
                                          settlement_currency=self.usd, settlement_mode="by_contract").name

    def test_the_advance_part_at_the_rate_of_the_advance(self):
        revenue = self._revenue(entries(self._shipment(), self._settlements()))
        # 100 USD × 39 + 100 USD × 42 = 8100, shared 120 : 80
        self.assertEqual(sum(revenue), Decimal(8100))
        self.assertEqual(revenue, [Decimal("4860.00"), Decimal("3240.00")])

    def test_without_an_advance_the_rate_of_the_document(self):
        revenue = self._revenue(entries(self._shipment(), self._settlements(advance=False)))
        self.assertEqual(revenue, [Decimal("5040.00"), Decimal("3360.00")])


class TestOtherSettlementsCarryTheCurrency(SettlementCase):
    def test_both_sides_in_the_currency(self):
        account = frappe.db.get_value("Ledger Account", {"currency_accounting": 1, "is_group": 0, "code": ["like", "68%"]}, "name") \
            or frappe.db.get_value("Ledger Account", {"currency_accounting": 1, "is_group": 0}, "name")
        self.assertTrue(account, "a currency account in the chart")
        doc = make_doc("Bank Receipt", self.payer, operation_kind="other_settlements", currency=self.usd, exchange_rate=40,
                       exchange_multiplicity=1, bank_account=self.bank, cash_flow_item=self.flow, document_amount=50,
                       counterparty=self.customer, ledger_account=account)
        entry = [e for e in entries(doc) if e["rule_code"] == "ІР-1"][0]
        self.assertEqual((entry["account_cr"], Decimal(str(entry["amount"]))), (account, Decimal(2000)))
        self.assertEqual((entry["currency_dr"], Decimal(str(entry["currency_amount_dr"]))), (self.usd, Decimal(50)))
        self.assertEqual((entry["currency_cr"], Decimal(str(entry["currency_amount_cr"]))), (self.usd, Decimal(50)))

    def test_an_account_in_hryvnia_has_no_currency(self):
        account = frappe.db.get_value("Ledger Account", {"currency_accounting": 0, "is_group": 0, "code": ["like", "685%"]}, "name")
        doc = make_doc("Bank Receipt", self.payer, operation_kind="other_settlements", currency=self.usd, exchange_rate=40,
                       exchange_multiplicity=1, bank_account=self.bank, cash_flow_item=self.flow, document_amount=50,
                       counterparty=self.customer, ledger_account=account)
        entry = [e for e in entries(doc) if e["rule_code"] == "ІР-1"][0]
        self.assertFalse(entry.get("currency_cr"))


# ---------------------------------------------------------------- AC4


class TestRoundingOfTheDocument(SettlementCase):
    def test_shipment_rows_sum_to_the_document(self):
        """Three rows of 0.01 USD at 1.5: each 0.015 → 0.02 half-up, the document 0.045 → 0.05; fix_rounding takes 0.01 back."""
        rows = [{"item": self.item, "stock_owner": "own", "qty": 1, "amount": "0.01", "total": "0.01", "idx": i} for i in (1, 2, 3)]
        doc = make_doc("Sales Shipment", self.non_payer, operation_kind="sale", counterparty=self.customer,
                       contract=self.contract(self.non_payer, self.customer, "with_customer"), currency=self.usd,
                       exchange_rate="1.5", exchange_multiplicity=1, warehouse=self.warehouse, document_amount="0.03", inventory=rows)
        revenue = [Decimal(str(e["amount"])) for e in entries(doc) if e["rule_code"] == "ВН-1"]
        self.assertEqual(sum(revenue), Decimal("0.05"))
        self.assertEqual(sorted(revenue), [Decimal("0.01"), Decimal("0.02"), Decimal("0.02")])

    def test_purchase_receipt_credits_sum_to_the_document(self):
        rows = [{"item": self.item, "qty": 1, "amount": "0.01", "vat_amount": 0, "total": "0.01", "idx": i} for i in (1, 2, 3)]
        doc = make_doc("Purchase Receipt", self.non_payer, operation_kind="from_supplier", counterparty=self.supplier,
                       contract=self.contract(self.non_payer, self.supplier), currency=self.usd, exchange_rate="1.5",
                       exchange_multiplicity=1, warehouse=self.warehouse, document_amount="0.03", inventory=rows)
        amounts = [Decimal(str(e["amount"])) for e in entries(doc) if e["rule_code"] == "ПН-1"]
        self.assertEqual(sum(amounts), Decimal("0.05"))

    def test_retail_card_share_sums_to_the_card(self):
        """Three rows of 10.00 paid by a card of 10.00: 3.33 each would lose a cent; the card entries sum to 10.00."""
        rows = [{"item": self.item, "qty": 1, "amount": 10, "total": 10} for _ in range(3)]
        doc = make_doc("Retail Sales Report Doc", self.non_payer, cash_box=self.box, counterparty=self.customer, warehouse=self.warehouse,
                       inventory=rows, card_payments=[{"amount": 10}])
        result = entries(doc)
        cards = [Decimal(str(e["amount"])) for e in result if e["rule_code"] == "ЗРП-2"]
        cash = [Decimal(str(e["amount"])) for e in result if e["rule_code"] == "ЗРП-1"]
        self.assertEqual(sum(cards), Decimal("10.00"))
        self.assertEqual(sum(cash) + sum(cards), Decimal("30.00"))

    def test_half_up(self):
        from beeone_app.ledger.postings import common
        from beeone_app.money.amounts import base_amount, share

        # banker's rounding gives 0.12 for the first half
        self.assertEqual(common.split(Decimal("0.25"), [Decimal(1), Decimal(1)]), [Decimal("0.13"), Decimal("0.12")])
        # float round(1.005, 2) is 1.0
        self.assertEqual(base_amount(1.005, 1, 1), 1.01)
        self.assertEqual(share(0.05, 1, 2), 0.03)
