# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2336: the reference set of posted documents for the data checks of the reports (layer 2).

One organization (a VAT payer with a ledger), one period (November 2026), every figure easy to count by hand.
Source of the expected values: docs/бухоблік/проводки-документів.md (the rule codes are given next to each document).
All amounts are in UAH, the VAT rate is 20 %.

| #  | Document                                   | Date       | Entries (Дт / Кт)                                                      |
|----|--------------------------------------------|------------|------------------------------------------------------------------------|
| D1 | Purchase Receipt 10 pcs × 100 + VAT        | 2026-11-03 | ПН-1 281/631 1 000; ПН-3 644/631 200                                   |
| D2 | Bank Payment to the supplier (part)        | 2026-11-07 | СР-1 631/311 400                                                       |
| D3 | Sales Shipment 4 pcs × 180 + VAT           | 2026-11-05 | ВН-1 361/702 864; ВН-3 702/643 144; ВН-4 902/281 400                   |
| D4 | Bank Receipt from the customer             | 2026-11-06 | НР-1 311/361 500                                                       |
| D5 | Stock Transfer 2 pcs warehouse A → B       | 2026-11-07 | ПЗ-1 281/281 200 (stock register: A −2, B +2)                          |
| D6 | Cash Receipt from the customer             | 2026-11-08 | ПКО-1 301/361 300                                                       |
| D7 | Cash Payment to the supplier               | 2026-11-09 | ВКО-1 631/301 100                                                       |
| D8 | Ledger Operation (manual)                  | 2026-10-10 | ОБ 152/401 1 200 (October: opening balance of November)                |
| D9 | Payroll Accrual (bonus 10 000)             | 2026-11-30 | ЗП-1 92/661 10 000; ЗП-2 661/641 1 800; ЗП-3 661/642 500; ЗП-5 92/651 2 200 |
| D10| Cash Payment of the payroll statement      | 2026-11-30 | ВКО-5 661/301 150                                                      |
| D11| Asset Acquisition from investments         | 2026-10-15 | ПОМ-2 104/152 1 200 (October, so it is an opening balance of November) |
| D12| Depreciation of November                   | 2026-11-30 | НА-1 92/131 100                                                        |
| D13| Ledger Operation in USD (manual)           | 2026-11-15 | ОБ 312/401 4 000 (USD 100)                                             |
| D14| Tax Invoice for D3                         | 2026-11-05 | ПДВ-1 643/641 144                                                      |
| D15| Incoming Tax Invoice for D1 (registered)   | 2026-11-03 | ПДВ-4 641/644 200                                                      |

Everything of the period is expressed in ``Dataset`` (names of the documents, organization, warehouses, accounts).
"""

from decimal import Decimal

import frappe
from frappe.utils import getdate, today

PERIOD_FROM = "2026-11-01"
PERIOD_TO = "2026-11-30"


def _row(item, qty, price, vat_rate):
    net = qty * price
    vat = round(net * 0.2, 2)
    return {
        "item": item.name,
        "stock_owner": "own",
        "qty": qty,
        "uom_doctype": "UOM",
        "uom": item.stock_uom,
        "conversion_factor": 1,
        "price": price,
        "amount": net,
        "vat_rate": vat_rate,
        "vat_amount": vat,
        "total": net + vat,
    }


class Dataset(frappe._dict):
    """What the build created: ``organization``, ``item``, ``warehouse_a``/``warehouse_b``, ``documents`` by code."""


def build() -> Dataset:
    """Create and post the documents D1–D15; the caller owns the transaction (roll it back when done)."""
    from beeone_app.tests.factories import make_tag
    from beeone_app.tests.factories.company import (
        make_accounting_policy,
        make_bank_account,
        make_business_unit,
        make_cash_box,
        make_currency,
        make_organization,
    )
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.inventory import make_stock_transfer
    from beeone_app.tests.factories.ledger import make_ledger_operation, make_ledger_policy
    from beeone_app.tests.factories.money import (
        make_bank_payment,
        make_bank_receipt,
        make_cash_flow_item,
        make_cash_payment,
        make_cash_payment_detail,
        make_cash_receipt,
        make_cash_receipt_payment_detail,
    )
    from beeone_app.tests.factories.products import make_item, make_vat_rate
    from beeone_app.tests.factories.purchases import make_purchase_receipt
    from beeone_app.tests.factories.sales import make_sales_shipment

    ds = Dataset(documents={})
    ds.currency = make_currency("UAH").name
    if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
        frappe.db.set_single_value("BeeOne Settings", "accounting_currency", ds.currency)
    if not frappe.db.get_single_value("BeeOne Settings", "accounting_start_date"):
        frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2026-01-01")
    from beeone_app.finance.data.management_accounts import ensure_management_accounts

    ensure_management_accounts()
    # the predefined payroll kinds are installed by a patch; the install may commit, so it runs before the data is made
    # and before the options below (committed, they stayed switched on for the next test files)
    from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

    ensure_predefined_kinds()
    frappe.db.set_single_value("BeeOne Settings", "use_fixed_assets", 1)
    frappe.db.set_single_value("BeeOne Settings", "use_multiple_organizations", 1)
    frappe.db.set_single_value("BeeOne Settings", "use_payroll", 1)
    from beeone_app.company.settings import clear_settings_cache

    clear_settings_cache()

    organization = make_organization()
    ds.organization = organization.name
    frappe.db.set_value(
        "Organization", ds.organization, "vat_number",
        organization.edrpou + "00" if len(organization.edrpou) == 8 else "123456789012",
    )
    from beeone_app.tests.reports.dataset import make_report_policy

    make_report_policy(organization=ds.organization, vat_payer=1, vat_return_periodicity="month")
    make_ledger_policy(organization=ds.organization, period="2026-01-01")

    ds.supplier = make_counterparty(is_supplier=1).name
    ds.customer = make_counterparty(is_customer=1).name
    frappe.db.set_value("Counterparty", ds.customer, "itn", "1234567890")
    frappe.db.set_value("Counterparty", ds.supplier, "itn", "0987654321")
    ds.supplier_contract = make_counterparty_contract(
        counterparty=ds.supplier, organization=ds.organization, contract_kind="with_supplier",
        settlement_currency=ds.currency).name
    ds.customer_contract = make_counterparty_contract(
        counterparty=ds.customer, organization=ds.organization, contract_kind="with_customer",
        settlement_currency=ds.currency).name
    ds.vat20 = make_vat_rate().name
    ds.item = make_item(vat_rate=ds.vat20)
    ds.warehouse_a = make_business_unit(unit_type="warehouse").name
    ds.warehouse_b = make_business_unit(unit_type="warehouse").name
    ds.department = make_business_unit(unit_type="department").name
    ds.bank = make_bank_account(owner=ds.organization).name
    ds.cash_box = make_cash_box(organization=ds.organization).name
    docs = ds.documents

    # D1 — purchase receipt: 10 pcs × 100 + 20 % VAT = 1 200
    docs["D1"] = make_purchase_receipt(
        organization=ds.organization, counterparty=ds.supplier, contract=ds.supplier_contract,
        currency=ds.currency, warehouse=ds.warehouse_a, department=ds.department,
        posting_date="2026-11-03", supplier_date="2026-11-03",
        inventory=[{k: v for k, v in _row(ds.item, 10, 100, ds.vat20).items() if k != "stock_owner"}],
    )
    docs["D1"].submit()

    # D2 — partial payment to the supplier 400 (of 1 200)
    docs["D2"] = make_bank_payment(
        organization=ds.organization, bank_account=ds.bank, operation_kind="supplier_payment",
        counterparty=ds.supplier, posting_date="2026-11-07", document_amount=400,
        cash_flow_item=make_cash_flow_item(title="Оплата " + make_tag(), direction="payment").name,
        payment_details=[{
            "contract": ds.supplier_contract, "settlement_type": "debt", "settlement_amount": 400,
            "payment_amount": 400, "vat_rate": ds.vat20, "vat_amount": 66.67,
        }],
    )
    docs["D2"].submit()

    # D3 — sale: 4 pcs × 180 + 20 % VAT = 864
    docs["D3"] = make_sales_shipment(
        organization=ds.organization, counterparty=ds.customer, contract=ds.customer_contract,
        currency=ds.currency, posting_date="2026-11-05", rows=[_row(ds.item, 4, 180, ds.vat20)],
    )
    docs["D3"].warehouse = ds.warehouse_a
    docs["D3"].save()
    docs["D3"].submit()

    # D4 — the customer pays 500 to the bank
    docs["D4"] = make_bank_receipt(
        organization=ds.organization, bank_account=ds.bank, counterparty=ds.customer,
        posting_date="2026-11-06", document_amount=500,
        cash_flow_item=make_cash_flow_item(title="Надходження " + make_tag(), direction="receipt").name,
        payment_details=[make_cash_receipt_payment_detail(
            contract=ds.customer_contract, settlement_type="debt", settlement_amount=500,
            payment_amount=500, vat_rate=ds.vat20, vat_amount=83.33)],
    )
    docs["D4"].submit()

    # D5 — transfer 2 pcs A → B
    docs["D5"] = make_stock_transfer(
        organization=ds.organization, warehouse_from=ds.warehouse_a, warehouse_to=ds.warehouse_b,
        posting_date="2026-11-07",
        inventory=[{"item": ds.item.name, "qty": 2, "uom_doctype": "UOM", "uom": ds.item.stock_uom}],
    )
    docs["D5"].submit()

    # D6 — cash receipt from the customer 300
    docs["D6"] = make_cash_receipt(
        organization=ds.organization, cash_box=ds.cash_box, counterparty=ds.customer,
        cash_flow_item=make_cash_flow_item(title="КО надходження " + make_tag(), direction="receipt").name,
        posting_date="2026-11-08", document_amount=300,
        payment_details=[make_cash_receipt_payment_detail(
            contract=ds.customer_contract, settlement_type="debt", settlement_amount=300,
            payment_amount=300, vat_rate=ds.vat20, vat_amount=50)],
    )
    docs["D6"].submit()

    # D7 — cash payment to the supplier 100
    docs["D7"] = make_cash_payment(
        organization=ds.organization, cash_box=ds.cash_box, counterparty=ds.supplier,
        cash_flow_item=make_cash_flow_item(title="КО видаток " + make_tag(), direction="payment").name,
        posting_date="2026-11-09", document_amount=100,
        payment_details=[make_cash_payment_detail(
            contract=ds.supplier_contract, settlement_type="debt", settlement_amount=100,
            payment_amount=100, vat_rate=ds.vat20, vat_amount=16.67)],
    )
    docs["D7"].submit()

    from beeone_app.tests.factories.assets import make_fixed_asset

    ds.asset = make_fixed_asset().name

    # D8 — manual operation 152 / 401 = 1 200 in October: the founders contribute the money for the fixed asset D11
    docs["D8"] = make_ledger_operation(
        organization=ds.organization, posting_date="2026-10-10",
        entries=[{
            "account_dr": "1521", "subconto_dr_kind_1": "fixed_asset", "subconto_dr_doctype_1": "Fixed Asset",
            "subconto_dr_1": ds.asset, "account_cr": "401", "amount": 1200,
        }],
    )
    docs["D8"].submit()

    # D14 — tax invoice for the sale D3 (ПДВ-1 Дт 643 Кт 641 144)
    from beeone_app.tests.factories.vat import make_tax_invoice

    docs["D14"] = make_tax_invoice(
        organization=ds.organization, counterparty=ds.customer, contract=ds.customer_contract, currency=ds.currency,
        posting_date="2026-11-05", invoice_date="2026-11-05", base_document_type="Sales Shipment",
        base_document=docs["D3"].name,
        items=[{
            "item_description": "Товар для ПН", "uktzed_code": "8471", "qty": 4, "price": 180, "vat_rate": ds.vat20,
            "base": 720, "vat_amount": 144, "total": 864, "event_document_type": "Sales Shipment",
            "event_document": docs["D3"].name,
        }],
        total_base=720, total_vat=144, total_amount=864,
    )
    docs["D14"].submit()

    # D15 — the supplier's tax invoice for D1 registered in ЄРПН, full credit (ПДВ-4 Дт 641 Кт 644 200)
    from beeone_app.tests.factories.vat import make_incoming_tax_invoice

    docs["D15"] = make_incoming_tax_invoice(
        organization=ds.organization, counterparty=ds.supplier, contract=ds.supplier_contract, currency=ds.currency,
        posting_date="2026-11-03", purchase_document_type="Purchase Receipt", purchase_document=docs["D1"].name,
        items=[{
            "item_description": "Товар від постачальника", "uktzed_code": "8471", "qty": 10, "price": 100,
            "vat_rate": ds.vat20, "base": 1000, "vat_amount": 200,
        }],
        total_base=1000, total_vat=200, total_amount=1200,
    )
    docs["D15"].submit()

    _payroll(ds)
    _assets(ds)
    _currency(ds)
    return ds


def _currency(ds):
    """D13 — a currency operation entered manually: a contribution of USD 100 to the charter capital, at 40 = 4 000 UAH
    (Дт 312 Кт 401; docs: the currency accounts keep the currency amount next to the amount in UAH)."""
    from beeone_app.tests.factories.company import make_currency
    from beeone_app.tests.factories.ledger import make_ledger_operation

    ds.usd = make_currency("USD").name
    ds.documents["D13"] = make_ledger_operation(
        organization=ds.organization, posting_date="2026-11-15",
        entries=[{
            "account_dr": "312", "subconto_dr_kind_1": "bank_account", "subconto_dr_doctype_1": "Bank Account",
            "subconto_dr_1": ds.bank, "currency_dr": ds.usd, "currency_amount_dr": 100,
            "account_cr": "401", "amount": 4000,
        }],
    )
    ds.documents["D13"].submit()


def _assets(ds):
    """D11 — acquisition of a fixed asset from capital investments 1 200 (ПОМ-2 Дт 104 Кт 152);
    D12 — depreciation of November: 1 200 / 12 months = 100 (НА-1 Дт expense Кт 131)."""
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    expense = make_income_expense_item().name
    line = make_business_line().name
    acquisition = frappe.get_doc({
        "doctype": "Asset Acquisition", "posting_date": "2026-10-15", "posting_time": "10:00:00",
        "operation_kind": "from_investments", "organization": ds.organization, "department": ds.department,
        "assets": [{
            "asset": ds.asset, "cost": 1200, "opening_depreciation": 0, "commissioning_date": "2026-10-15",
            "depreciation_method": "straight_line", "useful_life_months": 12, "liquidation_value": 0,
            "income_expense_item": expense, "business_line": line,
        }],
    }).insert(ignore_permissions=True)
    acquisition.submit()
    ds.documents["D11"] = acquisition
    from beeone_app.assets.doctype.depreciation.depreciation_form import fill_assets

    depreciation = frappe.get_doc({
        "doctype": "Depreciation", "posting_date": "2026-11-30", "posting_time": "18:00:00", "period_month": "2026-11-01",
        "organization": ds.organization,
    })
    fill_assets(depreciation)  # the rows are calculated by the module; the tests check the amount against the hand count
    depreciation.insert(ignore_permissions=True)
    depreciation.submit()
    ds.documents["D12"] = depreciation


def _payroll(ds):
    """D9 — payroll accrual for November: 10 000 accrued, PIT 1 800, military levy 500, ESC 2 200 (employer)."""
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
    from beeone_app.tests.factories.payroll import add_accrual_row, make_employee, make_employee_history, make_payroll_accrual

    ds.employee = make_employee(organization=ds.organization).name
    make_employee_history(employee=ds.employee, organization=ds.organization)
    bonus = "bonus"  # the predefined accrual «Премія» (manual amount)
    analytics = {
        "department": ds.department,
        "business_line": make_business_line().name,
        "income_expense_item": make_income_expense_item().name,
    }
    doc = make_payroll_accrual(organization=ds.organization, pay_period="2026-11-01", posting_date="2026-11-30")
    add_accrual_row(doc, ds.employee, bonus, 10000, **analytics)
    from beeone_app.payroll.accrual_calc import recalc_deductions

    recalc_deductions(doc)  # PIT 18 %, military levy 5 %, ESC 22 % of the accrued, as the predefined kinds
    doc.save()
    doc.submit()
    ds.documents["D9"] = doc

    # D10 — 150 of the net pay are paid from the cash box by a payroll statement (ВКО-5 Дт 661 Кт 301)
    from beeone_app.tests.factories.money import make_cash_flow_item
    from beeone_app.tests.factories.payroll import add_statement_row, make_payroll_statement
    from beeone_app.tests.factories import make_tag
    from beeone_app.tests.factories.money import make_cash_payment

    statement = make_payroll_statement(
        organization=ds.organization, pay_period="2026-11-01", posting_date="2026-11-30",
        cash_account=ds.cash_box, payroll_accrual=doc.name)
    add_statement_row(statement, ds.employee, 7700)
    statement.save()
    frappe.db.set_value("Payroll Statement", statement.name, "state", "approved")
    ds.documents["D10s"] = statement
    ds.documents["D10"] = make_cash_payment(
        organization=ds.organization, cash_box=ds.cash_box, operation_kind="payroll", payroll_sheet=statement.name,
        cash_flow_item=make_cash_flow_item(title="Зарплата " + make_tag(), direction="payment").name,
        # an operational document is not posted with a future date: the last day of November or today
        posting_date=min(getdate("2026-11-30"), getdate(today())), document_amount=150)
    ds.documents["D10"].submit()


def entries_of(doc):
    """The ledger entries of a posted document: (rule_code, account_dr, account_cr, amount) ordered by line."""
    rows = frappe.get_all(
        "Ledger Entry", filters={"registrar_type": doc.doctype, "registrar": doc.name},
        fields=["rule_code", "account_dr", "account_cr", "amount"], order_by="line_no",
    )
    return [(r.rule_code, r.account_dr, r.account_cr, Decimal(str(r.amount))) for r in rows]
