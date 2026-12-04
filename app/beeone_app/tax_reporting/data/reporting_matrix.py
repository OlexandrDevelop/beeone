# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Reporting matrix rows of the statistical kinds (ZVT-035, T-2284).

Single source of truth:
- docs/звітність/матриця-звітності.md › «Матриця» (Ю1–Ю4), «Зведення за звітами»
- docs/звітність/статистична-звітність.md › «Призначення»

A matrix row is a row of the «Умови застосування» table (`conditions`) of a Report Kind. Statistical reports are
for legal entities only (Ю1–Ю4: `llc_general`, `llc_ep3`, with or without VAT); FOP regimes (Ф1–Ф6) get none.
`ensure_statistics_rows` adds a missing row and never changes or removes one that exists.
"""

LEGAL_ENTITY_REGIMES = ("llc_general", "llc_ep3")

# kind code -> (has_employees, periodicity, note); VAT does not matter for a statistical report
STATISTICS_CONDITIONS: dict[str, tuple[str, str, str]] = {
    "stat_enterprise_short": ("Байдуже", "year", "Річна; подають юрособи (малі підприємства)"),
    "stat_labour": ("Так", "quarter", "Квартальна; лише за наявності працівників"),
    "stat_wage_debt": ("Так", "month", "Місячна; лише за наявності заборгованості"),
    "stat_investments": ("Байдуже", "quarter", "Квартальна; дані з обліку"),
    "stat_wholesale": ("Байдуже", "quarter", "Квартальна; дані з обліку"),
    "stat_retail_stock": ("Байдуже", "quarter", "Квартальна; дані з обліку"),
    "stat_services_trade": ("Байдуже", "quarter", "Квартальна; за наявності послуг з нерезидентами"),
    "stat_ict": ("Байдуже", "year", "Річна; рядки вводяться вручну"),
}


def statistics_rows(code):
    """The matrix rows of a statistical kind, one per legal-entity regime."""
    has_employees, periodicity, note = STATISTICS_CONDITIONS[code]
    return [
        {
            "regime": regime,
            "vat_payer": "Байдуже",
            "has_employees": has_employees,
            "periodicity": periodicity,
            "mandatory": 1,
            "note": note,
        }
        for regime in LEGAL_ENTITY_REGIMES
    ]


def ensure_statistics_rows():
    """Add the missing matrix rows of the statistical kinds; returns the number of rows added (0 on a rerun)."""
    import frappe

    if not frappe.db.table_exists("Report Kind Condition"):
        return 0
    added = 0
    for code in STATISTICS_CONDITIONS:
        name = frappe.db.get_value("Report Kind", {"code": code}, "name")
        if not name:
            continue
        doc = frappe.get_doc("Report Kind", name)
        present = {(r.regime, r.vat_payer, r.has_employees) for r in doc.get("conditions") or []}
        missing = [
            row for row in statistics_rows(code)
            if (row["regime"], row["vat_payer"], row["has_employees"]) not in present
        ]
        if not missing:
            continue
        for row in missing:
            doc.append("conditions", row)
        doc.save(ignore_permissions=True)
        added += len(missing)
    return added


def ensure_tax_rows():
    """Append the supplied tax matrix without replacing user-edited conditions.

    docs/звітність/матриця-звітності.md, Ф1–Ф6 and Ю1–Ю4. Frequency
    refinements (VAT policy and the profit threshold) are applied by the calendar.
    """
    import frappe

    if not frappe.db.table_exists("Report Kind Condition"):
        return 0
    fop = ("fop_ep1", "fop_ep2", "fop_ep3", "fop_general")
    legal = ("llc_general", "llc_ep3")
    supplied = {
        "ep_fop": [(r, "Байдуже", "Байдуже", "quarter" if r == "fop_ep3" else "year")
                   for r in fop if r != "fop_general"],
        "ep_llc": [("llc_ep3", "Байдуже", "Байдуже", "quarter")],
        "property_income_return": [("fop_general", "Байдуже", "Байдуже", "year")],
        "profit_return": [("llc_general", "Байдуже", "Байдуже", "quarter")],
        "fin_statement": [(r, "Байдуже", "Байдуже", "year") for r in legal],
        "vat_return": [(r, "Так", "Байдуже", "month")
                       for r in ("fop_ep3", "fop_general", *legal)],
        "tax_calc_pit": [(r, "Байдуже", "Так", "quarter" if r.startswith("fop_") else "month") for r in (*fop[1:], *legal)],
        "ssc_report": [(r, "Байдуже", "Так", "quarter" if r.startswith("fop_") else "month") for r in (*fop[1:], *legal)],
        # 2026-11-24: Ф3–Ф5 (the calendar keeps them for the full form of the statements only) and 10-ПОІ
        "fin_cash_flow": [(r, "Байдуже", "Байдуже", "year") for r in legal],
        "fin_equity": [(r, "Байдуже", "Байдуже", "year") for r in legal],
        "fin_notes": [(r, "Байдуже", "Байдуже", "year") for r in legal],
        "stat_disabled": [(r, "Байдуже", "Так", "year") for r in legal],
    }
    added = 0
    for code, conditions in supplied.items():
        name = frappe.db.get_value("Report Kind", {"code": code}, "name")
        if not name:
            continue
        doc = frappe.get_doc("Report Kind", name)
        # A user-defined condition with this combination owns the frequency.
        before = len(doc.conditions)
        present = {(r.regime, r.vat_payer, r.has_employees) for r in doc.conditions}
        for regime, vat, staff, periodicity in conditions:
            if (regime, vat, staff) in present:
                continue
            doc.append("conditions", dict(regime=regime, vat_payer=vat, has_employees=staff,
                                          periodicity=periodicity, mandatory=1))
            added += 1
        if len(doc.conditions) != before:
            doc.save(ignore_permissions=True)
    return added
