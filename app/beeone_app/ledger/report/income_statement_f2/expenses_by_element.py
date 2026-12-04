# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-165: section III of the «Income Statement F2» — operating expenses by element.

Source of truth: docs/бухоблік/звіт-ф2-фінансові-результати.md › «Розділ III».

Debit turnovers of the accounts 23, 91, 92, 93, 947, 949 (with subaccounts) for the period, leaving out the entries in
correspondence with 23, 26, 91, 92, 93, 79. They are grouped by the expense element of the item of the subconto
«Статті доходів і витрат»; the element is taken from «Рахунки обліку» (purpose ``income_expense``, lookup A2, BUH-046),
not from the item field. Entries without a registered element (or without the item) go to «Інші операційні витрати».
"""

import frappe
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, getdate

from beeone_app.ledger.report.income_statement_f2.formulas import REGISTER, _Turnovers

EXPENSE_ACCOUNTS = ("23", "91", "92", "93", "947", "949")
EXCLUDED_CORRESPONDENCE = ("23", "26", "91", "92", "93", "79")
DEFAULT_ELEMENT = "other"


def _is_excluded(corr):
    return bool(corr) and corr.startswith(EXCLUDED_CORRESPONDENCE)


def _expense_codes(turnovers):
    codes = set()
    for root in EXPENSE_ACCOUNTS:
        codes |= turnovers._with_subaccounts(root)
    return codes


def _debit_total(begin, end, groups, organization, codes):
    total = 0.0
    result = aq.acc_corr_turnover(REGISTER, begin, end, groups, organizations=[organization])
    for (account, corr), (debit, _credit) in result.items():
        if account in codes and not _is_excluded(corr):
            total += flt(debit)
    return total


def items_by_element(organization):
    """{element: [Income Expense Item names]} of the items with a registered element (lookup A2)."""
    from beeone_app.ledger.resolver import account_for

    result = {}
    for name in frappe.get_all("Income Expense Item", pluck="name"):
        element = account_for("income_expense", organization, name).expense_element
        result.setdefault(element or DEFAULT_ELEMENT, []).append(name)
    return result


def expenses_by_element(organization, date_from, date_to):
    """{element: debit turnover} for the organization and the period [date_from, date_to]."""
    turnovers = _Turnovers(organization, date_from, date_to)
    begin, end = turnovers.begin, turnovers.end
    codes = _expense_codes(turnovers)
    if not codes:
        return {}
    total = _debit_total(begin, end, [aq.Group(sorted(codes))], organization, codes)

    slots = turnovers._item_slots(codes)
    by_slot = {}
    for code, slot in slots.items():
        by_slot.setdefault(slot, []).append(code)

    result, named = {}, 0.0
    for element, items in items_by_element(organization).items():
        if element == DEFAULT_ELEMENT or not by_slot:
            continue
        groups = [aq.Group(sorted(accs), filters=[(slot, items)]) for slot, accs in by_slot.items()]
        value = _debit_total(begin, end, groups, organization, codes)
        result[element] = value
        named += value
    result[DEFAULT_ELEMENT] = total - named
    return result


def section3_values(organization, date_from, date_to, section1_values=None):
    """{line code: value} of the lines 2500–2550 (rounded to 2 decimals; 2550 from the rounded lines)."""
    from beeone_app.ledger.data.f2_lines_section2_3 import F2_SECTION3_ELEMENTS

    by_element = expenses_by_element(organization, date_from, date_to)
    values = {code: flt(by_element.get(element, 0.0), 2) for code, element in F2_SECTION3_ELEMENTS.items()}
    values["2550"] = flt(sum(values.values()), 2)
    return values
