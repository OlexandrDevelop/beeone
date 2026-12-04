"""VZR-008 report structure: Supplier Settlements Report (1C: Отчет «Расчеты с поставщиками»).

Defines the filter and column contract only; the aggregation over the
Supplier Settlements register (opening/closing balances, turnovers, overdue
part, grouping counterparty -> contract -> [order]) belongs to the behavior tasks.
"""

from copy import deepcopy

import frappe
from frappe.utils import flt, getdate, nowdate

FILTERS = [{'fieldname': 'period_from', 'label': 'Period From', 'fieldtype': 'Date', 'reqd': 1},
 {'fieldname': 'period_to',
  'label': 'Period To',
  'fieldtype': 'Date',
  'reqd': 1,
  'default': 'Today'},
 {'fieldname': 'organization',
  'label': 'Organization',
  'fieldtype': 'Link',
  'options': 'Organization'},
 {'fieldname': 'counterparty',
  'label': 'Counterparty',
  'fieldtype': 'Link',
  'options': 'Counterparty'},
 {'fieldname': 'contract',
  'label': 'Contract',
  'fieldtype': 'Link',
  'options': 'Counterparty Contract'},
 {'fieldname': 'supplier_order',
  'label': 'Supplier Order',
  'fieldtype': 'Link',
  'options': 'Supplier Order'},
 {'fieldname': 'settlement_currency',
  'label': 'Settlement Currency',
  'fieldtype': 'Link',
  'options': 'Currency'},
 {'fieldname': 'amount_in',
  'label': 'Show In',
  'fieldtype': 'Select',
  'options': 'Settlement Currency\nAccounting Currency',
  'default': 'Accounting Currency',
  'reqd': 1},
 {'fieldname': 'settlement_type',
  'label': 'Settlement Type',
  'fieldtype': 'Select',
  'options': '\nDebt\nAdvance'},
 {'fieldname': 'only_debt', 'label': 'Only With Debt', 'fieldtype': 'Check', 'default': '0'}]

COLUMNS = [{'fieldname': 'counterparty',
  'label': 'Counterparty',
  'fieldtype': 'Link',
  'width': 220,
  'options': 'Counterparty'},
 {'fieldname': 'contract',
  'label': 'Contract',
  'fieldtype': 'Link',
  'width': 180,
  'options': 'Counterparty Contract'},
 {'fieldname': 'supplier_order',
  'label': 'Supplier Order',
  'fieldtype': 'Link',
  'width': 160,
  'options': 'Supplier Order'},
 {'fieldname': 'debt_opening',
  'label': 'Opening Debt',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'advance_opening',
  'label': 'Opening Advance',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'receipt',
  'label': 'Receipt',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'expense',
  'label': 'Expense',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'debt_closing',
  'label': 'Closing Debt',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'advance_closing',
  'label': 'Closing Advance',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'overdue',
  'label': 'Overdue',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2}]


REPORT = "Supplier Settlements Report"
LINK_DIMENSIONS = {"organization": "Organization", "counterparty": "Counterparty", "contract": "Counterparty Contract"}
MEASURES = ("debt_opening", "advance_opening", "receipt", "expense", "debt_closing", "advance_closing", "overdue")


def get_report_structure(filters=None):
    """The tab «Структура»: counterparty → contract (→ order), as the rows are by default; the resources are the
    debt over the advance at the start and at the end, the receipt over the expense."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        [("organization", "Organization"), ("counterparty", "Counterparty"), ("contract", "Contract"),
         ("supplier_order", "Supplier Order"), ("registrar", "Документ-реєстратор")],
        ["counterparty", "contract"],
        [
            ("opening", "Opening Balance", (("debt_opening", "Debt"), ("advance_opening", "Advance"))),
            ("turnover", "Turnover", (("receipt", "Receipt"), ("expense", "Expense"))),
            ("closing", "Closing Balance", (("debt_closing", "Debt"), ("advance_closing", "Advance"))),
        ],
    )


def _structured(columns, rows, declared, settings):
    """The levels the user chose (the groups with their totals) and the resources «one under another»."""
    from beeone_app.finance.report import levels
    from beeone_app.ledger.report import structure

    dimensions = {
        **{key: levels.link(key, doctype) for key, doctype in LINK_DIMENSIONS.items()},
        "supplier_order": levels.by_field("supplier_order"),
        "registrar": levels.registrar(rows),
    }
    # the signed turnovers of the debt and of the advance: the running balances of the documents (registrar_level)
    measures = {**dict.fromkeys(MEASURES, "sum"), "_debt_turn": "sum", "_advance_turn": "sum"}
    columns, rows = levels.regroup(columns, rows, declared, settings, dimensions, measures)
    levels.finish_registrars(rows, (("debt_opening", "_debt_turn", "debt_closing"),
                                    ("advance_opening", "_advance_turn", "advance_closing")))
    return structure.stack(columns, rows, declared, settings)


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Rows counterparty → contract → [order] over the register «Розрахунки з постачальниками»: opening balance (debt, advance),
    receipt and expense of the period, closing balance (docs/взаєморозрахунки/звіт-розрахунки-з-постачальниками.md).
    The overdue part is not calculated yet (0)."""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    if not (filters.get("period_from") and filters.get("period_to")):
        return columns, []
    start, end = getdate(filters.period_from), getdate(filters.period_to or nowdate())
    field = "amount_currency" if filters.get("amount_in") == "Settlement Currency" else "amount"
    conditions, values = ["posting_date <= %(end)s"], {"end": end, "start": start}
    for name in ("organization", "counterparty", "contract", "supplier_order"):
        if filters.get(name):
            conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = filters[name]
    if filters.get("settlement_type"):
        conditions.append("settlement_type = %(f_type)s")
        values["f_type"] = filters["settlement_type"].lower()
    entries = frappe.db.sql(
        f"""select organization, counterparty, contract, supplier_order, settlement_type, direction, posting_date, posting_time,
                registrar_type, registrar, {field} as amount
            from `tabSupplier Settlements` where {" and ".join(conditions)}""",
        values,
        as_dict=True,
    )
    from beeone_app.ledger.report import structure

    declared, settings = get_report_structure(filters), structure.settings_of(REPORT)
    chosen = structure.chosen_levels(declared, settings) or []
    by_orders = bool(filters.get("supplier_order")) or "supplier_order" in chosen
    by_organization = "organization" in chosen
    by_registrar = "registrar" in chosen
    groups = {}
    for entry in entries:
        in_period = getdate(entry.posting_date) >= start
        # «Документ-реєстратор»: the movements of the period by their documents, the balance before it in one row
        reg = f"{entry.registrar_type}\x1f{entry.registrar}" if by_registrar and in_period else ""
        key = (entry.counterparty, entry.contract, entry.supplier_order if by_orders else None,
               entry.organization if by_organization else None, reg)
        row = groups.setdefault(
            key,
            {"counterparty": key[0], "contract": key[1], "supplier_order": key[2], "debt_opening": 0, "advance_opening": 0,
             "receipt": 0, "expense": 0, "debt_closing": 0, "advance_closing": 0, "overdue": 0},
        )
        if by_organization:
            row["organization"] = entry.organization
        if by_registrar:
            row["registrar"] = reg
            if reg:
                moment = (str(entry.posting_date), str(entry.posting_time or ""))
                if not row.get("_reg_date") or moment < (row["_reg_date"], row["_reg_time"]):
                    row["_reg_date"], row["_reg_time"] = moment
        # the register writes an expense with a negative amount (docs/05-платформа.md): the direction gives the sign
        sign = 1 if entry.direction == "receipt" else -1
        amount = abs(flt(entry.amount)) * sign
        kind = "debt" if entry.settlement_type == "debt" else "advance"
        if not in_period:
            row[f"{kind}_opening"] += amount
        else:
            row["receipt" if sign > 0 else "expense"] += abs(amount)
            row[f"_{kind}_turn"] = row.get(f"_{kind}_turn", 0) + amount
        row[f"{kind}_closing"] += amount
    rows = sorted(groups.values(), key=lambda r: (r["counterparty"] or "", r["contract"] or ""))
    for row in rows:
        for column in ("debt_opening", "advance_opening", "receipt", "expense", "debt_closing", "advance_closing"):
            row[column] = round(row[column], 2)
    if filters.get("only_debt"):
        rows = [r for r in rows if r["debt_closing"] or r["advance_closing"]]
    return _structured(columns, rows, declared, settings)
