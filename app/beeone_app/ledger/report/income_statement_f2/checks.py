# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-168 checks of the financial statement F2 (docs/бухоблік/звіт-ф2-фінансові-результати.md › Перевірка правильності).

``run(filters, values=None)`` returns a list of messages ``{"check", "level", "message", "column"}``; the level is ``error``
(red message over the form), ``warning`` or ``info``. ``values`` is ``{"current": {code: exact value}, "previous": …}`` of the
lines of section I (``formulas.evaluate``); it is calculated when omitted. The warning about the expense elements (2550 < 2130 + 2150)
stays in ``income_statement_f2.section2_3_rows``.
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import getdate

ZERO = Decimal(0)
TOLERANCE = Decimal("0.005")
ERROR, WARNING, INFO = "error", "warning", "info"
COLUMNS = ("current", "previous")
CLOSING = "Ledger Period Closing"
CLOSING_ACCOUNT = "79"
RESULT_CLASSES = ("7", "9")

GROSS = "Валовий результат не збігається з різницею доходу і собівартості за {0}: 2090 − 2095 ≠ 2000 − 2050, різниця {1}"
NET = "Чистий результат не збігається з розрахунком за {0}: 2350 − 2355 ≠ 2290 − 2295 − 2300 + 2305, різниця {1}"
TURNOVER_79 = "Чистий результат Ф2 ({0}) не дорівнює оборотам рахунку 79 у кореспонденції з рахунками класів 7 і 9 ({1})"
RESULT_CHANGE = "Чистий фінансовий результат Ф2 ({0}) не дорівнює зміні рядка 1420 Ф1 за рік ({1})"


def _d(value):
    return Decimal(str(value or 0))


def money(value):
    """«1 234,50»: two decimals, comma separator, space between thousands."""
    return f"{_d(value):,.2f}".replace(",", " ").replace(".", ",")


def _message(check, level, text, column=None):
    return {"check": check, "level": level, "message": text, "column": column}


def _period_label(column, filters):
    year = getdate(filters["report_date"]).year - (1 if column == "previous" else 0)
    return f"{_('Звітний період') if column == 'current' else _('аналогічний період')} {year}"


def _section1_values(filters):
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.report.income_statement_f2.formulas import evaluate
    from beeone_app.ledger.report.income_statement_f2.income_statement_f2 import period_range

    current_from, current_to, previous_from, previous_to = period_range(filters["report_date"])
    organization = filters["organization"]
    return {
        "current": evaluate(F2_SECTION1_LINES, organization, current_from, current_to),
        "previous": evaluate(F2_SECTION1_LINES, organization, previous_from, previous_to),
    }


def _net(values):
    return _d(values["2350"]) - _d(values["2355"])


def _identity_checks(values, filters):
    messages = []
    for column in COLUMNS:
        v = {code: _d(value) for code, value in values[column].items()}
        label = _period_label(column, filters)
        difference = (v["2090"] - v["2095"]) - (v["2000"] - v["2050"])
        if abs(difference) > TOLERANCE:
            messages.append(_message("gross", ERROR, _(GROSS).format(label, money(abs(difference))), column))
        difference = (v["2350"] - v["2355"]) - (v["2290"] - v["2295"] - v["2300"] + v["2305"])
        if abs(difference) > TOLERANCE:
            messages.append(_message("net", ERROR, _(NET).format(label, money(abs(difference))), column))
    return messages


def all_months_closed(filters):
    """Every month from January to the report month has a posted period closing (a cancelled one does not count)."""
    report_date = getdate(filters["report_date"])
    closed = {
        getdate(period).month
        for period in frappe.get_all(
            CLOSING,
            filters={
                "organization": filters["organization"],
                "docstatus": 1,
                "period": ["between", [f"{report_date.year}-01-01", str(report_date)]],
            },
            pluck="period",
        )
    }
    return all(month in closed for month in range(1, report_date.month + 1))


def turnover_79(organization, date_from, date_to):
    """Cr 79 − Dr 79 in correspondence with the accounts of classes 7 and 9 (the turnovers of step К4) for the period."""
    from beeone_app.ledger.queries import REGISTER
    from beeone_app.ledger.report.income_statement_f2.formulas import _Turnovers

    turnovers = _Turnovers(organization, date_from, date_to)
    codes = sorted(turnovers._with_subaccounts(CLOSING_ACCOUNT))
    if not codes:
        return ZERO
    result = aq.acc_corr_turnover(
        REGISTER, turnovers.begin, turnovers.end, [aq.Group(codes)], organizations=[organization]
    )
    total = ZERO
    for (_account, corr), (debit, credit) in result.items():
        if corr and corr.startswith(RESULT_CLASSES):
            total += _d(credit) - _d(debit)
    return total


def _turnover_79_check(values, filters):
    """After the closing of all months: the net result is the turnover of 79 of the steps К4."""
    from beeone_app.ledger.report.income_statement_f2.income_statement_f2 import period_range

    if not all_months_closed(filters):
        return []
    date_from, date_to = period_range(filters["report_date"])[:2]
    result = _net(values["current"])
    turnover = turnover_79(filters["organization"], date_from, date_to)
    if abs(result - turnover) > TOLERANCE:
        return [_message("turnover_79", ERROR, _(TURNOVER_79).format(money(result), money(turnover)), "current")]
    return []


def _result_change_check(values, filters):
    """The net result of the period equals the change of the line 1420 of F1 (no other operations with the capital)."""
    from beeone_app.ledger.report.balance_sheet_f1.balance_sheet_f1 import F1_LINES
    from beeone_app.ledger.report.balance_sheet_f1.formulas import evaluate_columns

    f1 = evaluate_columns(F1_LINES, filters["organization"], filters["report_date"])["1420"]
    change = _d(f1["closing"]) - _d(f1["opening"])
    result = _net(values["current"])
    if abs(change - result) > TOLERANCE:
        return [_message("result_1420", WARNING, _(RESULT_CHANGE).format(money(result), money(change)), "current")]
    return []


def run(filters, values=None):
    """All checks of the form for the parameters; an empty list when everything is right."""
    values = values or _section1_values(filters)
    return _identity_checks(values, filters) + _turnover_79_check(values, filters) + _result_change_check(values, filters)


def render_message(messages):
    """HTML over the form: errors red, warnings orange, information grey."""
    colors = {ERROR: "red", WARNING: "darkorange", INFO: "gray"}
    return "".join(
        f'<div class="f2-check f2-check-{m["level"]}" style="color: {colors[m["level"]]}">{frappe.utils.escape_html(m["message"])}</div>'
        for m in messages
    )
