"""Trial Balance control rows (FIN-344): «Обороти Дт = Обороти Кт», «Σ Сальдо Дт = Σ Сальдо Кт»
and the check ``closing = opening + turnover`` of every row.

The agreement of balances with the accumulation registers is the check «Перевірка правильності» of the
balance sheet report (FIN-305); it is not repeated here.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.finance.report.trial_balance import calc
from beeone_app.finance.report.trial_balance.trial_balance import validate_filters

TOLERANCE = 0.005
GREEN, RED = "green", "red"


def _result(name, label, left, right):
    difference = flt(left - right, 2)
    ok = abs(left - right) <= TOLERANCE
    return {"name": name, "label": label, "left": flt(left, 2), "right": flt(right, 2), "difference": difference, "ok": ok, "color": GREEN if ok else RED}


def control_rows(rows):
    """The two control sums from the total row («Разом» counts balance accounts only)."""
    total = next((r for r in rows if r.get("is_total")), {})
    return [
        _result("turnover", _("Обороти Дт = Обороти Кт"), flt(total.get("turnover_debit")), flt(total.get("turnover_credit"))),
        _result("balance", _("Σ Сальдо Дт = Σ Сальдо Кт"), flt(total.get("closing_debit")), flt(total.get("closing_credit"))),
    ]


def row_errors(rows):
    """Rows where ``closing = opening + turnover`` (net, debit minus credit) does not hold; any indicator with all parts."""
    errors = []
    for index, row in enumerate(rows):
        for prefix in ("", calc.QUANTITY, calc.CURRENCY_AMOUNT):
            names = [prefix + f for f in calc.AMOUNTS]
            if any(row.get(n) is None for n in names):
                continue
            od, oc, td, tc, cd, cc = (flt(row[n]) for n in names)
            expected = (od - oc) + td - tc
            if abs((cd - cc) - expected) > TOLERANCE:
                errors.append({
                    "row": index, "account": row.get("account"), "subconto": row.get("subconto"),
                    "indicator": prefix or "amount", "expected": flt(expected, 3), "actual": flt(cd - cc, 3),
                })
    return errors


def _whole_books(filters):
    """The balance of the chart as a whole is checked only when no part of it is cut out by a filter."""
    return not any(filters.get(k) for k in ("account", "preset_accounts", "currency", "subconto_1", "subconto_2", "subconto_3"))


def run(filters):
    """Results of the checks for the report filters: a list of {name, label, left, right, difference, ok, color}.

    The sums are always taken with «Обороти і сальдо» and without «Лише з рухом» (it hides rows with a balance
    only); with a part of the chart cut out by a filter the sums are not expected to agree: such checks are
    returned as ``skipped`` (no color).
    """
    if isinstance(filters, str):
        filters = json.loads(filters)
    frappe.has_permission("Management Entry", "read", throw=True)
    filters = validate_filters(filters)
    filters.show = calc.SHOW_BOTH
    filters.only_with_movement = 0
    for key in ("period_from", "period_to"):
        if not filters.get(key):
            frappe.throw(_("Вкажіть період"))
    rows = calc.calculate(filters)
    results = control_rows(rows) if _whole_books(filters) else []
    if not results:
        results = [
            {"name": n, "label": label, "ok": None, "color": None, "skipped": 1}
            for n, label in (("turnover", _("Обороти Дт = Обороти Кт")), ("balance", _("Σ Сальдо Дт = Σ Сальдо Кт")))
        ]
    errors = row_errors(rows)
    results.append({
        "name": "row_formula", "label": _("Сальдо на кінець = сальдо на початок + обороти"), "ok": not errors,
        "color": RED if errors else GREEN, "errors": errors,
    })
    return results


run = frappe.whitelist()(run)
