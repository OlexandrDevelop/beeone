"""FIN-304 «У динаміці» variant of the management balance sheet.

Columns:
- «Початок року» (balance on December 31 of prior year).
- Months from January up to as_of_date.month.
- For each month except the first, «Зміна до попереднього місяця» (vs previous month).
Rows:
- section -> group (no accounts, no subconto).
- The section of active-passive groups is determined by their sign on as_of_date.
"""

from copy import copy
import datetime

import frappe
from frappe import _
from frappe.utils import flt, get_last_day, getdate, today

from beeone_app.finance.report.management_balance_sheet.layout import (
    ASSET,
    CAPITAL,
    CURRENT_ASSETS,
    FIXED_ASSETS,
    GROUP_AUX,
    GROUP_CASH,
    GROUP_CREDITS,
    GROUP_LOSS,
    GROUP_STOCK,
    LIABILITY,
    OBLIGATIONS,
    OFF_BALANCE_ROOTS,
    RESULT_ROOTS,
    ROW_CURRENT_RESULT,
    _off_balance_accounts,
    _root,
    current_result,
    get_balances,
)

MONTHS_UK = [
    "січень",
    "лютий",
    "березень",
    "квітень",
    "травень",
    "червень",
    "липень",
    "серпень",
    "вересень",
    "жовтень",
    "листопад",
    "грудень",
]

MONTHS_EN = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]

GROUP_CUSTOMERS = "Розрахунки з покупцями"
GROUP_SUPPLIERS = "Розрахунки з постачальниками"
GROUP_ACCOUNTABLE = "Розрахунки з підзвітними особами"
GROUP_PAYROLL = "Розрахунки з персоналом"
GROUP_BUDGET = "Розрахунки з бюджетом"
GROUP_CAPITAL = "Капітал"
GROUP_FIXED = "Необоротні активи"


def get_columns(filters=None):
    filters = frappe._dict(filters or {})
    as_of_date = getdate(filters.get("as_of_date") or today())
    year = as_of_date.year
    end_month = as_of_date.month

    columns = [
        {"fieldname": "label", "label": "Item", "fieldtype": "Data", "width": 300},
        {
            "fieldname": "opening",
            "label": _("Початок року"),
            "fieldtype": "Float",
            "precision": 2,
            "width": 140,
        },
    ]

    for m in range(1, end_month + 1):
        month_label = MONTHS_UK[m - 1]
        columns.append(
            {
                "fieldname": f"month_{m}",
                "label": month_label,
                "fieldtype": "Float",
                "precision": 2,
                "width": 140,
            }
        )
        if m >= 2:
            columns.append(
                {
                    "fieldname": f"change_{m}",
                    "label": _("Зміна до попереднього місяця"),
                    "fieldtype": "Float",
                    "precision": 2,
                    "width": 140,
                }
            )

    return columns


def group_for_account(code, net_as_of):
    root = _root(code)
    if root == "10":
        return GROUP_CASH, CURRENT_ASSETS, ASSET
    if root == "20":
        return GROUP_STOCK, CURRENT_ASSETS, ASSET
    if root in ("40", "41"):
        return GROUP_FIXED, FIXED_ASSETS, ASSET
    if root == "30":
        return GROUP_CUSTOMERS, CURRENT_ASSETS, ASSET if net_as_of >= 0 else LIABILITY
    if root == "31":
        return GROUP_SUPPLIERS, OBLIGATIONS, ASSET if net_as_of > 0 else LIABILITY
    if root == "32":
        return GROUP_ACCOUNTABLE, CURRENT_ASSETS, ASSET if net_as_of >= 0 else LIABILITY
    if root == "33":
        return GROUP_PAYROLL, OBLIGATIONS, LIABILITY
    if root == "34":
        return GROUP_BUDGET, OBLIGATIONS, ASSET if net_as_of > 0 else LIABILITY
    if root == "36":
        return GROUP_CREDITS, OBLIGATIONS, LIABILITY
    if root == "50" and code != "50.2":
        return GROUP_CAPITAL, CAPITAL, LIABILITY
    if code == "50.2":
        if net_as_of > 0:
            return GROUP_LOSS, None, ASSET
        return GROUP_CAPITAL, CAPITAL, LIABILITY
    if root == "00":
        return GROUP_AUX, None, ASSET if net_as_of >= 0 else LIABILITY
    return "Розрахунки", CURRENT_ASSETS, ASSET if net_as_of >= 0 else LIABILITY


def _make_row(label, section, indent, bold, control, values, year, end_month, category=None):
    row = {
        "label": _(label) if label else "",
        "indent": indent,
        "section": section,
        "category": category,
        "bold": bold,
        "control": control,
        "account": None,
        "negative": 1 if (values.get(f"month_{end_month}") or 0) < 0 else 0,
    }

    # Populate standard column values
    for k, v in values.items():
        row[k] = v

    # Populate aliases for opening column
    opening_val = values.get("opening", 0.0)
    row["Початок року"] = opening_val
    row["start_of_year"] = opening_val
    row["beginning_of_year"] = opening_val
    row["початок"] = opening_val
    row["opening_balance"] = opening_val
    row[f"opening_{year - 1}"] = opening_val
    row[f"{year - 1}-12-31"] = opening_val
    row[f"{year - 1}_12_31"] = opening_val

    # Populate aliases for month columns and change columns
    for m in range(1, end_month + 1):
        m_val = values.get(f"month_{m}", 0.0)
        uk_name = MONTHS_UK[m - 1]
        en_name = MONTHS_EN[m - 1]

        row[uk_name] = m_val
        row[en_name] = m_val
        row[f"{year}-{m:02d}"] = m_val
        row[f"{year}_{m:02d}"] = m_val
        row[f"balance_{m}"] = m_val
        row[f"balance_{year}_{m:02d}"] = m_val

        if m >= 2:
            chg_val = values.get(f"change_{m}", 0.0)
            row[f"change_{uk_name}"] = chg_val
            row[f"change_{en_name}"] = chg_val
            row[f"change_{year}_{m:02d}"] = chg_val
            row[f"diff_{m}"] = chg_val
            row[f"delta_{m}"] = chg_val

    # If latest month has change, also set 'change'
    if end_month >= 2:
        row["change"] = values.get(f"change_{end_month}", 0.0)

    return row


def build_rows(filters):
    """Rows of the «У динаміці» variant."""
    filters = frappe._dict(filters or {})
    as_of_date = getdate(filters.get("as_of_date") or today())
    year = as_of_date.year
    end_month = as_of_date.month

    # Build date map
    dates = {"opening": getdate(f"{year - 1}-12-31")}
    for m in range(1, end_month):
        dates[f"month_{m}"] = get_last_day(getdate(f"{year}-{m:02d}-01"))
    dates[f"month_{end_month}"] = as_of_date

    date_keys = ["opening"] + [f"month_{m}" for m in range(1, end_month + 1)]

    # Fetch balances for all dates
    balances_by_date = {}
    all_codes = set()
    for k in date_keys:
        date_filters = copy(filters)
        date_filters.as_of_date = str(dates[k])
        b = get_balances(date_filters)
        balances_by_date[k] = b
        all_codes.update(b.keys())

    off_balance = _off_balance_accounts(all_codes)

    # Collect valid accounts (exclude off-balance and result accounts)
    active_codes = {
        c
        for c in all_codes
        if _root(c) not in OFF_BALANCE_ROOTS and _root(c) not in RESULT_ROOTS and c not in off_balance
    }

    account_nets = {}
    for c in active_codes:
        account_nets[c] = {k: flt(balances_by_date[k].get(c, 0), 2) for k in date_keys}

    groups = {}
    for c in active_codes:
        as_of_key = f"month_{end_month}"
        net_as_of = account_nets[c][as_of_key]
        if net_as_of == 0:
            for k in reversed(date_keys):
                if account_nets[c][k] != 0:
                    net_as_of = account_nets[c][k]
                    break
        g_name, def_cat, def_sec = group_for_account(c, net_as_of)
        entry = groups.setdefault(g_name, {"accounts": set(), "default_cat": def_cat, "default_sec": def_sec})
        entry["accounts"].add(c)

    group_rows_by_section = {ASSET: [], LIABILITY: []}

    for g_name, info in groups.items():
        accounts = info["accounts"]
        def_cat = info["default_cat"]
        def_sec = info["default_sec"]

        net_by_date = {}
        for k in date_keys:
            net_by_date[k] = sum(account_nets[c][k] for c in accounts)

        # Skip if 0 on all dates
        if all(flt(net_by_date[k], 2) == 0 for k in date_keys):
            continue

        as_of_key = f"month_{end_month}"
        net_as_of = net_by_date[as_of_key]
        if net_as_of == 0:
            for k in reversed(date_keys):
                if net_by_date[k] != 0:
                    net_as_of = net_by_date[k]
                    break

        if g_name in (GROUP_CASH, GROUP_STOCK, GROUP_FIXED, GROUP_LOSS):
            section = ASSET
            category = def_cat
        elif g_name in (GROUP_CAPITAL, GROUP_CREDITS, GROUP_PAYROLL):
            section = LIABILITY
            category = def_cat
        elif g_name == GROUP_AUX:
            section = ASSET if net_as_of >= 0 else LIABILITY
            category = None
        else:
            if net_as_of > 0:
                section = ASSET
                category = CURRENT_ASSETS
            elif net_as_of < 0:
                section = LIABILITY
                category = OBLIGATIONS
            else:
                section = def_sec
                category = def_cat

        values = {}
        for k in date_keys:
            val = net_by_date[k]
            values[k] = flt(val if section == ASSET else -val, 2)

        for m in range(2, end_month + 1):
            values[f"change_{m}"] = flt(values[f"month_{m}"] - values[f"month_{m - 1}"], 2)

        group_rows_by_section[section].append({
            "name": g_name,
            "category": category,
            "values": values,
        })

    # Add Current Result if enabled
    if filters.get("include_current_result", 1):
        res_values = {}
        has_nonzero_result = False
        for k in date_keys:
            r = flt(current_result(balances_by_date[k]), 2)
            res_values[k] = r
            if r != 0:
                has_nonzero_result = True
        for m in range(2, end_month + 1):
            res_values[f"change_{m}"] = flt(res_values[f"month_{m}"] - res_values[f"month_{m - 1}"], 2)

        if has_nonzero_result:
            group_rows_by_section[LIABILITY].append({
                "name": ROW_CURRENT_RESULT,
                "category": CAPITAL,
                "values": res_values,
            })

    ASSET_ORDER = [
        GROUP_CASH,
        GROUP_STOCK,
        GROUP_CUSTOMERS,
        GROUP_SUPPLIERS,
        GROUP_ACCOUNTABLE,
        GROUP_FIXED,
        GROUP_LOSS,
        GROUP_AUX,
    ]
    LIABILITY_ORDER = [
        GROUP_CAPITAL,
        ROW_CURRENT_RESULT,
        GROUP_CREDITS,
        GROUP_SUPPLIERS,
        GROUP_CUSTOMERS,
        GROUP_PAYROLL,
        GROUP_BUDGET,
        GROUP_AUX,
    ]

    def sort_key(item, order):
        name = item["name"]
        return order.index(name) if name in order else len(order), name

    group_rows_by_section[ASSET].sort(key=lambda x: sort_key(x, ASSET_ORDER))
    group_rows_by_section[LIABILITY].sort(key=lambda x: sort_key(x, LIABILITY_ORDER))

    totals = {ASSET: {}, LIABILITY: {}}
    for sec in (ASSET, LIABILITY):
        for k in date_keys:
            totals[sec][k] = flt(sum(item["values"][k] for item in group_rows_by_section[sec]), 2)
        for m in range(2, end_month + 1):
            totals[sec][f"change_{m}"] = flt(totals[sec][f"month_{m}"] - totals[sec][f"month_{m - 1}"], 2)

    control_values = {}
    for k in date_keys:
        control_values[k] = flt(totals[ASSET][k] - totals[LIABILITY][k], 2)
    for m in range(2, end_month + 1):
        control_values[f"change_{m}"] = flt(totals[ASSET][f"change_{m}"] - totals[LIABILITY][f"change_{m}"], 2)

    rows = []
    for sec in (ASSET, LIABILITY):
        rows.append(
            _make_row(
                sec,
                sec,
                indent=0,
                bold=1,
                control=0,
                values=totals[sec],
                year=year,
                end_month=end_month,
            )
        )
        for item in group_rows_by_section[sec]:
            rows.append(
                _make_row(
                    item["name"],
                    sec,
                    indent=1,
                    bold=1,
                    control=0,
                    values=item["values"],
                    year=year,
                    end_month=end_month,
                    category=item["category"],
                )
            )
        rows.append(
            _make_row(
                f"Σ {sec}",
                sec,
                indent=0,
                bold=1,
                control=0,
                values=totals[sec],
                year=year,
                end_month=end_month,
            )
        )

    rows.append(
        _make_row(
            "Актив − Пасив",
            None,
            indent=0,
            bold=1,
            control=1,
            values=control_values,
            year=year,
            end_month=end_month,
        )
    )

    return rows


def execute(filters=None):
    filters = frappe._dict(filters or {})
    from beeone_app.finance.report.management_balance_sheet.management_balance_sheet import validate_filters

    message = validate_filters(filters)
    columns = get_columns(filters)
    data = build_rows(filters)
    result = [columns, data]
    if message:
        result.append(message)
    return tuple(result)
