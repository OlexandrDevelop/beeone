# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Built-in default accounts of «Рахунки обліку», used when the register has no row (BUH-045)."""

import frappe

CUSTOMER_KINDS = ("with_customer", "with_commission_agent")
SUPPLIER_KINDS = ("with_supplier", "with_consignor")

# purpose "income_expense" of the predefined items: the built-in default of default_account / default_element (T-2813)
# and the rows install_default_mappings writes; predefined_id -> (account, expense element or None for income items)
DEFAULT_INCOME_MAPPINGS = {
    "exchange_gain": "714",
    "other_income": "719",
    # T-2813: благодійна допомога — інші доходи 746 (рядок 2241 Ф2), списана кредиторка — 717 (Інструкція № 291)
    "charity_aid": "746",
    "surplus_income": "719",
    "payable_write_off_income": "717",
    "commission_income": "703",
}
DEFAULT_EXPENSE_MAPPINGS = {
    "cost_of_assets_sold": ("972", "other"),
    "asset_write_off": ("976", "other"),
    "shortage": ("947", "other"),
    "bank_services": ("949", "other"),
    "acquirer_commission": ("949", "other"),
    "commission_expense": ("949", "other"),
    "other_expenses": ("949", "other"),
    # T-2788: the delivery to the buyers and the commission of the transfer are the expenses of the sale (93)
    "delivery_transport": ("93", "other"),
    "transfer_commission": ("93", "other"),
    "loan_interest": ("951", "other"),
    "bad_debt": ("944", "other"),
    "exchange_loss": ("945", "other"),
    # T-2813: one rule with `payroll_expense` and the expense items — 92; production documents post to 23 themselves
    "materials": ("92", "materials"),
    "payroll": ("92", "labour"),
    "social_contributions": ("92", "social"),
    "depreciation": ("92", "depreciation"),
}


def _value(obj, doctype, field, names=()):
    """Field of a document, a dict or a record name; a plain string in `names` stands for the value itself."""
    if obj is None:
        return None
    if isinstance(obj, str):
        if obj in names:
            return obj
        return frappe.db.get_value(doctype, obj, field)
    if isinstance(obj, dict):
        return obj.get(field)
    return getattr(obj, field, None)


def _item_group(item):
    """Return 'service' for services and works, 'production' for produced items, else 'stock'."""
    if _value(item, "Item", "item_type", ("service", "work")) in ("service", "work"):
        return "service"
    if _value(item, "Item", "replenishment_method", ("production",)) == "production":
        return "production"
    return "stock"


def default_element(purpose, item=None):
    """The built-in expense element: that of a predefined expense item, else «other»."""
    if purpose == "income_expense" and item and item not in ("income", "expense"):
        predefined = _value(item, "Income Expense Item", "predefined_id")
        if predefined in DEFAULT_EXPENSE_MAPPINGS:
            return DEFAULT_EXPENSE_MAPPINGS[predefined][1]
    return "other"


def default_account(purpose, *, item=None, warehouse=None, contract=None, currency=False, sign=None):
    """Return the built-in account code for the purpose (see docs/бухоблік/рахунки-обліку.md)."""
    if purpose == "stock":
        # priority: retail store, then production, then plain stock
        if _value(warehouse, "Business Unit", "unit_type", ("retail_store",)) == "retail_store":
            return "282"
        return "26" if _item_group(item) == "production" else "281"
    if purpose == "consigned_stock":
        return "283"
    if purpose in ("revenue", "cost_of_sales"):
        codes = {"service": "703", "production": "701", "stock": "702"}
        if purpose == "cost_of_sales":
            codes = {"service": "903", "production": "901", "stock": "902"}
        return codes[_item_group(item)]
    if purpose in ("settlements", "advances"):
        kind = _value(contract, "Counterparty Contract", "contract_kind", CUSTOMER_KINDS + SUPPLIER_KINDS + ("other",))
        # як у 1С УТП (T-2717, паритет проводок): аванси — на тому самому рахунку розрахунків, що й борг (покупці 361/362,
        # постачальники 631/632); залік авансу на тому самому рахунку проводок не робить
        if kind in CUSTOMER_KINDS:
            return "362" if currency else "361"
        if kind in SUPPLIER_KINDS:
            return "632" if currency else "631"
        if purpose == "settlements" and kind == "other":
            # the caller picks the side by the balance sign of the settlement document
            if sign == "debit":
                return "377"
            if sign == "credit":
                return "685"
        raise ValueError(f"No default account for {purpose}, contract kind {kind!r}, sign {sign!r}")
    if purpose == "income_expense":
        # a predefined item has its own built-in account (T-2813: the tables above are the defaults, not only the rows
        # install_default_mappings writes); any other item — 719 for income, 92 for expenses
        predefined = None if item in ("income", "expense") else _value(item, "Income Expense Item", "predefined_id")
        if predefined in DEFAULT_INCOME_MAPPINGS:
            return DEFAULT_INCOME_MAPPINGS[predefined]
        if predefined in DEFAULT_EXPENSE_MAPPINGS:
            return DEFAULT_EXPENSE_MAPPINGS[predefined][0]
        return "719" if _value(item, "Income Expense Item", "item_kind", ("income", "expense")) == "income" else "92"
    if purpose == "payroll_expense":
        return "92"
    raise ValueError(f"Unknown account purpose {purpose!r}")
