"""Internal profit-return preview from the ledger and documented manual rows.

Source: docs/звітність/декларація-прибуток.md, including the T-2513 loss decision.
Official XML mapping and submission are separate from the internal line codes.
"""

from copy import deepcopy
from datetime import date

import frappe
from frappe.utils import add_days, cint, flt

from beeone_app.ledger.report import structure

REPORT_KIND = "profit_return"
REGULATED_DOCTYPE = "Regulated Report"

PERIODICITIES = "quarter\nhalf_year\nnine_months\nyear"

VARIANTS = [
    {"id": "declaration", "label": "Declaration"},
    {"id": "tax_differences_calculation", "label": "Tax differences calculation"},
]
VARIANT_OPTIONS = "\n".join(v["id"] for v in VARIANTS)

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select",
     "options": PERIODICITIES, "default": "quarter", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "cumulative", "label": "Cumulative Total", "fieldtype": "Check",
     "default": 1, "reqd": 1},
    {"fieldname": "manual_differences", "label": "Manual Tax Differences",
     "fieldtype": "Check", "default": 1},
    {"fieldname": "variant", "label": "Variant", "fieldtype": "Select",
     "options": VARIANT_OPTIONS, "default": "declaration"},
]

COLUMNS = [
    {"fieldname": "section", "label": "Section", "fieldtype": "Data", "width": 160},
    {"fieldname": "line", "label": "Line", "fieldtype": "Data", "width": 80},
    {"fieldname": "indicator", "label": "Indicator", "fieldtype": "Data", "width": 360},
    {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "width": 150},
]

# Groups in the order of the form: income, expenses, financial result,
# adjustments, taxable object, tax. Rows are filled by the calculation tasks.
SECTIONS = [
    {"id": "income", "label": "Income", "rows": []},
    {"id": "expenses", "label": "Expenses", "rows": []},
    {"id": "financial_result", "label": "Financial result", "rows": []},
    {"id": "adjustments", "label": "Adjustments", "rows": []},
    {"id": "taxable_object", "label": "Taxable object", "rows": []},
    {"id": "tax", "label": "Tax", "rows": []},
]
APPENDICES = [
    {"id": "differences", "label": "Tax differences", "rows": []},
    {"id": "depreciation", "label": "Depreciation", "rows": []},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def get_variants():
    """Return the display variants of the report."""
    return deepcopy(VARIANTS)


def get_templates(variant="declaration"):
    """Return empty group templates; appendices only for the declaration."""
    templates = deepcopy(SECTIONS)
    if variant == "declaration":
        templates += deepcopy(APPENDICES)
    return templates


# Internal row codes, deliberately independent of the official XML mapping.
LINE_TITLES = (
    "Дохід від реалізації", "Інші операційні доходи", "Фінансові та інші доходи", "Усього доходів",
    "Собівартість реалізації", "Адміністративні, збутові та інші операційні витрати",
    "Фінансові та інші витрати", "Усього витрат", "Фінансовий результат до оподаткування",
    "Коригування збільшення", "Коригування зменшення", "Об'єкт оподаткування", "Податок за ставкою",
    "Звільнення і пільги", "Податок до сплати наростаючим підсумком",
    "Податок, нарахований за попередній звітний період року",
    "До сплати / зменшення", "Збиток минулих років",
)
# the appendix АВ (the advance on the dividends, ПКУ ст. 57.1¹): its lines 1, 1.1–1.5, 2–6 and the advance of the
# previous period of the year (line 21 of the declaration)
AV_TITLES = {
    "av_1": "АВ 1 Виплачені дивіденди", "av_1_1": "АВ 1.1 Дивіденди фізичним особам",
    "av_1_2": "АВ 1.2 Дивіденди інституту спільного інвестування",
    "av_1_3": "АВ 1.3 Дивіденди з прибутку, звільненого від оподаткування",
    "av_1_4": "АВ 1.4 Частина прибутку державних унітарних підприємств",
    "av_1_5": "АВ 1.5 Дивіденди материнської компанії", "av_2": "АВ 2 Дивіденди, отримані материнською компанією",
    "av_3": "АВ 3 Перевищення отриманих над виплаченими материнською компанією",
    "av_4": "АВ 4 Перевищення дивідендів над об'єктом оподаткування",
    "av_5": "АВ 5 Дивіденди, з яких сплачується авансовий внесок", "av_6": "АВ 6 Авансовий внесок",
    "av_prev": "Авансовий внесок попереднього звітного періоду року",
}
AV_MANUAL = ("av_1", "av_1_1", "av_1_2", "av_1_3", "av_1_4", "av_1_5", "av_2", "av_3", "av_4")
MANUAL_CODES = ("10", "11", "14", "18", "loss_used") + AV_MANUAL
DIVIDENDS_ACCOUNT = "671"


def period(filters):
    year = cint(filters.get("year"))
    number = cint(filters.get("period_number")) or 1
    periodicity = filters.get("periodicity") or "quarter"
    length = {"quarter": 3, "half_year": 6, "nine_months": 9, "year": 12}.get(periodicity)
    if not length or year < 2000 or number < 1 or number * length > 12:
        frappe.throw(frappe._("Invalid reporting period"))
    last = number * length
    end = add_days(date(year + (last == 12), last % 12 + 1, 1), -1)
    current_start = date(year, last - length + 1, 1)
    start = date(year, 1, 1) if cint(filters.get("cumulative", 1)) else current_start
    return start, end, current_start


def form_values(account_values, manual, rate, previous=0, differences=None):
    """Pure arithmetic of docs «Показники форми»; loss_used is a breakdown of 11.

    `account_values` — lines 01–03, 05–07 and 09 (the result of Ф2, 2290 − 2295; 04 − 08 without it). `previous` —
    line 16, the tax accrued for the previous reporting period of the year (line 15 of that declaration).
    `differences` — (increase, decrease) of the tax differences report: lines 10 / 11 when none is entered by hand,
    the documented used loss added to 11. No automatic VPP classification or legal-limit calculation is inferred from
    revenue. The manual source must document the permitted used loss for the period.
    """
    values = {str(i).zfill(2): 0.0 for i in range(1, 19)}
    values.update({key: flt(value, 2) for key, value in account_values.items()})
    values.update({code: flt(manual.get(code), 2) for code in ("10", "11", "14", "18")})
    used = flt(manual.get("loss_used"), 2)
    if differences is not None and "10" not in manual and "11" not in manual:
        values["10"], values["11"] = flt(differences[0], 2), flt(differences[1] + used, 2)
    if any(values[code] < 0 for code in ("10", "11", "14", "18")) or used < 0:
        frappe.throw(frappe._("Manual amounts must not be negative"))
    if used > values["18"] or used > values["11"]:
        frappe.throw(frappe._("Used loss must not exceed the carried loss or line 11"))
    values["04"] = sum(values[k] for k in ("01", "02", "03"))
    values["08"] = sum(values[k] for k in ("05", "06", "07"))
    if "09" not in account_values:
        values["09"] = values["04"] - values["08"]
    values["12"] = values["09"] + values["10"] - values["11"]
    values["13"] = flt(max(values["12"], 0) * rate / 100, 2)
    values["15"] = values["13"] - values["14"]
    values["16"] = flt(previous, 2)
    values["17"] = values["15"] - values["16"]
    # Inclusion in a return and extinguishment are different: only the part
    # that offsets a positive object consumes the carried stock (140.4.4).
    extinguished = min(used, max(values["12"] + used, 0))
    return {key: flt(value, 2) for key, value in values.items()}, flt(values["18"] - extinguished, 2)


def advance_values(manual, dividends, rate, previous=0):
    """The appendix АВ (ПКУ ст. 57.1¹): `dividends` — (paid, of them to individuals) of the ledger, replaced by the
    manual lines; line 4 (the excess over the object of the year the dividends are paid for) is manual or given in
    `dividends[2]`. 5 = 1 − 1.1 − 1.2 − 1.3 − 2 − 3, not below 0 and not above 4; 6 = 5 × rate / 100."""
    paid, individuals, excess = dividends
    av = {code: flt(manual.get(code), 2) for code in AV_MANUAL}
    if "av_1" not in manual:
        av["av_1"] = flt(paid, 2)
    if "av_1_1" not in manual:
        av["av_1_1"] = flt(individuals, 2)
    if "av_4" not in manual:
        av["av_4"] = flt(excess, 2)
    if any(value < 0 for value in av.values()):
        frappe.throw(frappe._("Manual amounts must not be negative"))
    base = av["av_1"] - av["av_1_1"] - av["av_1_2"] - av["av_1_3"] - av["av_2"] - av["av_3"]
    av["av_5"] = flt(min(max(base, 0), av["av_4"]), 2)
    av["av_6"] = flt(av["av_5"] * rate / 100, 2)
    av["av_prev"] = flt(previous, 2)
    return av


def _manual(filters):
    names = frappe.get_list("Regulated Report", filters={
        "organization": filters.organization, "report_kind": REPORT_KIND,
        "year": cint(filters.year), "period_number": cint(filters.period_number) or 1,
        "periodicity": filters.get("periodicity") or "quarter",
        "report_type": filters.get("report_type") or "original",
        "status": ["not in", ["rejected", "outdated"]],
        "docstatus": ["!=", 2],
    }, pluck="name", order_by="creation desc", limit_page_length=1)
    if not names:
        return {}
    doc = frappe.get_doc("Regulated Report", names[0])
    result = {}
    for row in doc.rows:
        if row.row_code not in MANUAL_CODES or not row.is_manual:
            continue
        if row.row_code in result:
            frappe.throw(frappe._("Duplicate manual row {0}").format(row.row_code))
        if flt(row.value) and not (row.source or "").strip():
            frappe.throw(frappe._("Manual row {0} requires a documented source").format(row.row_code))
        result[row.row_code] = row.value
    if result.get("18") and "loss_used" not in result:
        frappe.throw(frappe._("Specify the used loss breakdown, including zero"))
    if not cint(filters.get("manual_differences", 1)):
        result = {k: v for k, v in result.items() if k not in ("10", "11")}
    return result


def previous_period_end(filters, end):
    """The end of the previous reporting period of the year (a cumulative declaration), None for the first quarter and
    for a payer with the annual period only."""
    if (filters.get("periodicity") or "quarter") == "year" or end.month <= 3:
        return None
    return add_days(date(end.year, end.month - 2, 1), -1)


def previous_values(filters, end):
    """{"15": tax, "av_6": advance} of the previous reporting period of the year: the declaration of that period kept in
    BeeOne (its lines), else the calculation of that period."""
    previous_end = previous_period_end(filters, end)
    if not previous_end:
        return {}
    names = frappe.get_all("Regulated Report", filters={
        "organization": filters.organization, "report_kind": REPORT_KIND, "period_to": previous_end,
        "status": ["not in", ["rejected", "outdated"]], "docstatus": ["!=", 2],
    }, pluck="name", order_by="creation desc", limit_page_length=1)
    if names:
        rows = {r.row_code: flt(r.value, 2) for r in frappe.get_all(
            "Regulated Report Row", filters={"parent": names[0], "parenttype": "Regulated Report"},
            fields=["row_code", "value"], limit_page_length=0)}
        if "15" in rows:
            return {"15": rows["15"], "av_6": rows.get("av_6", 0.0)}
    from beeone_app.ledger.policy import ledger_enabled_on

    if not ledger_enabled_on(filters.organization, previous_end):
        # the ledger started after that period (T-2865): there is nothing to calculate it from
        return {}
    values, _remaining, av = _calculate(frappe._dict(
        filters, year=previous_end.year, periodicity="quarter", period_number=previous_end.month // 3, cumulative=1,
        report_type="original"))
    return {"15": values["15"], "av_6": av["av_6"]}


def dividends(organization, start, end):
    """(paid, of them to individuals, the excess over the object): the debit turnover of 671 in the period (the
    payment and the tax withheld); the excess — over the positive object of the annual declaration of the previous
    year kept in BeeOne (all the dividends without it)."""
    rows = frappe.db.sql(
        """select e.amount, e.subconto_dr_1 as counterparty, e.subconto_dr_doctype_1 as doctype
        from "tabLedger Entry" e where e.organization = %s and e.posting_date >= %s and e.posting_date <= %s
          and e.account_dr like %s""", (organization, start, end, f"{DIVIDENDS_ACCOUNT}%"), as_dict=True)
    paid = individuals = 0.0
    for row in rows:
        paid += flt(row.amount)
        if row.doctype == "Counterparty" and row.counterparty:
            kind = frappe.db.get_value("Counterparty", row.counterparty, "counterparty_kind")
            if kind and kind != "legal_entity":
                individuals += flt(row.amount)
    object_ = 0.0
    found = frappe.get_all("Regulated Report", filters={
        "organization": organization, "report_kind": REPORT_KIND, "year": start.year - 1,
        "period_to": date(start.year - 1, 12, 31), "status": ["not in", ["rejected", "outdated"]],
        "docstatus": ["!=", 2]}, pluck="name", order_by="creation desc", limit_page_length=1)
    if found:
        object_ = flt(frappe.db.get_value("Regulated Report Row", {"parent": found[0], "row_code": "12"}, "value"))
    return flt(paid, 2), flt(individuals, 2), flt(max(paid - max(object_, 0), 0), 2)


def calculate(filters):
    values, remaining, _av = _calculate(filters)
    return values, remaining


def _calculate(filters):
    from beeone_app.company.policy import policy_on_date
    from beeone_app.company.tax_parameters import tax_parameter
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.policy import ledger_enabled_on
    from beeone_app.ledger.report.income_statement_f2.formulas import evaluate
    from beeone_app.ledger.report.tax_differences_report.tax_differences_report import resolve_apply_differences
    from beeone_app.ledger.tax_differences import declaration_differences

    filters = frappe._dict(filters or {})
    start, end, current_start = period(filters)
    if not filters.get("organization"):
        frappe.throw(frappe._("Organization is required"))
    frappe.get_doc("Organization", filters.organization).check_permission("read")
    policy = policy_on_date(filters.organization, end)
    legal = frappe.db.get_value("Organization", filters.organization, "legal_entity_kind") == "legal_entity"
    if not legal or not policy or policy.tax_system != "general" or not ledger_enabled_on(filters.organization, end):
        frappe.throw(frappe._("Для ТОВ потрібен регламентований бухоблік"))
    formulas = [
        {"code": code, "formula": formula} for code, formula in (
            ("01", "ЧК(70)"), ("02", "ЧК(71)"), ("03", "ЧК(72) + ЧК(73) + ЧК(74)"),
            ("05", "ЧД(90)"), ("06", "ЧД(92) + ЧД(93) + ЧД(94)"), ("07", "ЧД(95) + ЧД(96) + ЧД(97)"))
    ]
    accounts = evaluate(formulas, filters.organization, start, end)
    # line 09 is the financial result before tax of Ф2 (2290 profit, 2295 loss) for the same dates
    f2 = evaluate(F2_SECTION1_LINES, filters.organization, start, end)
    accounts["09"] = flt(f2["2290"] - f2["2295"], 2)
    rate = tax_parameter("profit_tax_rate", filters.organization, end)
    if rate is None:
        frappe.throw(frappe._("Profit tax rate is not configured for the reporting period"))
    differences = None
    if start == date(end.year, 1, 1) and resolve_apply_differences(filters.organization, start, end):
        differences = declaration_differences(filters.organization, start, end)
    manual = _manual(filters)
    previous = previous_values(filters, end)
    values, remaining = form_values(accounts, manual, flt(rate), previous.get("15", 0), differences)
    av = advance_values(manual, dividends(filters.organization, start, end), flt(rate), previous.get("av_6", 0))
    return values, remaining, av


REPORT = "Profit Tax Return"


def get_report_structure(filters=None):
    """The tab «Структура» of the declaration: the lines as the blank has them (the only level is the line of the
    form); no resources (one amount a line)."""
    return structure.form_structure()


def execute(filters=None):
    filters = frappe._dict(filters or {})
    values, remaining, av = _calculate(filters)
    codes = ("10", "11", "18") if filters.get("variant") == "tax_differences_calculation" else values
    rows = [{"line": code, "indicator": LINE_TITLES[int(code) - 1], "amount": values[code],
             "section": "adjustments" if code in ("10", "11", "18") else "declaration",
             "loss_remaining": remaining if code == "18" else None} for code in codes]
    if filters.get("variant") != "tax_differences_calculation" and (av["av_1"] or av["av_6"] or av["av_prev"]):
        rows += [{"line": code, "indicator": AV_TITLES[code], "amount": av[code], "section": "appendix_av",
                  "loss_remaining": None} for code in AV_TITLES]
    return structure.stacked(REPORT, get_columns(), rows, get_report_structure(filters))
