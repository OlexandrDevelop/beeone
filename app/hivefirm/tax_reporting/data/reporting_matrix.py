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
