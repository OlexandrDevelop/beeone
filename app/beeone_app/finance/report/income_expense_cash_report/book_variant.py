"""Income Expense Cash Report: variant «Книга обліку доходів (ФОП)» (FIN-324), date → payment document.

Only register records with `income ≠ 0` (amounts are already without VAT, storno is negative). It is a reference
cut, not the official form of the Book (that one is built in the «звітність» subsystem). `periodicity` and
`cumulative_ytd` do not apply here.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

VARIANT_BOOK = "Книга обліку доходів (ФОП)"
AMOUNT_PRECISION = 2


def is_book(filters):
    return (filters.get("variant") or "") == VARIANT_BOOK


def get_book_columns():
    return [
        {"fieldname": "date", "label": _("Дата"), "fieldtype": "Date", "width": 110},
        {"fieldname": "document", "label": _("Документ"), "fieldtype": "Dynamic Link", "options": "document_type", "width": 260},
        {"fieldname": "document_type", "label": _("Document Type"), "fieldtype": "Data", "hidden": 1},
        {"fieldname": "counterparty", "label": _("Контрагент"), "fieldtype": "Link", "options": "Counterparty", "width": 200},
        {"fieldname": "item", "label": _("Стаття"), "fieldtype": "Data", "width": 220},
        {"fieldname": "income", "label": _("Сума доходу"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
    ]


def fetch_income_records(filters):
    """Income records of the period and the filters, in book order (date, time, document number)."""
    organizations = filters.get("organizations")
    if organizations is not None and not organizations:
        return []
    conditions = ["income != 0", "posting_date between %(period_from)s and %(period_to)s"]
    values = {"period_from": filters.period_from, "period_to": filters.period_to}
    if organizations is not None:
        conditions.append("organization in %(organizations)s")
        values["organizations"] = tuple(organizations)
    for field in ("business_line", "payment_document_type", "payment_document"):
        if filters.get(field):
            conditions.append(f"{field} = %({field})s")
            values[field] = filters.get(field)
    if filters.get("income_expense_item"):
        items = filters.get("income_expense_items")
        if items is None:
            from beeone_app.finance.report.income_expense_cash_report.income_expense_cash_report import expand_item_group

            items = expand_item_group(filters.income_expense_item)
        if not items:
            return []
        conditions.append("income_expense_item in %(items)s")
        values["items"] = tuple(items)
    return frappe.db.sql(
        f"""
        select posting_date, posting_time, income_expense_item, income,
            payment_document_type, payment_document, settlement_document_type, settlement_document,
            registrar_type, registrar
        from `tabIncome Expense Cash Basis`
        where {" and ".join(conditions)}
        order by posting_date, posting_time, payment_document, name
        """,
        values,
        as_dict=True,
    )


def calculate_book(filters):
    """Rows «Дата → Документ» and the closing row «Разом» = Σ income."""
    from beeone_app.finance.report.income_expense_cash_report.calc import _item_tree, record_counterparty

    records = fetch_income_records(filters)
    tree = _item_tree()
    cache = {}
    rows = []
    for record in records:
        counterparty = record_counterparty(record, cache)
        if filters.get("counterparty") and counterparty != filters.counterparty:
            continue
        doctype = record.payment_document_type or record.registrar_type
        document = record.payment_document or record.registrar
        rows.append(
            {
                "date": getdate(record.posting_date),
                "document_type": doctype,
                "document": document,
                "counterparty": counterparty,
                "item": (tree.get(record.income_expense_item) or {}).get("title") or record.income_expense_item,
                "income": flt(record.income, AMOUNT_PRECISION),
            }
        )
    rows.append(
        {
            "date": None,
            "document": _("Разом"),
            "income": flt(sum(r["income"] for r in rows), AMOUNT_PRECISION),
            "is_total": 1,
            "bold": 1,
        }
    )
    return rows
