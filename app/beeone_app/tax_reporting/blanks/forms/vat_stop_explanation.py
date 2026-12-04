# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print blank for VAT Stop Explanation (J1312603)."""

from frappe import _

from beeone_app.tax_reporting.blanks.forms import _staff_common as s


def pages(doc, head):
    """Print VAT Stop Explanation: document info and explanation text."""
    info = s.org_info(doc.organization)
    rows = []

    # Add suspended documents from appendix_rows
    for r in doc.get("appendix_rows") or []:
        if r.get("code") == "ДОК":
            rows.append([
                s.e(r.get("number") or ""),
                s.day(r.get("date")) if r.get("date") else "",
                s.money(r.get("value") or 0),
            ])

    head_tbl = [
        ["№ ПН", "Дата", "Сума, грн"],
        ["1", "2", "3"],
    ]

    explanation = doc.get("custom_explanation") or ""

    body = (
        '<h1>Повідомлення про пояснення щодо зупиненої ПН/РК</h1>'
        f'<p>Платник: <b>{s.e(info.name)}</b>, EDRPOU <b>{s.e(info.code)}</b></p>'
        '<h3>Зупинені накладні:</h3>'
        + s.grid(head_tbl, rows or [["", "", ""]], widths=["30%", "35%", "35%"], numeric_from=0)
        + f'<h3>Пояснення:</h3><p>{s.e(explanation)}</p>'
        + s.signatures(doc.organization, (("head", "Керівник"),))
    )

    return s.page(body)
