# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print form of the financial statement F1 «Баланс» (`balance_sheet_f1`) (BUH-159).

Source of truth: docs/бухоблік/звіт-ф1-баланс.md, "Оформлення". Always Ukrainian; the form is
printed for an Organization with the report parameters taken from the request (``report_date``,
``statement_form``, ``unit``) and the defaults of the report.
"""

import frappe
from frappe import _
from frappe.utils import flt, formatdate
from frappe.desk.search import get_link_title

from beeone_app.ledger.data.f1_small_forms import SMALL_FORM_NUMBERS
from beeone_app.ledger.report.balance_sheet_f1 import balance_sheet_f1 as report

LANG = "uk"
CONTEXT = "ledger"
PARAMETERS = ("report_date", "statement_form", "unit")
LEGAL_FORMS = {"legal_entity": "Юридична особа", "individual_entrepreneur": "Фізична особа — підприємець"}
STANDARDS = {"full": "НП(С)БО 1", "small": "НП(С)БО 25", "micro": "НП(С)БО 25"}


def amount(value, brackets=False):
    """Whole number (or 15,2 in «грн») with a space between thousands; negative or bracket lines in brackets."""
    value = flt(value)
    shown = abs(value) if (brackets or value < 0) else value
    text = f"{shown:,.2f}" if value != int(value) else f"{int(shown):,}"
    text = text.replace(",", "\u00a0").replace(".", ",")
    return f"({text})" if (brackets and value) or value < 0 else text


def responsible_name(organization, kind, date):
    """Person of the responsible kind valid on the date (latest `valid_from` not after it)."""
    rows = frappe.get_all(
        "Responsible Person",
        filters={"organization": organization, "responsible_kind": kind, "deletion_mark": 0, "valid_from": ("<=", date)},
        fields=["person_name", "employee"], order_by="valid_from desc, creation desc", limit=1,
    )
    if not rows:
        return ""
    return rows[0].person_name or (
        frappe.db.get_value("Employee", rows[0].employee, "title") if rows[0].employee else ""
    ) or ""


def _table(rows, meta, sections):
    """Rows of one table with the section headings inserted before the first line of a section."""
    out, last = [], None
    for row in rows:
        section, brackets = meta[row["line_code"]]
        if section != last and section in sections:
            out.append(frappe._dict(heading=sections[section]))
            last = section
        out.append(frappe._dict(
            code=row["line_code"], name=row["line_name"],
            opening=amount(row["opening"], brackets), closing=amount(row["closing"], brackets),
            bold=section == "Баланс" or not row["line_name"][:1].islower(),
        ))
    return out


@frappe.whitelist()
def get_print_context(organization, report_date=None, statement_form=None, unit=None):
    """Everything the template shows, text in Ukrainian whatever the user's language is."""
    frappe.has_permission("Organization", "print", organization, throw=True)
    filters = frappe._dict(organization=organization, report_date=report_date,
                           statement_form=statement_form, unit=unit)
    report.validate_filters(filters)
    org = frappe.get_doc("Organization", organization)
    rows = report.get_data(filters)

    def t(text):
        return _(text, LANG)

    asset_codes = {row[0] for row in report.F1_ASSET_LINES}
    meta = {row[0]: (row[3], row[4]) for row in report.F1_LINES}
    asset_sections = dict(zip(("I", "II", "III"), report.ASSET_SECTIONS))
    liability_sections = dict(zip(("I", "II", "III", "IV", "V"), report.LIABILITY_SECTIONS))
    kved = frappe.db.get_value("Economic Activity", org.main_kved, ["code", "title"], as_dict=True) if org.main_kved else None

    return frappe._dict(
        title=report.get_report_title(filters.statement_form),
        labels=frappe._dict(
            date=t("Дата (рік, місяць, число)"), organization=t("Підприємство"), edrpou=t("за ЄДРПОУ"),
            territory=t("Територія (за КАТОТТГ)"), legal_form=t("Організаційно-правова форма господарювання"),
            kved=t("Вид економічної діяльності (за КВЕД)"), employees=t("Середня кількість працівників"),
            address=t("Адреса"), phone=t("Телефон"), unit=t("Одиниця виміру"),
            standard=t("Складається за"), asset=t("Актив"), liability=t("Пасив"), item=t("Стаття"),
            code=t("Код рядка"), opening=t("На початок звітного року"), closing=t("На кінець звітного періоду"),
            head=t("Керівник"), chief_accountant=t("Головний бухгалтер"),
        ),
        date=formatdate(filters.report_date, "dd.mm.yyyy"),
        organization=get_link_title("Organization", org.name) or org.name,
        edrpou=org.edrpou or "",
        territory="",
        legal_form=t(LEGAL_FORMS.get(org.legal_entity_kind, "")) if org.legal_entity_kind else "",
        kved=f"{kved.code} {kved.title}" if kved else "",
        employees="",
        address=org.actual_address or org.legal_address or "",
        phone=org.phone or "",
        unit=filters.unit,
        standard=t(STANDARDS[filters.statement_form]),
        asset=_table([r for r in rows if r["line_code"] in asset_codes], meta, asset_sections),
        liability=_table([r for r in rows if r["line_code"] not in asset_codes], meta, liability_sections),
        head_name=responsible_name(org.name, "head", filters.report_date),
        chief_accountant_name=responsible_name(org.name, "chief_accountant", filters.report_date),
    )
