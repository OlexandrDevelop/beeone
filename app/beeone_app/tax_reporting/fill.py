# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Заповнити все» of a Regulated Report (docs/звітність/регламентований-звіт.md, А1 + А2 in one command, user
2026-11-24: one button and everything is on the screen).

The generator of the kind (Report Kind.generator — the script report of the form) is run for the organization and the
period of the document; its lines go to «Показники» (a manual value is kept), its appendices to «Додатки» / «Рядки
додатків», its control ratios to «Перевірки»; the sums to pay / to refund, the deadlines, the form version and the
status follow. A kind whose generator gives a table (the books, the 4ДФ, the RRO report) has its rows as the rows of
its appendix. The statistical kinds keep their own filling (statistics.fill).
"""

import calendar
import importlib
import json
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

# kind -> lines whose sum is the tax to pay (a negative sum is a refund); VAT: line 20 to pay, line 21 to refund
PAY_LINES = {
    "vat_return": (("20",), ("21",)),
    "profit_return": (("17",), ()),
    "ep_llc": (("8",), ()),
    "ep_fop": (("15",), ()),
    "property_income_return": (("10", "11"), ()),
}
LINE_FIELDS = ("line", "row_code", "code", "line_code")
TITLE_FIELDS = ("indicator", "row_title", "line_name", "title", "label", "description")
VALUE_FIELDS = ("base", "vat_amount", "amount", "value", "sum", "current", "closing")
# appendix codes of the kind (cyrillic, docs «Коди форм XML») -> of the generator and its checks (latin)
APPENDIX_CODES = {"Д1": "D1", "Д5": "D5"}
PASSED, WARNING, ERROR = "Пройдено", "Попередження", "Помилка"
# the table of a table form (no appendix of the kind) — its code (at most 10 characters) and title (view.APPENDIX_TITLES)
TABLE_CODES = {"book_income": "КД", "book_income_expense": "КДВ", "retail_report": "РРО", "ssc_report": "ЄСВ", "tax_calc_pit": "4ДФ",
               "fin_equity": "Ф4", "hire_notice": "ПП", "stat_prices_industry": "ЦП", "vat_payer_table": "ТД",
               "objects_20opp": "20ОПП", "tax_benefits": "ПП",
               "vat_stop_explanation": "ДОК"}
TABLE_CODES.update({"land_tax": "ОБ", "real_estate_tax": "ОБ", "transport_tax": "ОБ"})
MONTHS = {"month": 1, "quarter": 3, "half_year": 6, "nine_months": 9, "year": 12}


# ---------------------------------------------------------------- the period


def set_period(doc):
    """Year, number and dates of the period agree: from «Період з» when it is filled, else from the year and number."""
    periodicity = doc.get("periodicity")
    if not periodicity and doc.get("report_kind"):
        from beeone_app.tax_reporting.data.report_kinds import periodicity_for

        periodicity = periodicity_for(doc.report_kind, doc.get("organization"))[0]
        doc.periodicity = periodicity
    periodicity = periodicity or "month"
    if periodicity == "custom":
        if not (doc.get("period_from") and doc.get("period_to")):
            frappe.throw(_("Вкажіть період звіту"))
        doc.year = doc.year or getdate(doc.period_from).year
        return
    span = MONTHS[periodicity]
    if doc.get("period_from"):
        start = getdate(doc.period_from)
        doc.year = start.year
        doc.period_number = 1 if span >= 6 else (start.month - 1) // span + 1
    if not (doc.get("year") and doc.get("period_number")):
        frappe.throw(_("Вкажіть період звіту"))
    year, number = cint(doc.year), cint(doc.period_number)
    if span >= 6:  # half-year, nine months and year run from January
        first, last = 1, span
    else:
        first, last = (number - 1) * span + 1, number * span
    doc.period_from = date(year, first, 1)
    doc.period_to = date(year, last, calendar.monthrange(year, last)[1])


def _working_day(day):
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def set_deadlines(doc, kind):
    """The last day to file: the period end + the days of the kind (a weekend moves to Monday); to pay: then + days."""
    from beeone_app.tax_reporting.data.report_kinds import periodicity_for

    _periodicity, deadline_days = periodicity_for(kind.get("code") or kind.get("name"), doc.get("organization"))
    if deadline_days is None:
        deadline_days = kind.get("deadline_days")
    if (kind.get("code") or kind.get("name")) == "ep_fop" and doc.get("periodicity") == "quarter":
        deadline_days = 40  # the 3rd group files quarterly: 40 days after the quarter (ПКУ п. 296.3), not the annual 60
    if not doc.get("period_to") or not deadline_days:
        return
    filing = _working_day(add_days(getdate(doc.period_to), cint(deadline_days)))
    doc.filing_deadline = filing
    if kind.get("payment_days"):
        doc.payment_deadline = _working_day(add_days(filing, cint(kind.payment_days)))


# ---------------------------------------------------------------- the requisites

REGIMES = {
    ("individual_entrepreneur", "simplified_1"): "fop_ep1", ("individual_entrepreneur", "simplified_2"): "fop_ep2",
    ("individual_entrepreneur", "simplified_3"): "fop_ep3", ("individual_entrepreneur", "simplified_4"): "fop_ep4",
    ("individual_entrepreneur", "general"): "fop_general",
    ("legal_entity", "general"): "llc_general", ("legal_entity", "simplified_3"): "llc_ep3",
}


def set_requisites(doc):
    """What the user does not enter: the time, the regime and the VAT payer on the period end (the accounting policy),
    the snapshot of the parameters, the form version, the code of the tax authority and the signer of the filing
    settings, the responsible (the employee of the user). Runs at every write; a value the user chose stays."""
    from frappe.utils import nowtime

    from beeone_app.company import policy as policies

    doc.posting_time = doc.get("posting_time") or nowtime()
    doc.status = doc.get("status") or "draft"
    if doc.get("period_from") and not doc.get("year"):
        doc.year = getdate(doc.period_from).year
    if doc.get("report_kind") and not doc.get("form_version"):
        doc.form_version = frappe.db.get_value("Report Kind", doc.report_kind, "form_version")
    if not doc.get("organization"):
        return
    on = getdate(doc.get("period_to") or doc.get("posting_date") or frappe.utils.nowdate())
    found = policies.policy_on_date(doc.organization, on) or {}
    kind = frappe.db.get_value("Organization", doc.organization, "legal_entity_kind") or "legal_entity"
    regime = REGIMES.get((kind if kind == "individual_entrepreneur" else "legal_entity", found.get("tax_system") or "general"))
    doc.regime = regime or doc.get("regime")
    doc.vat_payer = int(bool(found.get("vat_payer")))
    doc.parameters_snapshot = json.dumps({"date": str(on), "regime": doc.regime, "vat_payer": doc.vat_payer,
                                          "policy": {k: found.get(k) for k in found}}, ensure_ascii=False, default=str)
    setting = frappe.db.get_value("Reporting Setting", {"organization": doc.organization, "disabled": 0},
                                  ["name", "tax_office_code"], as_dict=True)
    if setting and not doc.get("tax_office_code"):
        doc.tax_office_code = setting.tax_office_code
    if setting and not doc.get("signer"):
        doc.signer = frappe.db.get_value("Reporting Setting Signer", {"parent": setting.name, "role": "Керівник"}, "employee")
    if not doc.get("signer"):
        doc.signer = frappe.db.get_value("Responsible Person", {"organization": doc.organization, "responsible_kind": "head",
                                                                "employee": ["is", "set"]}, "employee")
    if not doc.get("responsible"):
        doc.responsible = frappe.db.get_value("Employee", {"user": frappe.session.user}, "name") \
            if frappe.get_meta("Employee").has_field("user") else None


# ---------------------------------------------------------------- the generator


def generator(kind):
    """The module of the generator: the path of the kind is the package of the script report or the module itself."""
    path = (kind.get("generator") or "").strip()
    if not path:
        frappe.throw(_("Для виду звіту «{0}» не задано генератор").format(kind.title or kind.name))
    module = importlib.import_module(path)
    if not hasattr(module, "execute"):
        module = importlib.import_module(f"{path}.{path.rsplit('.', 1)[-1]}")
    return module


def filters_of(doc, kind):
    """The filters of the generator from the document (every generator takes the ones it knows)."""
    start, end = getdate(doc.period_from), getdate(doc.period_to)
    return frappe._dict(
        organization=doc.organization, year=cint(doc.year), period_number=cint(doc.period_number) or 1,
        periodicity=doc.periodicity, report_type=doc.get("report_type") or "original", report_kind=kind.name,
        period_from=start, period_to=end, date_from=start, date_to=end, report_date=end,
        quarter=(end.month - 1) // 3 + 1, variant=None,
    )


def _first(row, fields):
    for field in fields:
        value = row.get(field)
        if value not in (None, ""):
            return field, value
    return None, None


def _rows_of(data):
    """(lines, table): the lines of the form (a row with a line code) and the rows of a table form."""
    lines, table = [], []
    for row in data or []:
        if not isinstance(row, dict) or row.get("is_total") or row.get("bold") and not _first(row, LINE_FIELDS)[1]:
            continue
        _f, code = _first(row, LINE_FIELDS)
        if code:
            field, value = _first(row, VALUE_FIELDS)
            # a balance form (Ф1): the end of the period is the value, the start goes beside it
            opening = row.get("opening") if isinstance(row.get("closing"), (int, float)) else None
            if opening is not None:
                field, value = "closing", row["closing"]
            lines.append({
                # «Розділ» and «Показник» are mandatory columns: a form without sections is one section «Показники»
                "section": str(row.get("section") or row.get("group") or "declaration")[:140],
                "row_code": str(code),
                "row_title": _(str(_first(row, TITLE_FIELDS)[1] or f"Рядок {code}"))[:140],
                "value": flt(value) if isinstance(value, (int, float)) else 0,
                "text_value": "" if value is None or isinstance(value, (int, float)) else str(value)[:140],
                "formula": f"opening={flt(opening)}" if opening is not None else (field or ""),
                "source": str(row.get("source") or "")[:140],
            })
        else:
            table.append(row)
    return lines, table


def _merge(existing, computed):
    """The computed lines in the order of the form; a line changed by hand keeps its value and its source."""
    manual = {(r.get("section") or "", r.get("row_code")): r for r in existing if r.get("is_manual")}
    out = []
    for row in computed:
        old = manual.get((row["section"], row["row_code"]))
        if old is not None:
            row = {**row, "value": old.get("value"), "text_value": old.get("text_value"), "is_manual": 1,
                   "source": old.get("source")}
        out.append(row)
    return out


def _json(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def _appendix_rows(module, filters, kind, table):
    """{appendix code: [rows]}: the appendices the generator builds (VAT D1/D5), else the table of a table form."""
    out = {}
    if hasattr(module, "build_appendices"):
        try:
            out.update(module.build_appendices(filters) or {})
        except frappe.ValidationError:
            # a row without the TIN stops the build of the appendix: the filling goes on, the check VAT-3 names it
            frappe.local.message_log = []
            d1, d5 = module.appendix_rows(filters)
            out.update({code: rows for code, rows in (("D1", d1), ("D5", d5)) if rows})
    elif table:
        code = APPENDIX_CODES.get(kind.appendices[0].appendix_code, kind.appendices[0].appendix_code) \
            if kind.get("appendices") else TABLE_CODES.get(kind.name, kind.name[:10])
        out[code] = table
    return out


def _appendix_row(code, number, row):
    source_type, source = row.get("source_type") or row.get("registrar_type"), row.get("source") or row.get("registrar")
    data = {k: v for k, v in row.items()
            if k not in ("appendix_code", "line_no", "source", "source_type", "indent", "bold", "drill", "tones")
            and not k.startswith("drill_") and not k.startswith("bo_") and v not in (None, "")}
    linked = source_type and source and frappe.db.exists("DocType", source_type) and frappe.db.exists(source_type, source)
    return {"appendix_code": code, "line_no": number, "data": _json(data),
            "source_document_type": source_type if linked else None, "source_document": source if linked else None}


def _checks(module, filters, doc):
    """The control ratios of the generator, then the requisites of the filing (code of the authority, payer code,
    signer) as warnings."""
    out = list(module.run_controls(filters)) if hasattr(module, "run_controls") else []
    if doc.get("report_kind") == "vat_return" and filters:
        out += _first_event_checks(doc, filters)
    org = frappe.db.get_value("Organization", doc.organization, ["edrpou", "rnokpp"], as_dict=True) or {}
    for code, ok, text in (
        ("REQ-1", bool(org.get("edrpou") or org.get("rnokpp")), "Код ЄДРПОУ / РНОКПП організації заповнено"),
        ("REQ-2", bool(doc.get("tax_office_code")), "Код органу ДПС заповнено"),
        ("REQ-3", bool(doc.get("signer")), "Підписанта вказано"),
    ):
        out.append({"check_code": code, "check_text": _(text), "result": PASSED if ok else WARNING,
                    "message": "" if ok else _("Заповніть перед підписанням"), "row_ref": ""})
    return out


def _first_event_checks(doc, filters):
    """Why a line may be empty: the first events of the period with no tax invoice yet (issued — write the invoices
    with the «Генератор податкових накладних»; received — the incoming invoices are not registered yet)."""
    out = []
    for code, direction, text, hint in (
        ("VAT-8", "issued", "Перша подія без податкових накладних (зобов'язання)",
         "{0} док., ПДВ {1} грн: випишіть податкові накладні («Генератор податкових накладних»)"),
        ("VAT-9", "received", "Перша подія без вхідних податкових накладних (кредит)",
         "{0} док., ПДВ {1} грн: кредит з'явиться після реєстрації вхідних ПН постачальників"),
    ):
        rows = frappe.db.sql(
            """select event_document, sum(vat_amount) from `tabVAT First Event`
               where organization = %s and direction = %s and event_date between %s and %s
               group by event_document_type, event_document having sum(vat_amount) > 0.004""",
            (doc.organization, direction, filters.period_from, filters.period_to),
        )
        vat = flt(sum(flt(r[1]) for r in rows), 2)
        out.append({"check_code": code, "check_text": _(text), "result": WARNING if rows else PASSED,
                    "message": _(hint).format(len(rows), f"{vat:,.2f}".replace(",", " ").replace(".", ",")) if rows else "", "row_ref": ""})
    return out


def _amounts(doc, kind_code):
    pay_lines, refund_lines = PAY_LINES.get(kind_code, ((), ()))
    values = {}
    for row in doc.get("rows") or []:
        values[row.row_code] = values.get(row.row_code, 0) + flt(row.value)
    pay = flt(sum(values.get(c, 0) for c in pay_lines), 2)
    refund = flt(sum(values.get(c, 0) for c in refund_lines), 2)
    if pay < 0:
        pay, refund = 0, refund - pay
    doc.amount_to_pay, doc.amount_refund = pay, refund


# ---------------------------------------------------------------- the command


def fill_all(doc):
    """Fill and check the report (see the module docstring); the document is saved by the caller."""
    if not (doc.get("organization") and doc.get("report_kind")):
        frappe.throw(_("Вкажіть організацію і вид звіту"))
    kind = frappe.get_doc("Report Kind", doc.report_kind)
    set_period(doc)
    set_requisites(doc)
    doc.form_version = doc.get("form_version") or kind.get("form_version")
    set_deadlines(doc, kind)
    from beeone_app.tax_reporting import statistics

    if doc.report_kind in statistics.GENERATORS:
        statistics.fill(doc)
        doc.set("checks", _checks(None, None, doc))
    else:
        module = generator(kind)
        filters = filters_of(doc, kind)
        result = module.execute(filters)
        lines, table = _rows_of(result[1] if isinstance(result, (list, tuple)) and len(result) > 1 else [])
        doc.set("rows", _merge([r.as_dict() for r in doc.get("rows") or []], lines))
        appendices = _appendix_rows(module, filters, kind, table)
        doc.set("appendix_rows", [])
        for code, rows in appendices.items():
            for number, row in enumerate(rows, 1):
                doc.append("appendix_rows", _appendix_row(code, number, row))
        doc.set("appendices", [])
        known = [(APPENDIX_CODES.get(a.appendix_code, a.appendix_code), a.appendix_title) for a in kind.get("appendices") or []]
        for code in appendices:
            if code not in dict(known):
                known.append((code, code))
        for code, title in known:
            count = len(appendices.get(code) or [])
            doc.append("appendices", {"appendix_code": code, "appendix_title": title, "include": int(bool(count)),
                                      "rows_count": count, "is_filled": int(bool(count))})
        _amounts(doc, kind.name)
        # the checks of the generator read the stored appendices (VAT-1, VAT-2)
        doc.save()
        doc.set("checks", _checks(module, filters, doc))
    errors = [c for c in doc.get("checks") or [] if (c.get("result") if isinstance(c, dict) else c.result) == ERROR]
    doc.status = "filled" if errors else "checked"
    return doc
