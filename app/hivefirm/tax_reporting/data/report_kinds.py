# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined Report Kinds (ZVT-031).

Single source of truth:
- docs/звітність/види-звітів.md › «Предвизначені елементи», «Початкове заповнення (2026)», «Коди форм XML»
- docs/звітність/статистична-звітність.md › «Призначення»

The values are the supplied data of the catalog: `ensure_predefined` adds a missing kind and fills an empty
`recipient` of an existing one, it never overwrites what the user changed (form codes, deadlines, titles...).
The main form code of a kind is the legal-entity (`J`) variant; the appendices and the `F` variants of the form
codes are the data of ZVT-032.
"""

from hivefirm.tax_reporting.enums import DEFAULT_REPORT_RECIPIENT, RECIPIENT_FORM_PREFIXES

GEN = "hivefirm.tax_reporting.report."

PREDEFINED: list[dict] = [
    {
        "code": "vat_return",
        "title": "Податкова декларація з податку на додану вартість (з додатками)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J02", "form_sub": "001", "form_version": "26", "xsd_name": "J0200126.xsd",
        "periodicity": "month", "deadline_days": 20, "payment_days": 10,
        "generator": GEN + "vat_return", "signer_role": "Керівник",
    },
    {
        "code": "profit_return",
        "title": "Податкова декларація з податку на прибуток підприємства",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J01", "form_sub": "001", "form_version": "29", "xsd_name": "J0100129.xsd",
        "periodicity": "quarter", "deadline_days": 40, "payment_days": 10,
        "generator": GEN + "profit_tax_return", "signer_role": "Керівник",
    },
    {
        "code": "ep_fop",
        "title": "Податкова декларація платника єдиного податку — фізичної особи — підприємця (1–3 групи)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "F01", "form_sub": "033", "form_version": "09", "xsd_name": "F0103309.xsd",
        "periodicity": "year", "deadline_days": 60, "payment_days": None,
        "generator": GEN + "ep_fop_return", "signer_role": "Керівник чи ФОП",
    },
    {
        "code": "ep_llc",
        "title": "Податкова декларація платника єдиного податку — юридичної особи (3 група)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J01", "form_sub": "035", "form_version": "09", "xsd_name": "J0103509.xsd",
        "periodicity": "quarter", "deadline_days": 40, "payment_days": 10,
        "generator": GEN + "ep_llc_return", "signer_role": "Керівник",
    },
    {
        "code": "property_income_return",
        "title": "Податкова декларація про майновий стан і доходи (ФОП на загальній системі)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "F01", "form_sub": "002", "form_version": "15", "xsd_name": "F0100215.xsd",
        "periodicity": "year", "deadline_days": 121, "payment_days": 10,
        "generator": GEN + "property_income_return", "signer_role": "Керівник чи ФОП",
    },
    {
        "code": "tax_calc_pit",
        "title": "Податковий розрахунок сум доходу, нарахованого (виплаченого) на користь платників податку, "
        "та сум утриманого з них податку (ПДФО, військовий збір)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J05", "form_sub": "001", "form_version": "10", "xsd_name": "J0500110.xsd",
        "periodicity": "quarter", "deadline_days": 40, "payment_days": 0,
        "generator": GEN + "unified_tax_calculation", "signer_role": "Керівник",
    },
    {
        "code": "ssc_report",
        "title": "Звіт щодо сум нарахованого єдиного внеску на загальнообов'язкове державне соціальне страхування "
        "(Додаток 1 (Д1) до податкового розрахунку)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J05", "form_sub": "101", "form_version": "10", "xsd_name": "J0510110.xsd",
        "periodicity": "quarter", "deadline_days": 40, "payment_days": None,
        "generator": GEN + "unified_tax_calculation", "signer_role": "Керівник",
    },
    {
        "code": "fin_statement",
        "title": "Фінансова звітність (Ф1 «Баланс», Ф2 «Звіт про фінансові результати»)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J09", "form_sub": "001", "form_version": "07", "xsd_name": "J0900107.xsd",
        "periodicity": "year", "deadline_days": 59, "payment_days": None,
        "generator": "hivefirm.ledger.report.balance_sheet_f1", "signer_role": "Керівник",
    },
    {
        "code": "retail_report",
        "title": "Звіт РРО (внутрішній, не подається)",
        "is_submitted": 0, "recipient": "ДПС",
        "periodicity": "custom",
        "generator": GEN + "retail_fiscal_report", "signer_role": "Керівник",
    },
    {
        "code": "book_income",
        "title": "Книга обліку доходів (внутрішня, не подається)",
        "is_submitted": 0, "recipient": "ДПС",
        "periodicity": "custom",
        "generator": GEN + "income_book", "signer_role": "Керівник чи ФОП",
    },
    {
        "code": "book_income_expense",
        "title": "Книга обліку доходів і витрат (внутрішня, не подається)",
        "is_submitted": 0, "recipient": "ДПС",
        "periodicity": "custom",
        "generator": GEN + "income_expense_book", "signer_role": "Керівник чи ФОП",
    },
    {
        "code": "stat_enterprise_short",
        "title": "1-підприємництво (коротка) — звіт про основні показники діяльності підприємства (Держстат)",
        "is_submitted": 1, "recipient": "Держстат",
        "form_code": "S01", "form_sub": "002", "form_version": "03", "xsd_name": "S0100203.xsd",
        "periodicity": "year", "deadline_days": 120, "payment_days": None,
        "generator": "hivefirm.tax_reporting.statistics.enterprise_short", "signer_role": "Керівник",
    },
    {
        "code": "stat_labour",
        "title": "1-ПВ (квартальна) — звіт з праці (Держстат)",
        "is_submitted": 1, "recipient": "Держстат",
        "form_code": "S03", "form_sub": "001", "form_version": "03", "xsd_name": "S0300103.xsd",
        "periodicity": "quarter", "deadline_days": 8, "payment_days": None,
        "generator": "hivefirm.tax_reporting.statistics.labour", "signer_role": "Керівник",
    },
]

BY_CODE: dict[str, dict] = {row["code"]: row for row in PREDEFINED}

# titles supplied before T-2284: an unchanged one is replaced by the current title, an edited one is kept
SUPERSEDED_TITLES: dict[str, tuple[str, ...]] = {
    "ssc_report": (
        "Звіт щодо сум нарахованого єдиного внеску на загальнообов'язкове державне соціальне страхування "
        "(Додаток 4)",
    ),
}


def predefined_recipient(code):
    """The supplied `recipient` of a predefined kind, None for a kind added by the user."""
    row = BY_CODE.get(code)
    return row["recipient"] if row else None


def recipient_for_form(form_code):
    """The recipient a form code belongs to by its prefix (`S` — Держстат), the default one otherwise."""
    prefix = (form_code or "").strip()[:1].upper()
    for recipient, prefixes in RECIPIENT_FORM_PREFIXES.items():
        if prefix in prefixes:
            return recipient
    return DEFAULT_REPORT_RECIPIENT


def ensure_predefined():
    """Add the missing predefined kinds and fill the empty `recipient`; returns the number of changes (0 on a rerun)."""
    import frappe

    if not frappe.db.table_exists("Report Kind"):
        return 0
    changes = 0
    columns = set(frappe.db.get_table_columns("Report Kind"))
    if "recipient" in columns:
        for name, code, form_code in frappe.db.sql(
            """SELECT name, code, form_code FROM "tabReport Kind" WHERE COALESCE(recipient, '') = ''"""
        ):
            recipient = predefined_recipient(code) or recipient_for_form(form_code)
            frappe.db.set_value("Report Kind", name, "recipient", recipient, update_modified=False)
            changes += 1

    for code, superseded in SUPERSEDED_TITLES.items():
        name = frappe.db.get_value("Report Kind", {"code": code}, "name")
        if name and frappe.db.get_value("Report Kind", name, "title") in superseded:
            frappe.db.set_value("Report Kind", name, "title", BY_CODE[code]["title"], update_modified=False)
            changes += 1

    for row in PREDEFINED:
        if frappe.db.exists("Report Kind", {"code": row["code"]}):
            continue
        doc = frappe.get_doc({"doctype": "Report Kind", "is_active": 1, "deletion_mark": 0, **row})
        doc.insert(ignore_permissions=True)
        changes += 1
    return changes
