# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Management entries of the cash documents: УП-ПКО-1…5 (Cash Receipt) and УП-ВКО-1…6 (Cash Payment), FIN-04-1.

Source: docs/фінанси/регістр-управлінський.md («гроші»). The amounts are taken from the movements of the document
(not calculated again): the settlement rows give the debt / advance parts, the cash side takes its share of the
document amount in proportion. The money account is 10.1 (the cash box). A normalization error cancels the posting.
"""

import frappe

CASH_BOX = "Cash Box"

# (register, account for the settlement type «debt», account for «advance») by operation kind
RECEIPT_SETTLEMENTS = {
    "customer_payment": ("УП-ПКО-1", "Customer Settlements", "30.1", "30.2", "Оплата від покупця"),
    "supplier_refund": ("УП-ПКО-2", "Supplier Settlements", "31.1", "31.2", "Повернення від постачальника"),
}
PAYMENT_SETTLEMENTS = {
    "supplier_payment": ("УП-ВКО-1", "Supplier Settlements", "31.1", "31.2", "Оплата постачальнику"),
    "customer_refund": ("УП-ВКО-2", "Customer Settlements", "30.1", "30.2", "Повернення покупцю"),
}


def _shares(total, amounts):
    """The total split in proportion to `amounts`; the last part takes the rounding rest."""
    base = sum(amounts)
    result, rest = [], round(total, 2)
    for index, amount in enumerate(amounts):
        share = rest if index == len(amounts) - 1 or not base else round(total * amount / base, 2)
        rest = round(rest - share, 2)
        result.append(share)
    return result


def management_entries(doc, movements, receipt):
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

    from beeone_app.money.operation_kinds import base_kind

    kind = base_kind(doc.doctype, doc.get("operation_kind"))
    chart = _chart()
    cash_values = ((CASH_BOX, doc.get("cash_box")),)
    specs = []  # (code, name, own account, own values, amount, resources of the own side)

    def spec(code, name, account, values, amount, **resources):
        amount = round(float(amount or 0), 2)
        if amount:
            specs.append((code, name, account, values, amount, resources))

    settlements = (RECEIPT_SETTLEMENTS if receipt else PAYMENT_SETTLEMENTS).get(kind)
    if settlements:
        code, register, debt, advance, name = settlements
        for row in movements.get(register) or []:
            pair = (row.get("settlement_document_type"), row.get("settlement_document"))
            contract_currency = frappe.db.get_value("Counterparty Contract", row.get("contract"), "settlement_currency")
            side = "credit" if receipt else "debit"
            account = debt if row.get("settlement_type") == "debt" else advance
            spec(code, name, account, (row.get("counterparty"), row.get("contract"), pair if pair[1] else None),
                abs(row.get("amount") or 0), **{f"currency_{side}": contract_currency,
                f"currency_amount_{side}": abs(row.get("amount_currency") or 0)})
    elif kind == "advance_holder_return":
        for row in movements.get("Advance Holder Settlements") or []:
            spec("УП-ПКО-3", "Від підзвітної особи", "32", (row.get("employee"),), abs(row.get("amount") or 0))
    elif kind == "advance_issue":
        for row in movements.get("Advance Holder Settlements") or []:
            spec("УП-ВКО-3", "Видача під звіт", "32", (row.get("employee"),), abs(row.get("amount") or 0))
    elif kind == "payroll":
        for row in movements.get("Payroll Settlements") or []:
            spec("УП-ВКО-4", "Виплата зарплати", "33", (row.get("employee"),), abs(row.get("amount") or 0))
    elif kind == "from_bank":
        spec("УП-ПКО-4", "З банку", "10.2", (doc.get("bank_account"),), _base(movements))
    elif kind == "to_bank":
        spec("УП-ВКО-5", "Здача в банк", "10.2", (doc.get("bank_account"),), _base(movements))
    elif kind == "other":
        for row in movements.get("Income Expense") or []:
            if receipt:
                spec("УП-ПКО-5", "Інше", "60", (row.get("income_expense_item"), row.get("business_line")), row.get("income"))
            else:
                spec("УП-ВКО-6", "Інше", "70", (row.get("income_expense_item"), row.get("business_line"), row.get("department")),
                    row.get("expense"))
    if not specs:
        return []

    cash_total = round(abs(sum(float(r.get("amount_currency") or 0) for r in movements.get("Cash Balance") or [])), 2)
    shares = _shares(cash_total, [item[4] for item in specs])
    rows = []
    for (code, name, account, values, amount, resources), share in zip(specs, shares):
        content = f"{code} {name}"
        side = "debit" if receipt else "credit"
        currency = {f"currency_{side}": doc.get("currency"), f"currency_amount_{side}": share}
        if receipt:
            rows.append(_entry(doc, chart, "10.1", account, amount, content, cash_values, values, **resources, **currency))
        else:
            rows.append(_entry(doc, chart, account, "10.1", amount, content, values, cash_values, **resources, **currency))
    return rows


def _base(movements):
    return round(abs(sum(float(r.get("amount") or 0) for r in movements.get("Cash Balance") or [])), 2)
