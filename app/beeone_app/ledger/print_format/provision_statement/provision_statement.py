# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print form «Розрахунок резерву» (`provision_statement`) of Provision Accrual (BUH-229).

Source of truth: docs/бухоблік/нарахування-резервів.md, "Друковані форми". Always Ukrainian: the texts are Ukrainian
literals, so the form does not depend on the user's language or the translation switch.
"""

import frappe
from frappe.utils import flt, formatdate, getdate
from frappe.desk.search import get_link_title

from beeone_app.ledger import provisions
from beeone_app.ledger.print_format.closing_statement.closing_statement import money, responsible_name

def _share(value):
    """20 -> '20', 7.5 -> '7,5' (percent without trailing zeros)."""
    return f"{flt(value, 4):g}".replace(".", ",")


LABELS = {
    "organization": "Організація",
    "kind": "Вид резерву",
    "comment": "Коментар",
    "counterparty": "Контрагент",
    "contract": "Договір",
    "settlement_document": "Документ розрахунків",
    "item_category": "Номенклатурна група",
    "expense_account": "Рахунок витрат",
    "income_expense_item": "Стаття доходів і витрат",
    "department": "Підрозділ",
    "base_amount": "База",
    "overdue_days": "Днів прострочення",
    "percent": "Відсоток, %",
    "amount": "Сума",
    "total": "Разом",
    "required_amount": "Потрібна сума",
    "current_balance": "Поточний залишок",
    "delta": "Нарахувати (зменшити)",
    "classes": "Класи сумнівності",
    "days_from": "Днів від",
    "days_to": "Днів до",
    "coefficient": "Коефіцієнт сумнівності, %",
    "chief_accountant": "Головний бухгалтер",
    "executor": "Виконавець",
    "not_posted": "Не проведено",
}

# columns of the table by kind (docs «ТЧ Рядки розрахунку», visibility)
COLUMNS = {
    "doubtful_debts": ("counterparty", "contract", "settlement_document", "overdue_days"),
    "vacation": ("expense_account", "income_expense_item", "department"),
    "warranty": ("item_category",),
}
LINKS = {
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "item_category": "Item Category",
    "expense_account": "Ledger Account",
    "income_expense_item": "Income Expense Item",
    "department": "Business Unit",
}
KIND_TITLES = {"doubtful_debts": "Резерв сумнівних боргів", "vacation": "Резерв відпусток", "warranty": "Забезпечення гарантійних зобов'язань"}


def _cell(row, column):
    value = row.get(column)
    if column == "settlement_document":
        return f"{row.settlement_document_type} {value}" if value and row.get("settlement_document_type") else value or ""
    if column == "overdue_days":
        return "" if value in (None, "") else int(value)
    return (get_link_title(LINKS[column], value) or value) if value else ""


def _classes_and_coefficient(doc):
    """Classes table for the classification, the coefficient for the coefficient method (doubtful debts only)."""
    if doc.operation_kind != "doubtful_debts":
        return [], ""
    settings = provisions.settings_of(doc.organization)
    if not settings:
        return [], ""
    if settings.doubtful_method == "classification":
        classes = [
            frappe._dict(days_from=int(c.days_from or 0), days_to="" if c.days_to in (None, "") else int(c.days_to), percent=_share(c.percent))
            for c in sorted(settings.classes, key=lambda c: int(c.days_from or 0))
        ]
        return classes, ""
    if settings.doubtful_method == "coefficient":
        return [], _share(settings.doubtful_coefficient)
    return [], ""


@frappe.whitelist()
def get_print_context(name):
    """Everything the template shows, in Ukrainian whatever the user's language is."""
    doc = frappe.get_doc("Provision Accrual", name)
    doc.check_permission("print")
    day = getdate(doc.posting_date)
    kind = doc.operation_kind
    columns = [{"key": c, "label": LABELS[c], "right": c == "overdue_days"} for c in COLUMNS.get(kind, ())]
    rows = [
        frappe._dict(
            idx=idx,
            cells=[_cell(row, c["key"]) for c in columns],
            base_amount=money(row.base_amount),
            percent=_share(row.percent),
            amount=money(row.amount),
        )
        for idx, row in enumerate(doc.rows, 1)
    ]
    classes, coefficient = _classes_and_coefficient(doc)
    return frappe._dict(
        title=f"Розрахунок резерву № {doc.get('number') or doc.name} від {formatdate(day, 'dd.mm.yyyy')}",
        labels=LABELS,
        watermark="" if doc.docstatus == 1 else LABELS["not_posted"],
        organization=get_link_title("Organization", doc.organization) or doc.organization,
        kind=KIND_TITLES.get(kind, kind or ""),
        comment=doc.comment or "",
        columns=columns,
        rows=rows,
        total_base=money(sum(flt(r.base_amount) for r in doc.rows)),
        total_amount=money(sum(flt(r.amount) for r in doc.rows)),
        required_amount=money(doc.required_amount),
        current_balance=money(doc.current_balance),
        delta=money(doc.delta),
        classes=classes,
        coefficient=coefficient,
        chief_accountant=responsible_name(doc.organization, "chief_accountant", day),
        executor=frappe.utils.get_fullname(doc.owner) or doc.owner,
    )
