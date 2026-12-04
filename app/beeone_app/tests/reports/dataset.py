"""Posted test documents for the report smoke test: 2 organizations, 2 warehouses, a UAH and a USD document in
every subsystem the factories can build. A step that cannot be built is recorded in `failed_steps`, never hidden."""

import random
import traceback

import frappe
from frappe.utils import nowdate

from beeone_app.tests.factories import make_tag


class Dataset:
    def __init__(self):
        self.failed_steps = {}
        self.orgs = []
        self.fop = None
        self.warehouses = []
        self.currencies = []
        self.cash_boxes = []
        self.items = []
        self.department = None
        self.scenario = None
        self.management_account = None
        self.single_currency_org = None

    def step(self, name, fn):
        frappe.db.savepoint("dataset_step")
        try:
            return fn()
        except Exception:
            frappe.db.rollback(save_point="dataset_step")
            self.failed_steps[name] = traceback.format_exc(limit=3).strip().splitlines()[-1][:300]
            return None


def make_report_policy(**values):
    """A fixture's declared policy must also hold after its automatic current-month record.

    Organization creates that record on insertion (KOM-130). Keep it and set its
    resources through the controller; otherwise it silently supersedes January's
    VAT policy when these date-independent report fixtures run later in the year.
    Call only for a newly created fixture organization, before posting documents.
    """
    from beeone_app.company.policy import RESOURCES
    from beeone_app.tests.factories.company import make_accounting_policy

    existing = frappe.db.get_value("Accounting Policy", {
        "organization": values["organization"], "valid_from": values.get("valid_from", "2026-01-01"),
    }, "name")
    if existing:
        doc = frappe.get_doc("Accounting Policy", existing)
        doc.update(values)
        doc.save(ignore_permissions=True)
    else:
        doc = make_accounting_policy(**values)
    for name in frappe.get_all("Accounting Policy", filters={
        "organization": doc.organization, "valid_from": [">", doc.valid_from],
    }, pluck="name"):
        later = frappe.get_doc("Accounting Policy", name)
        later.update({key: doc.get(key) for key in (*RESOURCES, "comment")})
        later.save(ignore_permissions=True)
    return doc


def build():
    from beeone_app.tests.factories import company, counterparties, finance, money, products, purchases, sales
    from beeone_app.tests.factories import assets, inventory, ledger, payroll, pricing

    ds = Dataset()
    today = nowdate()
    uah = company.make_currency("UAH").name
    usd = company.make_currency("USD").name
    ds.currencies = [uah, usd]

    def vat_number():
        return "".join(random.choice("123456789") for _ in range(12))

    for idx in range(2):
        # two legal entities on the general system (profit tax, VAT payers)
        org = company.make_organization(vat_number=vat_number()).name
        ds.orgs.append(org)
        ds.warehouses.append(company.make_business_unit(unit_type="warehouse").name)
    # an individual entrepreneur on the single tax keeping the income and expenses by the cash method
    ds.fop = company.make_organization(
        legal_entity_kind="individual_entrepreneur", vat_number=vat_number()).name

    def settings():
        from beeone_app.sales.setup.customer_order_states import ensure_predefined_states

        ensure_predefined_states()
        values = {
            "accounting_currency": uah, "accounting_start_date": "2026-01-01", "default_organization": ds.orgs[0],
            "new_customer_order_state": frappe.db.get_value("Customer Order State", {"state_group": "open"}, "name"),
            "new_supplier_order_state": purchases.make_supplier_order_state(state_group="open").name,
            "cash_flow_item_customer_receipts": money.make_cash_flow_item(
                title="Надходження від покупців " + make_tag(), direction="receipt").name,
            "cash_flow_item_supplier_payments": money.make_cash_flow_item(
                title="Виплати постачальникам " + make_tag(), direction="payment").name,
            "default_business_line": finance.make_business_line().name,
            "default_vat_rate": frappe.db.get_value("VAT Rate", {"rate": 20.0, "vat_kind": "taxable", "disabled": 0})
            or products.make_vat_rate(rate=20.0).name,
        }
        company.make_beeone_settings(**values)

    ds.step("settings", settings)
    for flag in ("use_multiple_organizations", "use_multi_currency", "use_contracts", "use_item_variants",
                 "use_batches", "use_storage_bins", "use_order_scheme", "use_reservation", "use_payroll",
                 "use_fixed_assets", "use_cash_basis_reporting", "use_budgeting", "use_vat_accounting",
                 "use_retail", "use_production", "use_crm", "use_advance_holders", "use_work_orders"):
        ds.step(f"option {flag}", lambda: company.make_beeone_settings(**{flag: 1}))
    for org in ds.orgs:
        ds.step(f"ledger policy {org}", lambda: ledger.make_ledger_policy(organization=org))
        ds.step(f"accounting policy {org}", lambda: make_report_policy(
            organization=org, vat_payer=1, vat_return_periodicity="month"))
    ds.step("fop accounting policy", lambda: make_report_policy(
        organization=ds.fop, tax_system="simplified_3", single_tax_rate=5, vat_payer=1,
        vat_return_periodicity="quarter", cash_basis_income_expense=1, comment="ЄСВ: пільга, тест"))
    if not frappe.db.exists("Currency Rate", {"currency": usd, "rate_date": today}):
        ds.step("usd rate", lambda: company.make_currency_rate(currency=usd, rate=40.0))
    department = ds.department = company.make_business_unit(unit_type="department").name
    ds.scenario = ds.step("planning scenario", lambda: frappe.get_doc(
        {"doctype": "Planning Scenario", "code": "S" + make_tag(6), "title": "Plan " + make_tag(), "periodicity": "month"}
    ).insert(ignore_permissions=True).name)
    ds.management_account = frappe.db.get_value("Management Account", {"is_group": 0}, "name")
    def single_currency_balance():
        ds.single_currency_org = company.make_organization().name
        finance.make_management_entry(organization=ds.single_currency_org, date=today,
            debit_account="10.2", credit_account="50", amount=4000, currency=usd,
            subconto_debit_type_1="Bank Account",
            subconto_debit_1=company.make_bank_account(owner=ds.single_currency_org, currency=usd).name,
            currency_amount_debit=100)

    ds.step("single-currency management balance", single_currency_balance)
    no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or products.make_vat_rate(
        vat_kind="not_object", rate=0).name

    def row(item, qty, price):
        return {"item": item.name, "stock_owner": "own", "qty": qty, "uom_doctype": "UOM", "uom": item.stock_uom,
                "conversion_factor": 1, "price": price, "amount": qty * price, "vat_rate": no_vat,
                "vat_amount": 0, "total": qty * price}

    receipt_item = money.make_cash_flow_item(title="Надходження " + make_tag(), direction="receipt").name
    items = [products.make_item(vat_rate=no_vat) for _ in range(2)]
    ds.items = [i.name for i in items]
    # docs/ціноутворення/прайс-лист.md «Види цін»: the price list is built for a sale price type, a fresh base has none
    ds.step("sale price type", lambda: pricing.make_price_type(currency=uah, for_sale=1))

    for idx, (org, wh) in enumerate(zip(ds.orgs, ds.warehouses)):
        box = company.make_cash_box(organization=org, currency=uah)
        ds.cash_boxes.append(box.name)
        for cur in (uah, usd):
            tag = f"{idx}/{cur}"
            supplier = counterparties.make_counterparty().name
            ds.step(f"purchase receipt {tag}", lambda: purchases.make_purchase_receipt(
                organization=org, warehouse=wh, department=department, currency=cur, counterparty=supplier,
                exchange_rate=40 if cur == usd else 1, posting_date=today,
                inventory=[row(i, 10, 10) for i in items]).submit())
            customer = counterparties.make_counterparty().name
            ds.step(f"sales shipment {tag}", lambda: sales.make_sales_shipment(
                organization=org, warehouse=wh, department=department, currency=cur, counterparty=customer,
                exchange_rate=40 if cur == usd else 1, posting_date=today,
                rows=[row(items[0], 2, 30)], submit=True))
            payer = counterparties.make_counterparty(is_customer=1).name
            payer_contract = counterparties.make_counterparty_contract(
                counterparty=payer, organization=org, contract_kind="with_customer", settlement_currency=cur).name
            detail = lambda: [money.make_cash_receipt_payment_detail(  # noqa: E731
                contract=payer_contract, vat_rate=no_vat, settlement_rate=40 if cur == usd else 1)]
            ds.step(f"cash receipt {tag}", lambda: money.make_cash_receipt(
                organization=org, cash_flow_item=receipt_item, counterparty=payer, payment_details=detail(),
                cash_box=company.make_cash_box(organization=org, currency=cur).name, posting_date=today).submit())
            ds.step(f"bank receipt {tag}", lambda: money.make_bank_receipt(
                organization=org, cash_flow_item=receipt_item, counterparty=payer, payment_details=detail(),
                bank_account=company.make_bank_account(owner=org, currency=cur).name, posting_date=today).submit())
        ds.step(f"ledger entry {idx}", lambda: ledger.make_ledger_entry(
            "361", "701", 100, organization=org, posting_date=today))
        ds.step(f"ledger entry stock {idx}", lambda: ledger.make_ledger_entry(
            "281", "631", 50, organization=org, posting_date=today))
        ds.step(f"stock {idx}", lambda: inventory.put_stock(org, wh, items[1].name, 5, amount=50))
        ds.step(f"income expense {idx}", lambda: finance.make_income_expense_entry(organization=org, date=today))
        ds.step(f"asset {idx}", lambda: assets.make_asset_balance_entry(organization=org, date=today))
        ds.step(f"payroll {idx}", lambda: payroll.make_payroll_accrual(organization=org))
    return ds
