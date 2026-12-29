# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The values of a Regulated Report for the cells of its blank (render.py): the requisites of the payer and of the
period under every name the 1С blanks use (HNAME / ОргНазв, HTIN / ОргКодЕДРПОУ / ЕДРПОУ, the digit boxes of the year,
the month, the TIN of the head…) and the lines of the report by the names of the fields of the form (R11GA, _П10004,
П40003…). `printable(doc)` gives the HTML of the sheets to print."""

import re

import frappe
from frappe.utils import flt, formatdate, getdate

from beeone_app.tax_reporting.blanks import render

# the blank of a kind; the financial statements by the form of the accounting policy
BLANKS = {"vat_return": "vat_return", "profit_return": "profit_return", "ep_llc": "ep_llc", "ep_fop": "ep_fop",
          # the Податковий розрахунок (4ДФ, Д1): 1С has no full blank of it (it was filled in «FREDO Звіт»)
          "fin_cash_flow": "fin_cash_flow",
          "fin_equity": "fin_equity", "fin_notes": "fin_notes", "excise_return": "excise_return",
          "hire_notice": "hire_notice", "stat_labour": "stat_labour", "stat_vacancies": "stat_vacancies",
          "stat_disabled": "stat_disabled", "stat_services": "stat_services",
          "stat_wage_debt": "stat_wage_debt", "stat_investments": "stat_investments",
          "stat_wholesale": "stat_wholesale", "stat_retail_stock": "stat_retail_stock",
          "stat_services_trade": "stat_services_trade", "stat_ict": "stat_ict"}
FIN_FORMS = {"full": ["fin_f1", "fin_f2"], "small": ["fin_small"], "micro": ["fin_micro"]}

# the lines of the VAT return of BeeOne -> the fields of the declaration (наказ МФУ № 21 у редакції № 400 від 09.08.2024):
# 2.1 the export at 0 %, 2.2 the exempt export, 3 the other 0 %, 4.x the compensating liabilities (art. 198.5 / 199.1),
# 5 / 5.1 the supplies outside the scope (art. 196, «5»; art. 186.2 / 186.3, «5.2») with the exempt ones («4») in 5.1: R50 = R51 + «5» + «5.2», 10.x the credit by rate, 11.x the import by customs
# declarations, 14 the adjustments of the credit, 19.1-21 by art. 200.1 / 200¹.3 (report/vat_return LINE_TITLES)
VAT_FIELDS = {"R11GA": ["1"], "R11GB": ["6.1"], "R12GA": ["3.7"], "R12GB": ["6.7"], "R13GA": ["3.14"], "R13GB": ["6.14"],
              "R21GA": ["F2.1A"], "R22GA": ["F2.2A"], "R30GA": ["F3A"],
              "R41GA": ["F4.1A"], "R41GB": ["F4.1B"], "R42GA": ["F4.2A"], "R42GB": ["F4.2B"], "R43GA": ["F4.3A"],
              "R43GB": ["F4.3B"],
              "R411GA": ["F4.1.1A"], "R411GB": ["F4.1.1B"], "R421GA": ["F4.2.1A"], "R421GB": ["F4.2.1B"],
              "R431GA": ["F4.3.1A"], "R431GB": ["F4.3.1B"], "R50GA": ["4", "5", "5.2"], "R51GA": ["4"], "R90GB": ["10.1"],
              "R101GA": ["F10.1A"], "R101GB": ["F10.1B"], "R102GA": ["F10.2A"], "R102GB": ["F10.2B"],
              "R103GA": ["F10.3A"], "R103GB": ["F10.3B"], "R104GA": ["F10.4A"],
              "R111GA": ["F11.1A"], "R111GB": ["F11.1B"], "R112GA": ["F11.2A"], "R112GB": ["F11.2B"],
              "R113GA": ["F11.3A"], "R113GB": ["F11.3B"], "R114GA": ["F11.4A"],
              "R140GA": ["F14A"], "R140GB": ["F14B", "15"], "R160GB": ["19"], "R161GB": ["19"], "R170GB": ["16.1"],
              "R180GB": ["20"], "R190GB": ["18"], "R191G3": ["F19.1G3"], "R191GB": ["F19.1"], "R200GB": ["F20"],
              "R201GB": ["F20.1"], "R202GB": ["F20.2"], "R2021GB": ["21"], "R2022GB": ["F20.2.2"],
              "R203GB": ["F20.3"], "R210GB": ["22"]}
# Ф4: the columns of the form (3 зареєстрований … 10 разом) of the table «Ф4» of the report
EQUITY_COLUMNS = {"registered": 3, "revaluation": 4, "additional": 5, "reserve": 6, "retained": 7, "unpaid": 8,
                  "withdrawn": 9, "total": 10}


def money(value):
    value = flt(value, 2)
    if not value:
        return ""
    text = f"{abs(value):,.2f}".replace(",", " ").replace(".", ",")
    return f"({text})" if value < 0 else text


def number(value):
    value = flt(value)
    if not value:
        return ""
    return money(value) if value != int(value) else f"{int(value):,}".replace(",", " ")


def _digits(prefix, text, count, values, start=1):
    for n, ch in enumerate((text or "")[:count]):
        values[f"{prefix}{n + start}"] = ch


def _person(organization, kind):
    row = frappe.db.get_value("Responsible Person", {"organization": organization, "responsible_kind": kind},
                              ["person_name", "employee"], as_dict=True, order_by="valid_from desc")
    if not row:
        return "", ""
    name, tin = row.person_name or "", ""
    if row.employee:
        individual = frappe.db.get_value("Employee", row.employee, "individual")
        if individual:
            person = frappe.db.get_value("Individual", individual, ["full_name", "tax_id"], as_dict=True) or {}
            name, tin = name or person.get("full_name") or "", person.get("tax_id") or ""
    return name, tin


def header(doc):
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "rnokpp", "vat_number",
                                                                  "legal_address", "phone", "email", "main_kved"],
                              as_dict=True) or {}
    name = org.full_name or org.title or doc.organization
    code = org.edrpou or org.rnokpp or ""
    head, head_tin = _person(doc.organization, "head")
    buh, buh_tin = _person(doc.organization, "chief_accountant")
    end = getdate(doc.period_to) if doc.get("period_to") else getdate()
    filled = getdate(doc.get("filed_on") or doc.get("posting_date") or getdate())
    v = {
        "HNAME": name, "ОргНазв": name, "ОргНазвание": name, "HTIN": code, "ОргКодЕДРПОУ": code, "ЕДРПОУ": code,
        "HNPDV": org.vat_number or "", "HLOC": org.legal_address or "", "ADRESS": org.legal_address or "",
        "FIRM_ADR": org.legal_address or "", "HTEL": org.phone or "", "Телефон": org.phone or "",
        "HEMAIL": org.email or "", "email": org.email or "", "EMAIL": org.email or "", "ЕлПочта": org.email or "",
        "HSTI": doc.get("tax_office_code") or "", "HBOS": head, "ОргДиректор": head, "ОргДиректорИмя": head,
        "HBUH": buh, "ОргБухгалтер": buh, "HKBOS": head_tin, "HKBUH": buh_tin, "ОргКодКВЕД": org.main_kved or "",
        "ОргВЭД": org.main_kved or "", "HFILL": formatdate(filled, "dd.MM.yyyy"),
        "ДатаКонцаПериодаОтчетаГод": str(end.year), "ДатаКонцаПериодаОтчетаМесяц": f"{end.month:02d}",
        "ДатаКонцаПериодаОтчетаЧисло": str(end.day), "ДатаБаланса": formatdate(end, "dd.MM.yyyy"),
        "HZY": str(doc.get("year") or end.year), "HHY": str(doc.get("year") or end.year), "PERIOD": str(end.year),
        "ПериодОтчета": formatdate(end, "MMMM yyyy"),
    }
    kind = doc.get("report_type") or "original"
    v["HZ" if kind == "original" else "HZN" if kind == "new_original" else "HZU"] = "X"
    _digits("Год", str(doc.get("year") or end.year), 4, v)
    if doc.get("periodicity") == "month":
        _digits("Мес", f"{end.month:02d}", 2, v)
        v["HZM"] = str(end.month)
    elif doc.get("periodicity") == "quarter":
        v["HZKV"] = v["H1KV"] = str((end.month - 1) // 3 + 1)
    _digits("ИННРук", head_tin, 10, v)
    _digits("ИННГБ", buh_tin, 10, v)
    _digits("ЕДРПОУ_", code, 8, v)
    day = formatdate(filled, "ddMMyyyy")
    for name_, ch in zip(("Д1", "Д2", "Д4", "Д5", "Д7", "Д8", "Д9", "Д10"), day):
        v[name_] = ch
    return v


def lines(doc, sheet):
    """The lines of the report by the names of the blank: an explicit map of the kind, else the field of the line code
    (R{code}G3, П{code}3/4, _П{code}3…) that lies in the print area (1С keeps service columns with the same codes out of
    it); a balance line gives its start and its end."""
    last_col, _last_row = render._print_area(sheet)
    names = {n for n, a in sheet["names"].items() if 0 <= a[0] <= last_col}
    values = {}
    rows = {r.row_code: r for r in doc.get("rows") or []}
    if doc.report_kind == "vat_return":
        for field, codes in VAT_FIELDS.items():
            total = sum(flt(rows[c].value) for c in codes if c in rows)
            values[field] = money(total)
        return values
    for code, row in rows.items():
        key = re.sub(r"\D", "", code)
        if not key:
            continue
        value = row.text_value or (number(row.value) if (doc.report_kind or "").startswith("stat_") else money(row.value))
        opening = None
        if (row.formula or "").startswith("opening="):
            opening = money(flt(row.formula.split("=", 1)[1]))
        # the visible cells first: «П1010 4» is the cell of the form, «_П1010 4» a service column of 1С
        for name in (f"П{key}4", f"ПП{key}4", f"_П{key}4", f"_ПП{key}4") if opening is not None else ():
            if name in names:
                values[name] = value
                values[name[:-1] + "3"] = opening
                break
        else:
            name = None
        if name and opening is not None:
            continue
        for name in (f"П{key}3", f"ПП{key}3", f"_П{key}3", f"_ПП{key}3", f"R{key}G3", f"R{key.zfill(3)}G3",
                     f"R0{key}G3", f"R_{key}", f"R_{key.zfill(2)}", f"П{key}_3"):
            if name in names and name not in values:
                values[name] = value
                break
    if doc.report_kind == "fin_equity":
        import json

        for r in doc.get("appendix_rows") or []:
            data = json.loads(r.data or "{}")
            for column, number_ in EQUITY_COLUMNS.items():
                if data.get("row") and data.get(column) not in (None, ""):
                    values[f"П{data['row']}{number_}"] = money(data[column])
    return values


def blanks_of(doc):
    if doc.report_kind == "fin_statement":
        from beeone_app.ledger.policy import policy_on

        form = (policy_on(doc.organization, doc.period_to) or {}).get("statement_form") or "full"
        return [render.load(n) for n in FIN_FORMS.get(form, FIN_FORMS["full"])]
    name = BLANKS.get(doc.report_kind)
    return [render.load(name)] if name else []


HEADER_NAME = re.compile(r"^(H|Год|Мес|Инд|ИНН|Д\d|ЕДРПОУ|Орг|Дата|КАТОТТГ|KVED|EMAIL|email|C_)")


def form_module(kind):
    """The module of the form of the kind (blanks/forms/<kind>.py), None for the generic filling."""
    import importlib

    try:
        return importlib.import_module(f"beeone_app.tax_reporting.blanks.forms.{kind}")
    except ModuleNotFoundError:
        return None


def printable(doc):
    """The HTML of the pages of the report on its blanks (None when the kind has no blank).

    A form module (blanks/forms/<kind>.py) gives the pages itself — `pages(doc, head)` → [(blank sheet, values,
    tables)] — the exact values of every line, the rows of its tables, its own pages (a title page the blank of 1С has
    not); without it the first sheet and the sheets the lines of the report get into are printed."""
    head = header(doc)
    module = form_module(doc.report_kind)
    if module and hasattr(module, "pages"):
        pages = module.pages(doc, head)
    else:
        blanks = [b for b in blanks_of(doc) if b and b.get("sheets")]
        if not blanks:
            return None
        pages = []
        for data in blanks:
            for n, sheet in enumerate(data["sheets"]):
                names = set(sheet["names"])
                values = {**head, **lines(doc, sheet)}
                has_data = any(v for k, v in values.items() if k in names and not HEADER_NAME.match(k))
                if n == 0 or has_data:
                    pages.append((sheet, values, {}))
    if not pages:
        return None
    out = []
    for page in pages:
        if isinstance(page, str):  # a page drawn by the form module itself
            out.append(f'<div class="hf-blank-page">{page}</div>')
            continue
        sheet, values, tables = page
        if tables:
            sheet = render.expand(sheet, tables)
            values = {**values, **render.table_values(tables)}
        sheet = render.fit(sheet)
        out.append(f'<div class="hf-blank-page">{render.html(sheet, values)}</div>')
    return f"<style>{render.CSS}</style>" + "".join(out)


PORTRAIT, LANDSCAPE = 733, 1062  # px: A4 − 2 × 8 mm at 96 dpi, as «Друк» of the page «Регламентована звітність»
DRAWN_WIDE = 1300  # px: the natural width of a page drawn by a form module with a table of many columns (Д1)
PRINT_CSS = """
@page { size: A4; margin: 8mm; }
@page land { size: A4 landscape; margin: 8mm; }
.print-format { padding: 0 !important; margin: 0 !important; max-width: none !important; }
"""


def page_width(html):
    """Width of a page of the blank, px: of its fixed table; a page the form module draws itself is as wide as the
    sheet, a table with 16 and more columns needs more."""
    fixed = [int(w) for w in re.findall(r'<table[^>]*style="[^"]*width:(\d+)px', html)]
    if fixed:
        return max(fixed)
    columns = max((len(re.findall(r"<t[dh][\s>]", row)) for row in html.split("<tr")), default=0)
    return DRAWN_WIDE if columns >= 16 else 0


def fit_pages(html):
    """Every page fits the sheet on its own: a wide one (Д1, the register of tax invoices) goes to a landscape sheet in
    the browser; the server PDF has one orientation for the whole file, there it is scaled to the portrait width."""
    mark = '<div class="hf-blank-page">'
    head, *pages = html.split(mark)
    rules, out = [], []
    for n, page in enumerate(pages):
        width = page_width(page)
        if width <= PORTRAIT:
            out.append(mark + page)
            continue
        # the portrait forms of 1С are 850–1010 px wide (scaled to the sheet), the landscape ones 1100 px and more
        land = width > LANDSCAPE
        rules.append(f".hf-fit-{n}{{zoom:{PORTRAIT / width:.3f}}}")
        if land:
            rules.append(f"@supports (page: land){{.hf-fit-{n}{{page:land;zoom:{min(1, LANDSCAPE / width):.3f}}}}}")
        out.append(f'<div class="hf-blank-page hf-fit-{n}">' + page)
    return f"<style>{PRINT_CSS}{''.join(rules)}</style>" + head + "".join(out)


def print_html(doc):
    """The HTML of «Друк» for the print format «Бланк» (jinja): the blank, else the form of the screen."""
    from beeone_app.tax_reporting import view

    blank = printable(doc)
    return fit_pages(blank) if blank else view.render(doc)
