# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC4: the trial balance after the trade cycle — receipt → payment → sale → payment → tax invoice.

Source of truth: docs/бухоблік/проводки-документів.md (ПН-1, ПН-3, СР-1, ВН-1, ВН-3, ВН-4, НР-1, ПДВ-1).
Real documents are posted (not mocks); the organization is a VAT payer with a ledger.

The cycle (amounts in UAH):
- purchase receipt: 10 pcs at 100 + 20 % VAT = 1 200 (ПН-1 Дт 281 1 000, ПН-3 Дт 644 200, Кт 631 1 200);
- payment to the supplier 1 200 (СР-1 Дт 631 Кт 311);
- sale of 5 pcs at 300 + 20 % VAT = 1 800 (ВН-1 Дт 361 Кт 702 1 800, ВН-3 Дт 702 Кт 643 300, ВН-4 Дт 902 Кт 281 500);
- payment of the customer 1 800 (НР-1 Дт 311 Кт 361);
- tax invoice for the sale (ПДВ-1 Дт 643 Кт 641 300).
Expected balances (Дт − Кт): 281 = 500, 361 = 0, 631 = 0, 311 = 600, 643 = 0, 644 = 200.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger import queries
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import (
    make_accounting_policy,
    make_bank_account,
    make_business_unit,
    make_currency,
    make_organization,
)
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.finance import make_business_line
from beeone_app.tests.factories.ledger import make_ledger_policy
from beeone_app.tests.factories.money import (
    make_bank_payment,
    make_bank_receipt,
    make_cash_flow_item,
    make_cash_receipt_payment_detail,
)
from beeone_app.tests.factories.products import make_item, make_vat_rate

DATE = "2026-11-10"
ACCOUNTS = ["281", "361", "631", "311", "643", "644", "641", "702", "902"]


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


class TestTradeCycleBalance(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.currency = make_currency("UAH").name
        # the settings record needs many links to be saved; the accounting currency is all this test needs
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_currency", self.currency)
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_start_date"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2026-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_fixed_assets", 1)
        frappe.db.set_single_value("BeeOne Settings", "use_multiple_organizations", 1)
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()
        # the management chart is created by a patch, a freshly installed site has no accounts for the money documents
        from beeone_app.finance.data.management_accounts import ensure_management_accounts

        ensure_management_accounts()
        organization = make_organization()
        self.organization = organization.name
        frappe.db.set_value("Organization", self.organization, "vat_number", organization.edrpou + "00" if len(organization.edrpou) == 8 else "123456789012")
        make_accounting_policy(organization=self.organization, vat_payer=1, vat_return_periodicity="month")
        make_ledger_policy(organization=self.organization, period="2026-01-01")
        self.supplier = make_counterparty(is_supplier=1).name
        self.customer = make_counterparty(is_customer=1).name
        frappe.db.set_value("Counterparty", self.customer, "itn", "1234567890")
        self.supplier_contract = self._contract(self.supplier, "with_supplier")
        self.customer_contract = self._contract(self.customer, "with_customer")
        # 20 % is the predefined vat_20 of a new site (a taxable rate is unique by its value)
        self.vat20 = frappe.db.get_value("VAT Rate", {"vat_kind": "taxable", "rate": 20}) or make_vat_rate(vat_kind="taxable", rate=20).name
        self.item = make_item(vat_rate=self.vat20)
        self.warehouse = make_business_unit(unit_type="warehouse").name
        self.department = make_business_unit(unit_type="department").name
        self.bank = make_bank_account(owner=self.organization).name

    def _contract(self, counterparty, kind):
        return make_counterparty_contract(
            counterparty=counterparty,
            organization=self.organization,
            contract_kind=kind,
            settlement_currency=self.currency,
        ).name

    def _row(self, qty, price):
        net = qty * price
        vat = round(net * 0.2, 2)
        return {
            "item": self.item.name,
            "stock_owner": "own",
            "qty": qty,
            "uom_doctype": "UOM",
            "uom": self.item.stock_uom,
            "conversion_factor": 1,
            "price": price,
            "amount": net,
            "vat_rate": self.vat20,
            "vat_amount": vat,
            "total": net + vat,
        }

    def _entries(self, doc):
        return frappe.get_all(
            "Ledger Entry",
            filters={"registrar_type": doc.doctype, "registrar": doc.name},
            fields=["account_dr", "account_cr", "amount", "rule_code"],
            order_by="line_no",
        )

    def _balance(self, account):
        rows = queries.balance(self.organization, [account], "2026-12-31")
        return sum((_d(row["amount"]) for row in rows), Decimal(0))

    def _post_receipt(self):
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        row = self._row(10, 100)
        doc = make_purchase_receipt(
            organization=self.organization,
            counterparty=self.supplier,
            contract=self.supplier_contract,
            currency=self.currency,
            warehouse=self.warehouse,
            department=self.department,
            posting_date=DATE,
            supplier_date=DATE,
            inventory=[
                {
                    k: v
                    for k, v in row.items()
                    if k not in ("stock_owner",)
                }
            ],
        )
        doc.submit()
        return doc

    def test_trade_cycle_trial_balance(self):
        receipt = self._post_receipt()
        entries = {(e.rule_code, e.account_dr, e.account_cr): _d(e.amount) for e in self._entries(receipt)}
        self.assertEqual(entries[("ПН-1", "281", "631")], Decimal("1000"))
        # T-2557: an entry to the group 644 goes to its subaccount 6442 «Податковий кредит непідтверджений» as in 1C
        self.assertEqual(entries[("ПН-3", "6442", "631")], Decimal("200"))

        payment = make_bank_payment(
            organization=self.organization,
            bank_account=self.bank,
            operation_kind="supplier_payment",
            counterparty=self.supplier,
            posting_date=DATE,
            # T-2717: після надходження — оплата боргу, не перша подія з ПДВ (у ту саму мить 1С рахує оплату першою)
            posting_time="23:59:59",
            document_amount=1200,
            cash_flow_item=make_cash_flow_item(title="Оплата " + make_tag(), direction="payment").name,
            payment_details=[
                {
                    "contract": self.supplier_contract,
                    "settlement_type": "debt",
                    "settlement_amount": 1200,
                    "payment_amount": 1200,
                    "vat_rate": self.vat20,
                    "vat_amount": 200,
                }
            ],
        )
        payment.submit()
        self.assertEqual({(e.account_dr, e.account_cr) for e in self._entries(payment)}, {("631", "311")})

        from beeone_app.tests.factories.sales import make_sales_shipment

        shipment = make_sales_shipment(
            organization=self.organization,
            counterparty=self.customer,
            contract=self.customer_contract,
            currency=self.currency,
            posting_date=DATE,
            rows=[self._row(5, 300)],
        )
        shipment.warehouse = self.warehouse
        shipment.save()
        shipment.submit()
        codes = {e.rule_code: (e.account_dr, e.account_cr, _d(e.amount)) for e in self._entries(shipment)}
        self.assertEqual(codes["ВН-1"], ("361", "702", Decimal("1800")))
        self.assertEqual(codes["ВН-3"], ("702", "6432", Decimal("300")))
        self.assertEqual(codes["ВН-4"], ("902", "281", Decimal("500")))

        receipt_in = make_bank_receipt(
            organization=self.organization,
            bank_account=self.bank,
            counterparty=self.customer,
            posting_date=DATE,
            posting_time="23:59:59",  # T-2717: після відвантаження — оплата боргу, не перша подія
            document_amount=1800,
            cash_flow_item=make_cash_flow_item(title="Надходження " + make_tag(), direction="receipt").name,
            payment_details=[
                make_cash_receipt_payment_detail(
                    contract=self.customer_contract,
                    settlement_type="debt",
                    settlement_amount=1800,
                    payment_amount=1800,
                    vat_rate=self.vat20,
                    vat_amount=300,
                )
            ],
        )
        receipt_in.submit()
        self.assertEqual({(e.account_dr, e.account_cr) for e in self._entries(receipt_in)}, {("311", "361")})

        from beeone_app.tests.factories.vat import make_tax_invoice

        invoice = make_tax_invoice(
            organization=self.organization,
            counterparty=self.customer,
            contract=self.customer_contract,
            currency=self.currency,
            posting_date=DATE,
            invoice_date=DATE,
            base_document_type="Sales Shipment",
            base_document=shipment.name,
            items=[
                {
                    "item_description": "Товар для ПН",
                    "uktzed_code": "8471",
                    "qty": 5,
                    "price": 300,
                    "vat_rate": self.vat20,
                    "base": 1500,
                    "vat_amount": 300,
                    "total": 1800,
                    "event_document_type": "Sales Shipment",
                    "event_document": shipment.name,
                }
            ],
            total_base=1500,
            total_vat=300,
            total_amount=1800,
        )
        invoice.submit()
        self.assertEqual({(e.account_dr, e.account_cr, _d(e.amount)) for e in self._entries(invoice)}, {("6432", "6412", Decimal("300"))})

        expected = {"281": 500, "361": 0, "631": 0, "311": 600, "643": 0, "644": 200}
        for account, amount in expected.items():
            self.assertEqual(self._balance(account), Decimal(amount), f"balance of {account}")

        turnover = queries.turnover(self.organization, ACCOUNTS, "2026-01-01", "2026-12-31")
        self.assertEqual(
            sum((_d(row["debit"]) for row in turnover), Decimal(0)),
            sum((_d(row["credit"]) for row in turnover), Decimal(0)),
            "the trial balance is not balanced",
        )
