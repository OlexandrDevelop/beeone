"""Print and PDF of the report «Payslip» (ZAR-090): one page per employee, A5 / A4, always in Ukrainian.

Source: docs/зарплата/звіт-розрахунковий-листок.md (Варіанти звіту, Оформлення). The data of a sheet is
payslip_data.get_payslip; this module only lays it out.
"""

import frappe
from frappe.utils import fmt_money, formatdate, get_first_day

PRINT_LANGUAGE = "uk"
PAGE_SIZES = ("A5", "A4")
DEFAULT_PAGE_SIZE = "A5"
NEGATIVE = "#a50e0e"
PAGE_BREAK = '<div style="page-break-after: always;"></div>'

STYLE = """<style>
.payslip { font-family: Arial, sans-serif; font-size: 10pt; }
.payslip h2 { margin: 0 0 4px 0; font-size: 13pt; }
.payslip .requisites { color: #444; margin-bottom: 8px; }
.payslip table { width: 100%; border-collapse: collapse; margin-bottom: 8px; }
.payslip th, .payslip td { border: 1px solid #999; padding: 2px 5px; }
.payslip th { background: #eee; text-align: left; }
.payslip td.num, .payslip th.num { text-align: right; }
.payslip tr.section td { font-weight: bold; background: #f4f4f4; }
.payslip .negative { color: #a50e0e; }
</style>"""


def _money(value):
    return f"{value or 0:,.2f}".replace(",", " ").replace(".", ",")


def _qty(value):
    return f"{value or 0:.3f}".replace(".", ",")


def _cell(value, negative=False):
    css = "num negative" if negative else "num"
    style = f' style="color: {NEGATIVE}"' if negative else ""
    return f'<td class="{css}"{style}>{_money(value)}</td>'


def organization_requisites(organization):
    """Name and requisites of the organization for the header of the sheet."""
    info = (
        frappe.db.get_value(
            "Organization",
            organization,
            ["title", "full_name", "edrpou", "rnokpp", "legal_address", "phone"],
            as_dict=True,
        )
        or {}
    )
    lines = [info.get("full_name") or info.get("title") or organization]
    code = info.get("edrpou") or info.get("rnokpp")
    if code:
        lines.append(f"{frappe._('ЄДРПОУ / РНОКПП')}: {code}")
    if info.get("legal_address"):
        lines.append(info["legal_address"])
    if info.get("phone"):
        lines.append(info["phone"])
    return lines


def sheet_html(sheet, organization, pay_period):
    """HTML of one sheet (one page): header, sections with their rows, settlements."""
    _ = frappe._
    head = sheet["header"]
    month = formatdate(get_first_day(pay_period), "MMMM yyyy")
    parts = [
        '<div class="payslip">',
        f"<h2>{_('Розрахунковий листок')} — {frappe.utils.escape_html(month)}</h2>",
        '<div class="requisites">' + "<br>".join(frappe.utils.escape_html(l) for l in organization_requisites(organization)) + "</div>",
        "<p>"
        + f"<b>{frappe.utils.escape_html(head.get('employee_name') or head['employee'])}</b>"
        + f", {_('табельний номер')}: {frappe.utils.escape_html(head.get('employee_number') or '')}<br>"
        + f"{_('Підрозділ')}: {frappe.utils.escape_html(head.get('department_title') or '')}"
        + f", {_('посада')}: {frappe.utils.escape_html(head.get('position_title') or '')}<br>"
        + f"{_('Відпрацьовано годин')} / {_('норма місяця')}: {_qty(head.get('worked_hours'))} / {_qty(head.get('month_norm'))}</p>",
    ]
    labels = {
        "accrued": "Нараховано",
        "withheld": "Утримано",
        "employer_contribution": "Внески роботодавця",
    }
    for kind, label in labels.items():
        section = sheet["sections"].get(kind) or {"rows": [], "total": 0}
        if not section["rows"]:
            continue
        with_base = kind != "accrued"
        parts.append(f'<table><tr class="section"><td colspan="{3 if with_base else 2}">{_(label)}</td><td class="num">{_money(section["total"])}</td></tr>')
        for row in section["rows"]:
            title = frappe.utils.escape_html(row.get("kind_title") or row["earning_kind"])
            base = f'<td class="num">{_money(row["base_amount"])}</td>' if with_base else ""
            parts.append(f'<tr><td>{title}</td><td class="num">{_qty(row["qty"])}</td>{base}{_cell(row["amount"], row["amount"] < 0)}</tr>')
        parts.append("</table>")
    settle = sheet["settlements"]
    parts.append(f'<table><tr class="section"><td colspan="2">{_("Розрахунки")}</td></tr>')
    for key, label in (
        ("balance_open", "Борг на початок"),
        ("net_accrued", "Нараховано до виплати"),
        ("paid", "Виплачено"),
        ("deposited", "Депоновано"),
        ("deposit_balance", "Залишок депонованої зарплати"),
        ("balance_close", "Борг на кінець"),
    ):
        value = settle.get(key, 0)
        # a negative debt is an overpayment: red
        parts.append(f"<tr><td>{_(label)}</td>{_cell(value, key.startswith('balance') and value < 0)}</tr>")
    parts.append("</table></div>")
    return "".join(parts)


def render_html(sheets, organization, pay_period, language=PRINT_LANGUAGE):
    """HTML of the sheets, a page each, rendered in the print language whatever the language of the user."""
    previous = frappe.local.lang
    frappe.local.lang = language
    try:
        pages = [sheet_html(sheet, organization, pay_period) for sheet in sheets]
    finally:
        frappe.local.lang = previous
    return STYLE + PAGE_BREAK.join(pages)


def to_pdf(html, page_size=DEFAULT_PAGE_SIZE):
    from frappe.utils.pdf import get_pdf

    if page_size not in PAGE_SIZES:
        frappe.throw(frappe._("Невідомий розмір сторінки: {0}").format(page_size))
    return get_pdf(f"<html><head><meta charset='utf-8'></head><body>{html}</body></html>", {"page-size": page_size, "orientation": "Portrait"})
