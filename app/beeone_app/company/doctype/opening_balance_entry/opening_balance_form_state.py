# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry (KOM-218): visibility and availability of the fields and columns of the form.

Source: docs/компанія/введення-початкових-залишків.md (Поведінка полів › «Доступність і видимість»; Форми › Форма документа).

`get_form_state(doc)` returns one dictionary for the whole form:
- `hidden`, `readonly`: lists of `field` (header) and `table.column` (a column of the whole table);
- `hidden_cells`, `readonly_cells`: lists of `table.idx.column` for the rules that depend on the data of one row
  (the item without variants, the currency of the row, the cash type, the mode of the contract, the type of settlements);
- `tables`: the visible tables in the order of the tab;
- `table_buttons`: the commands of every visible table.
"""

import json

import frappe
from frappe import _

from beeone_app.company.doctype.opening_balance_entry.opening_balance_entry_form import KIND_TABLES, WAREHOUSE_KINDS
from beeone_app.company.settings import get_setting, is_enabled, posted_edit_allowed, show_department_field, show_warehouse_field

DOCTYPE = "Opening Balance Entry"

# table -> functional option that makes it available (other than by kind)
TABLE_OPTIONS = {
    "advance_holders": "use_advance_holders",
    "payroll_settlements": "use_payroll",
    "fixed_assets": "use_fixed_assets",
}
KIND_OPTIONS = {"commission_out": "use_commission_out", "commission_in": "use_commission_in"}

STOCK_TABLES = ("inventory", "commission_stock")
SETTLEMENT_TABLES = ("customer_settlements", "supplier_settlements")
CURRENCY_TABLES = ("cash", "advance_holders", *SETTLEMENT_TABLES)

STOCK_BUTTONS = ["Додати", "Підбір", "Сканер штрихкодів", "Завантажити з файлу"]
OTHER_BUTTONS = ["Додати", "Завантажити з файлу"]


def _rows(doc, table):
    return list(doc.get(table) or [])


def _row_get(row, key):
    return row.get(key) if isinstance(row, dict) or hasattr(row, "get") else getattr(row, key, None)


def _tables(doc):
    kind = doc.get("operation_kind")
    option = KIND_OPTIONS.get(kind)
    if option and not is_enabled(option):
        return []
    tables = []
    for table in KIND_TABLES.get(kind, ()):
        if table == "inventory_serials" and not is_enabled("use_serial_numbers"):
            continue
        if TABLE_OPTIONS.get(table) and not is_enabled(TABLE_OPTIONS[table]):
            continue
        tables.append(table)
    return tables


def _closed_period(doc):
    """True when the date of the document is in a closed period and the user has no exception."""
    from frappe.beeone.registers.posting import period_locked

    if not doc.get("posting_date"):
        return False
    return bool(period_locked(doc))


def _row_currency(table, row):
    """Currency of the row for the rate rules: the own one, else the one of the cash box / bank account / contract."""
    value = _row_get(row, "currency")
    if value:
        return value
    if table == "cash":
        if _row_get(row, "cash_type") == "bank" and _row_get(row, "bank_account"):
            return frappe.db.get_value("Bank Account", _row_get(row, "bank_account"), "currency")
        if _row_get(row, "cash_box"):
            return frappe.db.get_value("Cash Box", _row_get(row, "cash_box"), "currency")
    if table in SETTLEMENT_TABLES and _row_get(row, "contract"):
        return frappe.db.get_value("Counterparty Contract", _row_get(row, "contract"), "settlement_currency")
    return None


def _item_flag(item, flag):
    return bool(item and frappe.db.get_value("Item", item, flag))


def get_form_state(doc) -> dict:
    """Hidden and read-only fields and columns, the visible tables and their commands for the document."""
    hidden, readonly, hidden_cells, readonly_cells = [], [], [], []
    tables = _tables(doc)
    multi_currency = is_enabled("use_multi_currency")
    accounting_currency = get_setting("accounting_currency")

    # header
    readonly += ["name", "owner", "document_amount"]
    if _closed_period(doc):
        readonly += ["posting_date", "posting_time"]
    if doc.get("docstatus") == 1:
        readonly.append("operation_kind")
    if not is_enabled("use_multiple_organizations"):
        hidden.append("organization")
    if doc.get("operation_kind") not in WAREHOUSE_KINDS or not show_warehouse_field():
        hidden.append("business_unit")

    # inventory and commission stock
    option_columns = {
        "item_variant": "use_item_variants",
        "batch": "use_batches",
        "bin": "use_storage_bins",
        "uom": "use_multiple_uom",
    }
    for table in STOCK_TABLES:
        for column, option in option_columns.items():
            if column == "bin" and table == "commission_stock":
                continue
            if not is_enabled(option):
                hidden.append(f"{table}.{column}")
        hidden.append(f"{table}.conversion_factor")
        for row in _rows(doc, table):
            if not _item_flag(_row_get(row, "item"), "use_variants"):
                readonly_cells.append(f"{table}.{_row_get(row, 'idx')}.item_variant")
            if not _item_flag(_row_get(row, "item"), "use_batches"):
                readonly_cells.append(f"{table}.{_row_get(row, 'idx')}.batch")
    readonly.append("inventory.idx")
    if not is_enabled("use_contracts"):
        hidden.append("commission_stock.contract")

    # currency columns
    for table in CURRENCY_TABLES:
        if not multi_currency:
            hidden += [f"{table}.currency", f"{table}.exchange_rate", f"{table}.exchange_multiplicity"]
            readonly.append(f"{table}.currency")
        else:
            for row in _rows(doc, table):
                currency = _row_currency(table, row)
                if not currency or currency == accounting_currency:
                    for column in ("exchange_rate", "exchange_multiplicity"):
                        hidden_cells.append(f"{table}.{_row_get(row, 'idx')}.{column}")

    # cash
    readonly.append("cash.amount_accounting")
    for row in _rows(doc, "cash"):
        idx = _row_get(row, "idx")
        if _row_get(row, "cash_type") == "bank":
            readonly_cells.append(f"cash.{idx}.cash_box")
        elif _row_get(row, "cash_type") == "cash":
            readonly_cells.append(f"cash.{idx}.bank_account")

    # settlements
    for table in SETTLEMENT_TABLES:
        if not is_enabled("use_contracts"):
            hidden.append(f"{table}.contract")
        readonly.append(f"{table}.amount")
        for row in _rows(doc, table):
            idx = _row_get(row, "idx")
            mode = None
            if _row_get(row, "contract"):
                mode = frappe.db.get_value("Counterparty Contract", _row_get(row, "contract"), "settlement_mode")
            if mode != "by_documents":
                hidden_cells += [f"{table}.{idx}.settlement_document", f"{table}.{idx}.order"]
            if _row_get(row, "settlement_type") == "advance":
                hidden_cells += [f"{table}.{idx}.payment_due_date", f"{table}.{idx}.overdue"]

    # advance holders, fixed assets, serial numbers
    readonly.append("advance_holders.amount")
    if not show_department_field():
        hidden.append("fixed_assets.department")
    readonly.append("fixed_assets.residual_value")
    if not is_enabled("use_storage_bins"):
        hidden.append("inventory_serials.bin")

    # a posted document where the posted edit is off: everything but the comment
    if doc.get("docstatus") == 1 and not posted_edit_allowed():
        for field in frappe.get_meta(DOCTYPE).fields:
            if field.fieldtype in ("Section Break", "Column Break", "Tab Break"):
                continue
            if field.fieldtype == "Table":
                for column in frappe.get_meta(field.options).fields:
                    readonly.append(f"{field.fieldname}.{column.fieldname}")
            elif field.fieldname != "comment":
                readonly.append(field.fieldname)

    return {
        "hidden": _unique(hidden),
        "readonly": _unique(readonly),
        "hidden_cells": _unique(hidden_cells),
        "readonly_cells": _unique(readonly_cells),
        "tables": tables,
        "table_buttons": {table: [_(label) for label in (STOCK_BUTTONS if table == "inventory" else OTHER_BUTTONS)] for table in tables},
    }


def _unique(values):
    return list(dict.fromkeys(values))


@frappe.whitelist()
def form_state(doc) -> dict:
    """State of the form for the client; `doc` is a saved name or the dictionary / JSON of the open form."""
    frappe.has_permission(DOCTYPE, "read", throw=True)
    if isinstance(doc, str):
        doc = json.loads(doc) if doc.lstrip().startswith("{") else frappe.get_doc(DOCTYPE, doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc({"doctype": DOCTYPE, **doc})
    return get_form_state(doc)
