# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Shared helpers of the blanks of the staff and statistical forms (hire notice, 1-ПВ, 3-ПН, 10-ПОІ, 1-послуги …) and of
the forms HiveFirm draws itself (1-підприємництво, 1-ціни (пром), декларація про майновий стан, книги обліку, звіт РРО).

The staff is counted from «Employee History» (the state of every day is the latest record up to it), as 1-ПВ does
(statistics.average_headcount): the employees migrated from 1С have no hire date on the card.
"""

import copy
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import escape_html, flt, formatdate, getdate

from beeone_app.tax_reporting.blanks import render

NON_STAFF = ("civil_contract",)


# ---------------------------------------------------------------- blanks


def sheet(blank, index=0, last_row=None):
    """A copy of a sheet of the blank; `last_row` sets the print area (1С keeps the appendix of the form below it)."""
    data = copy.deepcopy(render.load(blank)["sheets"][index])
    if last_row is not None:
        data["names"]["ОбластьПечатиПоВысоте"] = [-1, 0, -1, last_row]
    _spread(data)
    return data


def _spread(data):
    """A text that is not in a merge runs over the empty cells to its right up to the next text, value cell or merge
    (1С draws such rows with another set of columns; in one grid the text would be squeezed into a narrow column)."""
    ncols = len(data["columns"])
    merged, starts = set(), set()
    for c1, r1, c2, r2 in data["merges"]:
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                merged.add((r, c))
    for name, (c1, r1, _c2, _r2) in data["names"].items():
        if c1 >= 0 and r1 >= 0:
            starts.add((r1, c1))
    width = data["columns"]
    for r, row in data["rows"].items():
        for c, (text, _fmt) in sorted(row["cells"].items()):
            if not text.strip() or (r, c) in merged or c >= ncols:
                continue
            k = c + 1
            while k < ncols and (r, k) not in merged and (r, k) not in starts \
                    and not row["cells"].get(k, [""])[0].strip():
                k += 1
            # only a text squeezed into its cell (a wide cell keeps its layout)
            if k - 1 > c and len(text) * 5 > width[c] * 0.86:
                data["merges"].append([c, r, k - 1, r])
                for x in range(c, k):
                    merged.add((r, x))


def num(value, digits=0):
    """A figure of a statistical form: whole persons / hours, thousands with one decimal…; zero is an empty cell."""
    value = flt(value)
    if not value:
        return ""
    q = Decimal(1) if not digits else Decimal(1).scaleb(-digits)
    text = f"{Decimal(str(value)).quantize(q, ROUND_HALF_UP):,}".replace(",", " ").replace(".", ",")
    return text


def money(value):
    return num(value, 2)


def thousand1(value):
    """Hryvnias → thousands with one decimal (1-ПВ, 1-послуги)."""
    return num(flt(value) / 1000, 1)


def day(value):
    return formatdate(value, "dd.MM.yyyy") if value else ""


def digits(prefix, text, count, values, start=1, sep=""):
    for n, ch in enumerate((text or "")[:count]):
        values[f"{prefix}{sep}{n + start}"] = ch


# ---------------------------------------------------------------- the organization


def org_info(organization):
    org = frappe.db.get_value("Organization", organization, ["full_name", "title", "edrpou", "rnokpp", "legal_address",
                                                              "actual_address", "phone", "email", "main_kved",
                                                              "main_bank_account", "legal_entity_kind"],
                              as_dict=True) or frappe._dict()
    bank = frappe.db.get_value("Bank Account", org.main_bank_account, ["iban", "bank", "title"], as_dict=True) \
        if org.main_bank_account else None
    bank_name = ""
    if bank and bank.bank and frappe.db.exists("DocType", "Bank"):
        bank_name = frappe.db.get_value("Bank", bank.bank, "title") or ""
    if bank and not bank_name:
        bank_name = (bank.title or "").replace("Текущий в ", "").replace("Поточний в ", "")
    return frappe._dict(
        name=org.full_name or org.title or organization, code=org.edrpou or org.rnokpp or "",
        address=org.legal_address or "", place=org.actual_address or org.legal_address or "", phone=org.phone or "",
        email=org.email or "", kved=org.main_kved or "", iban=(bank or {}).get("iban") or "",
        mfo=(bank or {}).get("bank") or "", bank=bank_name, individual=org.legal_entity_kind == "individual_entrepreneur",
    )


def person(organization, kind):
    """(name, РНОКПП) of the responsible person of the kind (head, chief_accountant)."""
    row = frappe.db.get_value("Responsible Person", {"organization": organization, "responsible_kind": kind},
                              ["person_name", "employee"], as_dict=True, order_by="valid_from desc")
    if not row:
        return "", ""
    name, tin = row.person_name or "", ""
    if row.employee:
        individual = frappe.db.get_value("Employee", row.employee, "individual")
        if individual:
            p = frappe.db.get_value("Individual", individual, ["full_name", "tax_id"], as_dict=True) or {}
            name, tin = name or p.get("full_name") or "", p.get("tax_id") or ""
    return name, tin


# ---------------------------------------------------------------- the staff


def _histories(organization, date_to):
    rows = frappe.db.sql(
        """select h.employee, h.period, h.is_working, h.employment_type, e.individual
           from `tabEmployee History` h join `tabEmployee` e on e.name = h.employee
           where e.organization = %s and h.period <= %s order by h.employee, h.period, h.creation""",
        (organization, getdate(date_to)), as_dict=True)
    out = {}
    for r in rows:
        out.setdefault(r.employee, []).append(r)
    return out


def _people(individuals):
    if not individuals:
        return {}
    return {p.name: p for p in frappe.get_all("Individual", filters={"name": ["in", list(individuals)]},
                                              fields=["name", "gender", "birth_date", "benefit_category"])}


def days_by_employee(organization, date_from, date_to, staff=True):
    """{employee: (individual, employment type, days employed in the period)} — `staff` the staff employees only, else
    the civil-law contractors only."""
    start, end = getdate(date_from), getdate(date_to)
    out = {}
    for employee, history in _histories(organization, end).items():
        for i, r in enumerate(history):
            if not r.is_working or ((r.employment_type in NON_STAFF) == staff):
                continue
            first = max(getdate(r.period), start)
            nxt = getdate(history[i + 1].period) - timedelta(days=1) if i + 1 < len(history) else end
            last = min(nxt, end)
            if last >= first:
                individual, kind, days = out.get(employee, (r.individual, r.employment_type, 0))
                out[employee] = (r.individual, r.employment_type, days + (last - first).days + 1)
    return out


def average(organization, date_from, date_to, staff=True, where=None):
    """The average number (наказ Держстату № 286): person-days / calendar days; `where(individual)` filters."""
    days = (getdate(date_to) - getdate(date_from)).days + 1
    rows = days_by_employee(organization, date_from, date_to, staff)
    people = _people({r[0] for r in rows.values() if r[0]})
    total = sum(d for ind, _kind, d in rows.values() if where is None or where(people.get(ind) or frappe._dict()))
    return int((Decimal(total) / days).quantize(Decimal(1), ROUND_HALF_UP)) if days else 0


def working_on(organization, on_date, staff=True):
    """[(employee, individual, employment type)] working on the date."""
    on = getdate(on_date)
    out = []
    for employee, history in _histories(organization, on).items():
        last = history[-1]
        if last.is_working and (last.employment_type in NON_STAFF) != staff:
            out.append((employee, last.individual, last.employment_type))
    return out


def moves(organization, date_from, date_to, operation):
    """The rows of the posted «Прийом, переведення, звільнення» of the operation in the period."""
    return frappe.db.sql(
        """select h.name as document, h.posting_date, coalesce(e.effective_date, h.posting_date) as effective_date,
                  e.employee, e.employment_type, e.dismissal_reason, e.position, emp.individual
           from `tabHire Transfer Dismissal Employee` e join `tabHire Transfer Dismissal` h on h.name = e.parent
           join `tabEmployee` emp on emp.name = e.employee
           where h.docstatus = 1 and h.operation_kind = %s and h.organization = %s
             and coalesce(e.effective_date, h.posting_date) between %s and %s
           order by coalesce(e.effective_date, h.posting_date), h.name, e.idx""",
        (operation, organization, getdate(date_from), getdate(date_to)), as_dict=True)


def people(individuals):
    return _people(individuals)


def women(p):
    return (p or {}).get("gender") == "female"


def age(p, on_date):
    born = (p or {}).get("birth_date")
    if not born or getdate(born).year <= 1900:  # 01.01.1900 — the date 1С puts when there is none
        return None
    on, born = getdate(on_date), getdate(born)
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


# ---------------------------------------------------------------- the forms HiveFirm draws itself (no 1С blank)

CSS = """
.hf-form{font-family:Arial,"Helvetica Neue",sans-serif;color:#000;background:#fff;font-size:8pt;width:690px;line-height:1.25}
.hf-form .r{text-align:right}.hf-form .c{text-align:center}.hf-form .b{font-weight:700}
.hf-form h1{font-size:10pt;font-weight:700;text-align:center;margin:8px 0 2px}
.hf-form h2{font-size:9pt;font-weight:700;margin:10px 0 4px}
.hf-form .sub{font-size:7pt;text-align:center;color:#000}
.hf-form table{border-collapse:collapse;width:100%;margin:4px 0}
.hf-form td,.hf-form th{border:1px solid #000;padding:2px 4px;vertical-align:middle;font-size:8pt;font-family:inherit}
.hf-form th{font-weight:400;font-size:7pt;text-align:center}
.hf-form td.n{white-space:nowrap;text-align:right}
.hf-form .approved{margin-left:58%;font-size:7.5pt}
.hf-form .plain td{border:0;padding:1px 2px}
.hf-form p,.hf-form span,.hf-form div{font-size:inherit}
.hf-form .line{border-bottom:1px solid #000;min-height:13px;display:inline-block;min-width:120px}
.hf-form .sign td{border:0;padding:8px 2px 0}
"""


def e(text):
    return escape_html(str(text if text is not None else ""))


def page(body):
    return f'<style>{CSS}</style><div class="hf-form">{body}</div>'


def grid(head, rows, widths=None, numeric_from=None):
    """A bordered table: `head` [[cells…]…] (a cell is text or (text, colspan, rowspan)), `rows` [[cells…]…]."""
    def cell(tag, c, idx):
        if isinstance(c, tuple):
            text, colspan, rowspan = (list(c) + [1, 1])[:3]
        else:
            text, colspan, rowspan = c, 1, 1
        attrs = (f' colspan="{colspan}"' if colspan > 1 else "") + (f' rowspan="{rowspan}"' if rowspan > 1 else "")
        cls = ' class="n"' if tag == "td" and numeric_from is not None and idx >= numeric_from else ""
        return f"<{tag}{attrs}{cls}>{text}</{tag}>"
    out = ["<table>"]
    if widths:
        out.append("<colgroup>" + "".join(f'<col style="width:{w}">' for w in widths) + "</colgroup>")
    for row in head:
        out.append("<tr>" + "".join(cell("th", c, i) for i, c in enumerate(row)) + "</tr>")
    for row in rows:
        out.append("<tr>" + "".join(cell("td", c, i) for i, c in enumerate(row)) + "</tr>")
    out.append("</table>")
    return "".join(out)


def signatures(organization, roles=(("head", "Керівник (уповноважена особа)"), ("chief_accountant", "Головний бухгалтер"))):
    rows = []
    for kind, label in roles:
        name, _tin = person(organization, kind)
        rows.append(f'<tr><td style="width:38%">{e(label)}</td><td style="width:22%;border-bottom:1px solid #000">&nbsp;</td>'
                    f'<td style="width:4%"></td><td style="border-bottom:1px solid #000">{e(name)}</td></tr>'
                    f'<tr><td></td><td class="sub">(підпис)</td><td></td><td class="sub">(власне ім\'я ПРІЗВИЩЕ)</td></tr>')
    return f'<table class="sign">{"".join(rows)}</table>'


def respondent(info, extra=""):
    """The block «Респондент» of the statistical forms of Держстат."""
    return (
        '<table><tr><td colspan="2" class="b">Респондент:</td></tr>'
        f'<tr><td style="width:30%">Найменування:</td><td>{e(info.name)}</td></tr>'
        f'<tr><td>Місцезнаходження (юридична адреса):</td><td>{e(info.address)}</td></tr>'
        f'<tr><td>Адреса здійснення діяльності:</td><td>{e(info.place)}</td></tr>'
        f'<tr><td>Ідентифікаційний код ЄДРПОУ:</td><td>{e(info.code)}</td></tr>'
        f'<tr><td>Код виду економічної діяльності (КВЕД):</td><td>{e(info.kved)}</td></tr>'
        f'{extra}</table>'
    )
