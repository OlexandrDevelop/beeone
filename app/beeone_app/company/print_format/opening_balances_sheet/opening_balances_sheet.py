# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print form «Відомість введених залишків» (`opening_balances_sheet`) of Opening Balance Entry (KOM-216).

Source of truth: docs/компанія/введення-початкових-залишків.md, "Друковані форми". Always Ukrainian.
"""

import frappe
from frappe import _
from frappe.utils import flt, formatdate

from beeone_app.company import enums

LANG = "uk"
CONTEXT = "company"
MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)
SETTLEMENT_TYPES = {"debt": "Борг", "advance": "Аванс"}
WAREHOUSE_KINDS = ("inventory", "commission_out", "commission_in")

# kind -> child table fieldname
TABLES = {
    "inventory": "inventory",
    "commission_out": "commission_stock",
    "commission_in": "commission_stock",
    "cash": "cash",
    "customer_settlements": "customer_settlements",
    "supplier_settlements": "supplier_settlements",
    "advance_holders": "advance_holders",
    "payroll_settlements": "payroll_settlements",
    "fixed_assets": "fixed_assets",
}

# column: (key, English label, numeric)
NO = ("no", "Opening Balance Row No", False)
INVENTORY = [NO, ("item", "Item", False), ("uom", "Opening Balance Unit", False),
             ("qty", "Quantity", True), ("price", "Price", True), ("amount", "Amount", True)]
COMMISSION = [NO, ("counterparty", "Counterparty", False), ("contract", "Contract", False)] + INVENTORY[1:]
SETTLEMENTS = [
    NO, ("counterparty", "Counterparty", False), ("contract", "Contract", False),
    ("settlement_type", "Settlement Type", False), ("settlement_document", "Settlement Document", False),
    ("payment_due_date", "Payment Due Date", False), ("currency", "Currency", False),
    ("amount_currency", "Amount in Contract Currency", True),
    ("amount", "Opening Balance Accounting Amount", True),
]
COLUMNS = {
    "inventory": INVENTORY,
    "commission_out": COMMISSION,
    "commission_in": COMMISSION,
    "cash": [
        NO, ("cash_type", "Opening Balance Type", False), ("account", "Cash Box / Bank Account", False),
        ("currency", "Currency", False), ("amount", "Amount in Currency", True),
        ("exchange_rate", "Exchange Rate", True),
        ("amount_accounting", "Opening Balance Accounting Amount", True),
    ],
    "customer_settlements": SETTLEMENTS,
    "supplier_settlements": SETTLEMENTS,
    "advance_holders": [
        NO, ("employee", "Accountable Person", False), ("currency", "Currency", False),
        ("amount_currency", "Amount in Currency", True),
        ("amount", "Opening Balance Accounting Amount", True),
    ],
    "payroll_settlements": [
        NO, ("employee", "Employee", False), ("pay_period", "Opening Balance Pay Month", False),
        ("amount", "Amount", True),
    ],
    "fixed_assets": [
        NO, ("asset", "Opening Balance Property", False), ("department", "Department", False),
        ("acceptance_date", "Acceptance Date", False), ("initial_cost", "Initial Cost", True),
        ("accumulated_depreciation", "Accumulated Depreciation", True),
        ("residual_value", "Residual Value", True),
    ],
}
# kind -> fields summed in the «Разом» row
TOTALS = {
    "inventory": ("amount",),
    "commission_out": ("amount",),
    "commission_in": ("amount",),
    "cash": ("amount_accounting",),
    "customer_settlements": ("amount",),
    "supplier_settlements": ("amount",),
    "advance_holders": ("amount",),
    "payroll_settlements": ("amount",),
    "fixed_assets": ("initial_cost", "accumulated_depreciation", "residual_value"),
}


def money(value):
    """350.5 -> '350.50' (the format of the document amounts)."""
    return f"{flt(value):.2f}"


def title_of(doctype, name):
    """Title of a linked record (its title field, else the name)."""
    if not name:
        return ""
    title_field = frappe.get_meta(doctype).title_field
    return (frappe.db.get_value(doctype, name, title_field) if title_field else None) or name


def responsible_person(organization, kind, date):
    """'position / name' of the person valid on the date (latest `valid_from` not after it), else ''."""
    filters = {"organization": organization, "responsible_kind": kind, "deletion_mark": 0}
    if date:
        filters["valid_from"] = ("<=", date)
    rows = frappe.get_all(
        "Responsible Person", filters=filters, fields=["person_name", "position_name", "employee"],
        order_by="valid_from desc, creation desc", limit=1,
    )
    if not rows:
        return ""
    name = rows[0].person_name or (
        frappe.db.get_value("Employee", rows[0].employee, "title") if rows[0].employee else ""
    ) or ""
    return " / ".join(x for x in (rows[0].position_name, name) if x)


def item_text(row):
    """Item, then variant and batch after ', ' when set."""
    parts = [title_of("Item", row.item), title_of("Item Variant", row.get("item_variant")),
             title_of("Item Batch", row.get("batch"))]
    return ", ".join(p for p in parts if p)


def row_values(kind, row, idx):
    """Display values of a table row by column key."""
    v = {"no": str(idx)}
    for key in ("qty", "price", "amount", "amount_currency", "amount_accounting", "initial_cost",
                "accumulated_depreciation", "residual_value"):
        if key in row.as_dict():
            v[key] = money(row.get(key))
    if kind in ("inventory", "commission_out", "commission_in"):
        v["item"] = item_text(row)
        v["uom"] = title_of(row.uom_doctype, row.uom) if row.uom else ""
        v["qty"] = f"{flt(row.qty):g}"
        v["counterparty"] = title_of("Counterparty", row.get("counterparty"))
        v["contract"] = title_of("Counterparty Contract", row.get("contract"))
    elif kind == "cash":
        v["cash_type"] = _("Cash Box", LANG, CONTEXT) if row.cash_type == "cash" else _("Bank Account", LANG, CONTEXT)
        v["account"] = title_of("Cash Box", row.cash_box) if row.cash_type == "cash" else title_of("Bank Account", row.bank_account)
        v["currency"] = row.currency or ""
        v["exchange_rate"] = f"{flt(row.exchange_rate):g}"
    elif kind in ("customer_settlements", "supplier_settlements"):
        v["counterparty"] = title_of("Counterparty", row.counterparty)
        v["contract"] = title_of("Counterparty Contract", row.contract)
        v["settlement_type"] = SETTLEMENT_TYPES.get(row.settlement_type, row.settlement_type or "")
        v["settlement_document"] = (
            title_of(row.settlement_document_type, row.settlement_document)
            if row.settlement_document_type and row.settlement_document else ""
        )
        v["payment_due_date"] = formatdate(row.payment_due_date, "dd.mm.yyyy") if row.payment_due_date else ""
        v["currency"] = row.currency or ""
    elif kind == "advance_holders":
        v["employee"] = title_of("Employee", row.employee)
        v["currency"] = row.currency or ""
    elif kind == "payroll_settlements":
        v["employee"] = title_of("Employee", row.employee)
        period = frappe.utils.getdate(row.pay_period) if row.pay_period else None
        v["pay_period"] = f"{MONTHS[period.month - 1]} {period.year}" if period else ""
    elif kind == "fixed_assets":
        v["asset"] = title_of("Fixed Asset", row.asset)
        v["department"] = title_of("Business Unit", row.department)
        v["acceptance_date"] = formatdate(row.acceptance_date, "dd.mm.yyyy") if row.acceptance_date else ""
    return v


def get_context(doc):
    """Everything the template shows, text in Ukrainian whatever the user's language is."""
    kind = doc.operation_kind

    def t(text):
        return _(text, LANG, CONTEXT)

    columns = [frappe._dict(key=k, label=t(label), numeric=num) for k, label, num in COLUMNS[kind]]
    table = doc.get(TABLES[kind]) or []
    rows = [frappe._dict(row_values(kind, r, i)) for i, r in enumerate(table, 1)]
    totals = {key: money(sum(flt(r.get(key)) for r in table)) for key in TOTALS[kind]}

    header = [
        (t("Organization"), frappe.db.get_value("Organization", doc.organization, "full_name") or doc.organization),
        (t("Date"), formatdate(doc.posting_date, "dd.mm.yyyy")),
        (t("Opening Balance Number"), doc.get("number") or doc.name),
        (t("Operation Kind"), enums.label("opening_balance_kind", kind)),
    ]
    if kind in WAREHOUSE_KINDS and doc.business_unit:
        header.append((t("Warehouse"), title_of("Business Unit", doc.business_unit)))

    return frappe._dict(
        title=t("Opening Balances Sheet"),
        labels=frappe._dict(total=t("Opening Balances Total"), rows_count=t("Opening Balances Rows")),
        header=header,
        columns=columns,
        rows=rows,
        totals=totals,
        rows_count=len(rows),
        signatures=[
            frappe._dict(label=t(label), person=responsible_person(doc.organization, k, doc.posting_date))
            for k, label in (("head", "Opening Balance Head"), ("chief_accountant", "Opening Balance Chief Accountant"))
        ],
    )


def opening_balances_sheet_context(doc):
    """Jinja method (hooks.py `jinja`): the template gets the context of the printed document."""
    return get_context(doc)
