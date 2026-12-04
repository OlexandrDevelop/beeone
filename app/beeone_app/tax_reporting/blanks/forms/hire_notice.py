# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Повідомлення про прийняття працівника на роботу» (додаток 1 до постанови КМУ № 413 від 17.06.2015 у редакції 2024)
on the blank of 1С (УведомлениеОПриемеРаботника «ФормаОтчета2024»): the table — one row per employee hired by the posted
«Прийом, переведення, звільнення» of the period (category, РНОКПП, прізвище / ім'я / по батькові, the number and the
date of the order, the day the work starts)."""

from beeone_app.tax_reporting.blanks.forms import _staff_common as s

# «Категорія особи»: 1 — наймані працівники за основним місцем роботи, 2 — за сумісництвом,
# 3 — гіг-спеціалісти, 4 — за цивільно-правовими договорами, 5 — домашні працівники — the footnote ** of the form
CATEGORY = {"main": "1", "part_time": "2", "civil_contract": "4"}


def rows(doc):
    hires = s.moves(doc.organization, doc.period_from, doc.period_to, "hire")
    persons = {}
    if hires:
        import frappe

        persons = {p.name: p for p in frappe.get_all(
            "Individual", filters={"name": ["in", [h.individual for h in hires if h.individual]]},
            fields=["name", "last_name", "first_name", "middle_name", "full_name", "tax_id"])}
    out = []
    for n, h in enumerate(hires, 1):
        p = persons.get(h.individual) or {}
        parts = (p.get("full_name") or "").split()
        out.append({
            "G4": str(n), "G5": CATEGORY.get(h.employment_type, "1"), "G6S": p.get("tax_id") or "",
            "G81S": p.get("last_name") or (parts[0] if parts else h.employee),
            "G82S": p.get("first_name") or (parts[1] if len(parts) > 1 else ""),
            "G83S": p.get("middle_name") or (" ".join(parts[2:]) if len(parts) > 2 else ""),
            "G9S": h.document, "G10D": s.day(h.posting_date), "G11D": s.day(h.effective_date),
        })
    return out


def pages(doc, head):
    head_name, head_tin = s.person(doc.organization, "head")
    buh_name, buh_tin = s.person(doc.organization, "chief_accountant")
    info = s.org_info(doc.organization)
    values = {
        "HPAGES": "1", "H01": "X", "HTIN": info.code, "HNAME": info.name,
        "HFILL": s.day(doc.get("filed_on") or doc.get("posting_date")),
        "HBOS": head_name, "HKBOS": head_tin, "HBUH": buh_name, "HKBUH": buh_tin,
    }
    table = rows(doc)
    return [(s.sheet("hire_notice"), values, {"T1": table} if table else {})]
