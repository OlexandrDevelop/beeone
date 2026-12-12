"""Script Report «Income Statement F2» (BUH-015): skeleton; section I values BUH-164; sections II–III BUH-165, units and rounding BUH-166 (rounding.py)."""

import json

import frappe
from frappe import _
from frappe.utils import add_years, flt, formatdate, getdate

from beeone_app.ledger.report.income_statement_f2 import checks
from beeone_app.ledger.report import structure
from beeone_app.ledger.report.income_statement_f2.rounding import round_rows

REPORT = "Income Statement F2"
ROLES = ("Бухгалтер", "Керівник")
UNITS = ["тис. грн", "грн"]
DEFAULT_UNIT = "тис. грн"
QUARTER_ENDS = {(3, 31): "I квартал", (6, 30): "півріччя", (9, 30): "9 місяців", (12, 31): "рік"}


def last_quarter_end(today=None):
    """The end of the last completed quarter."""
    today = getdate(today or frappe.utils.nowdate())
    month = 3 * ((today.month - 1) // 3)
    if month == 0:
        return getdate(f"{today.year - 1}-12-31")
    return frappe.utils.get_last_day(getdate(f"{today.year}-{month:02d}-01"))


def check_report_date(report_date):
    report_date = getdate(report_date)
    if (report_date.month, report_date.day) not in QUARTER_ENDS:
        frappe.throw(_("Звітна дата має бути кінцем кварталу"))
    return report_date


def period_label(report_date):
    """«I квартал 2026», «півріччя 2026», «9 місяців 2026», «рік 2026»."""
    report_date = check_report_date(report_date)
    return f"{QUARTER_ENDS[(report_date.month, report_date.day)]} {report_date.year}"


def period_range(report_date):
    """(current_from, current_to, previous_from, previous_to): from 1 January to the report date."""
    report_date = check_report_date(report_date)
    current_from = getdate(f"{report_date.year}-01-01")
    return current_from, report_date, add_years(current_from, -1), add_years(report_date, -1)


@frappe.whitelist()
def default_statement_form(organization, report_date):
    """The form from Ledger Policy of the organization on the report date."""
    from beeone_app.ledger.policy import policy_on

    policy = policy_on(organization, report_date)
    return policy.get("statement_form") if policy else None


def get_columns():
    return [
        {"fieldname": "line_name", "label": "Line Name", "fieldtype": "Data", "width": 420},
        {"fieldname": "line_code", "label": "Line Code", "fieldtype": "Data", "width": 90},
        {"fieldname": "current", "label": "Current Period", "fieldtype": "Float", "precision": 2, "width": 160},
        {"fieldname": "previous", "label": "Previous Year Period", "fieldtype": "Float", "precision": 2, "width": 160},
    ]


def validate_filters(filters):
    from beeone_app.ledger.enums import STATEMENT_FORM
    from beeone_app.ledger.policy import organizations_with_ledger

    for key in ("organization", "report_date"):
        if not filters.get(key):
            frappe.throw(_("Не заповнено параметр звіту: {0}").format(_(key)))
    report_date = check_report_date(filters.report_date)
    frappe.has_permission("Organization", "read", doc=filters.organization, throw=True)
    if filters.organization not in organizations_with_ledger(report_date):
        frappe.throw(_("Організація не веде бухоблік на звітну дату"))

    filters.unit = filters.get("unit") or DEFAULT_UNIT
    if filters.unit not in UNITS:
        frappe.throw(_("Невідома одиниця виміру: {0}").format(filters.unit))
    filters.statement_form = filters.get("statement_form") or default_statement_form(filters.organization, report_date)
    if filters.statement_form not in {code for code, _label in STATEMENT_FORM}:
        frappe.throw(_("Не визначено форму фінансової звітності"))
    return report_date


def section1_rows(organization, report_date):
    """Rows of section I: ``current`` is 01.01–report date, ``previous`` the same period of the previous year.

    The values are the net turnovers combined by the catalog formulas (rounded to 2 decimals, results from their
    components); expense and loss lines keep the positive value and are flagged ``brackets`` for presentation.
    """
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.report.income_statement_f2.formulas import evaluate

    current_from, current_to, previous_from, previous_to = period_range(report_date)
    current = evaluate(F2_SECTION1_LINES, organization, current_from, current_to)
    previous = evaluate(F2_SECTION1_LINES, organization, previous_from, previous_to)
    return [
        {
            "line_name": _(name),
            "line_code": code,
            "current": current[code],
            "previous": previous[code],
            "brackets": 1 if brackets else 0,
        }
        for code, name, _formula, _section, brackets, _item in F2_SECTION1_LINES
    ]


def section2_3_rows(organization, report_date, section1_current, section1_previous):
    """Rows of sections II (from 2350, 2355) and III (expense elements) with the warning of 2550 < 2130 + 2150."""
    from beeone_app.ledger.data.f2_lines_section2_3 import F2_SECTION2_LINES, F2_SECTION3_LINES
    from beeone_app.ledger.report.income_statement_f2.expenses_by_element import section3_values

    current_from, current_to, previous_from, previous_to = period_range(report_date)
    periods = (
        (section1_current, current_from, current_to),
        (section1_previous, previous_from, previous_to),
    )
    values = []
    for section1, date_from, date_to in periods:
        # other comprehensive income is not supported: 2400–2455 are 0 (docs, section II)
        section2 = {code: 0.0 for code in ("2400", "2405", "2410", "2415", "2445", "2455")}
        section2["2450"] = flt(sum(section2[code] for code in ("2400", "2405", "2410", "2415", "2445")), 2)
        section2["2460"] = flt(section2["2450"] - section2["2455"], 2)
        section2["2465"] = flt(section1["2350"] - section1["2355"] + section2["2460"], 2)
        values.append({**section2, **section3_values(organization, date_from, date_to)})
    current, previous = values
    rows = [
        {
            "line_name": _(name),
            "line_code": code,
            "current": current[code],
            "previous": previous[code],
            "brackets": 1 if brackets else 0,
        }
        for code, name, _formula, _section, brackets, _element in F2_SECTION2_LINES + F2_SECTION3_LINES
    ]
    warn = current["2550"] < flt(section1_current["2130"] + section1_current["2150"], 2)
    return rows, warn


SMALL_TITLE = "Звіт про фінансові результати (Звіт про сукупний дохід) — форма № {0}"
SMALL_FORM_NUMBER = {"small": "2-м", "micro": "2-мс"}


def small_rows(organization, report_date, unit, statement_form="micro"):
    """Rows of the form 2-м (J0901107) or 2-мс (J0901205), the lines of НП(С)БО 25 folded from the section I lines.

    2-мс: the lines of ``F2_SMALL_LINES``; 2-м: ``F2_M_LINES`` (the other lines are the sums of ``FOLDS_2M``). Section II–IV are
    not shown. The result lines are computed from the rounded components (no adjustment of the differences); 2290 and 2350 are
    signed single lines (a loss is negative).
    """
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.data.f2_lines_section2_3 import F2_M_LINES, F2_SMALL_LINES, FOLDS_2M
    from beeone_app.ledger.report.income_statement_f2.formulas import evaluate
    from beeone_app.ledger.report.income_statement_f2.rounding import round_amount

    micro = statement_form != "small"
    small_codes = {line[0] for line in F2_SMALL_LINES}
    # the 2-мс lines replace the lines of section I with the same code (2290 and 2350 are signed here)
    lines = list(F2_SMALL_LINES) + [line for line in F2_SECTION1_LINES if line[0] not in small_codes]
    if not micro:
        lines = list(F2_SECTION1_LINES)
    current_from, current_to, previous_from, previous_to = period_range(report_date)
    columns = {}
    for column, date_from, date_to in (("current", current_from, current_to), ("previous", previous_from, previous_to)):
        exact = evaluate(lines, organization, date_from, date_to)
        if micro:
            values = {code: round_amount(exact[code], unit) for code in ("2000", "2160", "2050", "2165", "2300")}
            values["2310"] = 0
            values["2280"] = values["2000"] + values["2160"]
            values["2285"] = values["2050"] + values["2165"]
        else:
            values = {
                code: round_amount(sum(exact[part] for part in parts), unit) for code, parts in FOLDS_2M.items()
            }
            values["2280"] = values["2000"] + values["2120"] + values["2240"]
            values["2285"] = values["2050"] + values["2180"] + values["2270"]
        values["2290"] = values["2280"] - values["2285"]
        values["2350"] = values["2290"] - values["2300"] - values["2310"] if micro else values["2290"] - values["2300"]
        columns[column] = values
    catalog = (
        [(code, name, brackets) for code, name, _formula, _section, brackets, _item in F2_SMALL_LINES]
        if micro
        else F2_M_LINES
    )
    return [
        {
            "line_name": _(name),
            "line_code": code,
            "current": float(columns["current"][code]),
            "previous": float(columns["previous"][code]),
            "brackets": 1 if brackets else 0,
        }
        for code, name, brackets in catalog
    ]


@frappe.whitelist()
def get_checks(filters):
    """The messages of the checks (BUH-168) for the report parameters."""
    filters = _parse_filters(filters)
    report_date = validate_filters(filters)
    return checks.run(frappe._dict(filters, report_date=report_date))


def _parse_filters(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    frappe.only_for(ROLES)
    return frappe._dict(filters or {})


# ---------------------------------------------------------------- drill-down (BUH-168)

CLOSING_ACCOUNT = "79"
JOURNAL_EXCLUDED_CORR = "79"


def _formula_terms(code, lines_by_code, seen=None):
    """[(side, account, item)] of the formula of the line with the references to other lines resolved, in formula order.

    ``side`` is ``account_cr`` for ЧК and ``account_dr`` for ЧД.
    """
    from beeone_app.ledger.report.income_statement_f2.formulas import _TOKEN

    seen = seen if seen is not None else set()
    if code in seen:
        return []
    seen.add(code)
    formula, line_item = lines_by_code[code]
    terms = []
    for match in _TOKEN.finditer(formula):
        if match.group("ref"):
            terms.extend(_formula_terms(match.group("ref"), lines_by_code, seen))
        elif match.group("turn"):
            side = "account_cr" if match.group("turn") == "ЧК" else "account_dr"
            terms.append((side, match.group("acc"), match.group("item") or line_item))
    return terms


def _journal_item(item):
    """Name of the Income Expense Item of a predefined id (the 2241 line), else the value itself."""
    names = frappe.get_all("Income Expense Item", filters={"predefined_id": item}, pluck="name")
    return names[0] if names else item


@frappe.whitelist()
def drill_filters(line, column, filters):
    """Route of the drill-down of a line amount: ``{"report": …, "filters": …}``.

    Sections I–II (and the small forms): «Ledger Journal» by the accounts of the formula (the side of its first term: Кт of ЧК,
    Дт of ЧД) with their subaccounts, the period of the column and without the entries of the period closing
    (``exclude_corr_account`` = 79); the lines 2241 adds the item of the formula. Section III: «Ledger Account Trial Balance»
    by the expense accounts grouped by the items of the subconto «Статті доходів і витрат».
    """
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.data.f2_lines_section2_3 import F2_SECTION2_LINES, F2_SECTION3_LINES, F2_SMALL_LINES
    from beeone_app.ledger.report.income_statement_f2.expenses_by_element import EXPENSE_ACCOUNTS
    from beeone_app.ledger.report.income_statement_f2.formulas import ITEM_KIND, SECTION_ELEMENTS, _normalize

    filters = _parse_filters(filters)
    report_date = validate_filters(filters)
    if column not in ("current", "previous"):
        frappe.throw(_("Невідома колонка {0}").format(column))
    line = str(line)
    date_from, date_to = period_range(report_date)[:2] if column == "current" else period_range(report_date)[2:]
    common = {"date_from": str(date_from), "date_to": str(date_to), "organizations": [filters.organization]}

    if line in {row[0] for row in F2_SECTION3_LINES}:
        accounts = list(EXPENSE_ACCOUNTS)
        return {
            "report": "Ledger Account Trial Balance",
            "filters": {**common, "account": accounts[0], "accounts": accounts, "levels": [ITEM_KIND]},
        }

    catalog = F2_SMALL_LINES if filters.statement_form != "full" else []
    lines = _normalize(catalog + F2_SECTION1_LINES + F2_SECTION2_LINES)
    by_code = {code: (formula, item) for code, formula, item in lines}
    if line not in by_code:
        frappe.throw(_("Невідомий рядок {0}").format(line))
    terms = _formula_terms(line, by_code)
    if not terms:
        frappe.throw(_("Рядок {0} не має оборотів для розшифровки").format(line))
    side = terms[0][0]
    accounts = list(dict.fromkeys(account for term_side, account, _item in terms if term_side == side))
    result = {
        **common,
        "organization": filters.organization,
        side: accounts,
        "exclude_corr_account": JOURNAL_EXCLUDED_CORR,
    }
    items = {item for _side, _account, item in terms if item}
    if len(items) == 1:
        result["subconto_value"] = _journal_item(items.pop())
    return {"report": "Ledger Journal", "filters": result}


# ---------------------------------------------------------------- Excel / PDF and print form (BUH-168)

def _amount_text(value, brackets, unit):
    """«600» / «(600)» (expense and loss lines in brackets); «грн» keeps the kopecks: «1 234,50»."""
    value = flt(value)
    text = f"{abs(value):,.2f}" if unit == UNITS[1] else f"{abs(round(value)):,.0f}"
    text = text.replace(",", " ").replace(".", ",")
    return f"({text})" if brackets and value else text


def _sections(filters):
    """{line code: section} of the full form."""
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.data.f2_lines_section2_3 import F2_SECTION2_LINES, F2_SECTION3_LINES

    return {line[0]: line[3] for line in F2_SECTION1_LINES + F2_SECTION2_LINES + F2_SECTION3_LINES}


SECTION_TITLES = (
    ("I", "I. ФІНАНСОВІ РЕЗУЛЬТАТИ"),
    ("II", "II. СУКУПНИЙ ДОХІД"),
    ("III", "III. ЕЛЕМЕНТИ ОПЕРАЦІЙНИХ ВИТРАТ"),
    ("IV", "IV. РОЗРАХУНОК ПОКАЗНИКІВ ПРИБУТКОВОСТІ АКЦІЙ"),
)
SECTION_IV_NOTE = "Не заповнюється"


def _prepared(filters):
    filters = _parse_filters(filters)
    report_date = validate_filters(filters)
    return filters, report_date


def responsible_name(organization, kind, date):
    """Person of the responsible kind valid on the date (latest `valid_from` not after it), else ''."""
    rows = frappe.get_all(
        "Responsible Person",
        filters={"organization": organization, "responsible_kind": kind, "deletion_mark": 0, "valid_from": ("<=", date)},
        fields=["person_name", "employee"],
        order_by="valid_from desc, creation desc",
        limit=1,
    )
    if not rows:
        return ""
    return rows[0].person_name or (frappe.db.get_value("Employee", rows[0].employee, "title") if rows[0].employee else "") or ""


@frappe.whitelist()
def get_print_context(filters, lang="uk"):
    """Everything of the print form: header, period, unit, sections with the lines, signatures. Text in Ukrainian only."""
    filters, report_date = _prepared(filters)
    previous_lang = frappe.local.lang
    frappe.local.lang = lang  # the line names are translated by execute
    try:
        _columns, data, _message = execute(dict(filters, report_date=str(report_date)))
    finally:
        frappe.local.lang = previous_lang

    def t(text):
        return _(text, lang)

    sections = _sections(filters) if filters.statement_form == "full" else {}
    blocks, current = [], None
    for row in data:
        section = sections.get(row["line_code"])
        if current is None or current["section"] != section:
            current = {"section": section, "rows": []}
            blocks.append(current)
        current["rows"].append(
            {
                "name": row["line_name"],
                "code": row["line_code"],
                "current": _amount_text(row["current"], row.get("brackets"), filters.unit),
                "previous": _amount_text(row["previous"], row.get("brackets"), filters.unit),
            }
        )
    titles = dict(SECTION_TITLES)
    if sections:
        blocks.append({"section": "IV", "rows": []})
    for block in blocks:
        block["title"] = t(titles[block["section"]]) if block["section"] else ""
        block["note"] = t(SECTION_IV_NOTE) if block["section"] == "IV" else ""

    org = frappe.db.get_value("Organization", filters.organization, ["title", "full_name", "edrpou"], as_dict=True) or {}
    return frappe._dict(
        title=t("Звіт про фінансові результати (Звіт про сукупний дохід)"),
        form=t(SMALL_TITLE).format(SMALL_FORM_NUMBER[filters.statement_form]) if filters.statement_form != "full" else "",
        period=f"{t('за')} {period_label(report_date)}",
        labels=frappe._dict(
            date=t("Дата"),
            enterprise=t("Підприємство"),
            edrpou=t("за ЄДРПОУ"),
            unit=t("Одиниця виміру"),
            line_name=t("Стаття"),
            line_code=t("Код рядка"),
            current=t("За звітний період"),
            previous=t("За аналогічний період попереднього року"),
            head=t("Керівник"),
            chief_accountant=t("Головний бухгалтер"),
        ),
        date=formatdate(report_date, "dd.mm.yyyy"),
        enterprise=org.get("full_name") or org.get("title") or filters.organization,
        edrpou=org.get("edrpou") or "",
        unit=t(filters.unit),
        blocks=blocks,
        head=responsible_name(filters.organization, "head", report_date),
        chief_accountant=responsible_name(filters.organization, "chief_accountant", report_date),
    )


def table_model(filters):
    """Table model of the platform (`frappe.beeone.report_export`) with the header of the form and expenses in brackets."""
    context = get_print_context(filters)
    filters, _report_date = _prepared(filters)
    rows = []
    for block in context.blocks:
        if block["title"]:
            rows.append({"kind": "group", "level": 0, "cells": {"line_name": block["title"]}})
        rows += [
            {"kind": "item", "level": 1, "cells": {"line_name": r["name"], "line_code": r["code"], "current": r["current"], "previous": r["previous"]}}
            for r in block["rows"]
        ]
    lines = [
        context.form or "",
        f"{context.labels.date}: {context.date}",
        f"{context.labels.enterprise}: {context.enterprise}",
        f"{context.labels.edrpou}: {context.edrpou}",
        f"{context.labels.unit}: {context.unit}",
        f"{context.labels.head}: {context.head}",
        f"{context.labels.chief_accountant}: {context.chief_accountant}",
    ]
    columns = [
        {"key": "line_name", "label": context.labels.line_name, "kind": "text"},
        {"key": "line_code", "label": context.labels.line_code, "kind": "text"},
        {"key": "current", "label": context.labels.current, "kind": "text", "align": "right"},
        {"key": "previous", "label": context.labels.previous, "kind": "text", "align": "right"},
    ]
    return {
        "title": f"{context.title} {context.period}",
        "lines": [line for line in lines if line],
        "columns": columns,
        "rows": rows,
        "message": None,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the statement: the header of the form, the sections, expenses and losses in brackets."""
    from frappe.beeone import report_export as export

    table = table_model(filters)
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"income_statement_f2.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


def get_report_structure(filters=None):
    """The tab «Структура» of the form: the lines stay as the blank has them (the only level is the line of the
    form); the resource is the amount, the reporting period over the same period of the previous year."""
    return structure.form_structure(
        [("amount", "Amount", [("current", "Current Period"), ("previous", "Previous Year Period")])]
    )


def execute(filters=None):
    frappe.only_for(ROLES)
    filters = frappe._dict(filters or {})
    if not filters.get("organization") or not filters.get("report_date"):
        return get_columns(), []
    report_date = validate_filters(filters)
    data = []
    message = None
    section1_values = None
    # section IV (2600–2650) is never filled
    if filters.statement_form != "full":
        data = small_rows(filters.organization, report_date, filters.unit, filters.statement_form)
        message = _(SMALL_TITLE).format(SMALL_FORM_NUMBER[filters.statement_form])
    else:
        data = section1_rows(filters.organization, report_date)
        by_code = {row["line_code"]: row for row in data}
        section1_values = {
            column: {code: row[column] for code, row in by_code.items()} for column in ("current", "previous")
        }
        rows, warn = section2_3_rows(
            filters.organization,
            report_date,
            {code: row["current"] for code, row in by_code.items()},
            {code: row["previous"] for code, row in by_code.items()},
        )
        data += rows
        # the warning compares the exact amounts; the rows are then converted to the unit of the report
        round_rows(data, filters.unit)
        if warn:
            frappe.msgprint(
                _("Перевірте статті витрат: елементи витрат менші за адміністративні витрати і витрати на збут"),
                indicator="orange",
                alert=True,
            )
    messages = checks.run(frappe._dict(filters), section1_values)
    if messages:
        message = (message or "") + checks.render_message(messages)
    columns, data = structure.stack(
        get_columns(), data, get_report_structure(filters), structure.settings_of(REPORT), bold=False
    )
    return columns, data, message
