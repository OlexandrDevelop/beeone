# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Purpose of a payment order by the algorithm А1 and the length limit of the bank exchange format (GRO-204).

Source: docs/гроші/платіжне-доручення.md (Поведінка полів › Шапка › Призначення платежу; Алгоритми › А1),
docs/гроші/обмін-з-банком.md (Формати обміну з банком, `purpose_max_length`).
"""

import frappe

PURPOSE_PAY = "Оплата за"
PURPOSE_REFUND = "Повернення"
PURPOSE_PAYROLL = "Виплата заробітної плати за відомістю"
PURPOSE_TAX = "Сплата податку"
NO_VAT = "без ПДВ"

ABSOLUTE_MAX_LENGTH = 420
DEFAULT_MAX_LENGTH = 160

# how a basis document is named in the purpose
DOCUMENT_LABELS = {
    "Supplier Invoice for Payment": "рахунок",
    "Sales Invoice for Payment": "рахунок",
    "Purchase Receipt": "надходження",
    "Supplier Order": "замовлення постачальнику",
    "Payment Request": "заявку на оплату",
}


def _date_text(value):
    return frappe.utils.formatdate(value, "dd.mm.yyyy") if value else ""


def _vat_suffix(rows):
    vat = round(sum(float(row.get("vat_amount") or 0) for row in rows), 2)
    return f"у т.ч. ПДВ {vat:.2f} грн" if vat > 0 else NO_VAT


def _row_document(row):
    """«рахунок ПР-00001», else the contract of the row; empty when the row names neither."""
    document = row.get("basis_document")
    if document:
        label = DOCUMENT_LABELS.get(row.get("basis_document_type"))
        return f"{label} {document}" if label else str(document)
    contract = row.get("contract")
    return f"договором {contract}" if contract else ""


def _tax_purpose(doc):
    rows = list(doc.get("taxes") or [])
    parts = []
    for row in rows:
        if not row.get("tax"):
            continue
        name = frappe.db.get_value("Tax Kind", row.tax, "tax_name") or row.tax
        period = str(row.get("tax_period") or "")[:10]
        period = f"{period[5:7]}.{period[:4]}" if len(period) == 10 else ""
        parts.append(f"{name} за {period}".strip() if period else name)
    if not parts:
        return None
    return f"{PURPOSE_TAX} {', '.join(parts)}, {NO_VAT}"


def _default_template(doc):
    if doc.get("bank_account"):
        return frappe.db.get_value("Bank Account", doc.bank_account, "payment_purpose_default") or None
    return None


def build_purpose(doc):
    """The purpose by А1 or None when there is nothing to build from (then the field stays as it is)."""
    kind = doc.get("operation_kind")
    text = None
    if kind in ("supplier_payment", "customer_refund"):
        rows = [row for row in doc.get("payment_details") or [] if _row_document(row)]
        if rows:
            prefix = PURPOSE_REFUND if kind == "customer_refund" else PURPOSE_PAY
            documents = ", ".join(dict.fromkeys(_row_document(row) for row in rows))
            text = f"{prefix} {documents}, {_vat_suffix(rows)}"
    elif kind == "tax_payment":
        text = _tax_purpose(doc)
    elif kind == "payroll" and doc.get("payroll_sheet"):
        sheet = frappe.db.get_value("Payroll Statement", doc.payroll_sheet, ["name", "posting_date"], as_dict=True)
        if sheet:
            text = f"{PURPOSE_PAYROLL} {sheet.name} від {_date_text(sheet.posting_date)}".strip()
    elif kind == "loan_repayment" and doc.get("loan_contract"):
        text = f"Погашення кредиту за договором {doc.loan_contract}"
    return text or _default_template(doc)


def purpose_max_length(doc):
    """Limit of the exchange format of the payer account (its exchange settings); without settings — the strictest
    format of the directory; without records — 160."""
    from beeone_app.money.bank_exchange import settings

    fmt = None
    rule = settings.find_rule(doc.get("bank_account"))
    if rule:
        fmt = settings.get_settings(rule).get("statement_format")
    if fmt:
        try:
            from beeone_app.money.data.bank_exchange_formats import get_format

            limit = get_format(fmt).get("purpose_max_length")
            if limit:
                return int(limit)
        except KeyError:
            pass
    limits = [
        int(value)
        for value in frappe.get_all("Bank Exchange Format", pluck="purpose_max_length")
        if value
    ]
    return min(limits) if limits else DEFAULT_MAX_LENGTH
