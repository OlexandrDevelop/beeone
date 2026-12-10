# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Control of the credit lines of the contract when a customer or supplier document is posted (T-2779).

Source of truth: docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md (А4). The line in the currency of the
document (else in the settlement currency of the contract, the amount by the rate of the document); the debt in the
currency of the line — the settlement register for the settlement currency, the open stages of «Payment Calendar»
for another currency; no conversion between the currencies. The mode of the line decides: a warning, or an error
unless the user has the role «Відвантаження понад ліміт».
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.counterparties import credit_lines
from beeone_app.settlements import schedule_state

OVERRIDE_ROLE = "Credit Limit Override"
CUSTOMER, SUPPLIER = "customer", "supplier"
REGISTERS = {CUSTOMER: "tabCustomer Settlements", SUPPLIER: "tabSupplier Settlements"}
DIRECTIONS = {CUSTOMER: "receipt", SUPPLIER: "payment"}


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _fmt(value) -> str:
    number = _dec(value).quantize(Decimal("0.01")).normalize()
    return format(number.quantize(Decimal(1)) if number == number.to_integral_value() else number, "f")


def may_override(user=None) -> bool:
    """The role must be granted to the user: Administrator does not get it implicitly."""
    return bool(
        frappe.db.exists(
            "Has Role", {"parent": user or frappe.session.user, "parenttype": "User", "role": OVERRIDE_ROLE}
        )
    )


def settlement_debt(side, contract, exclude=None) -> Decimal:
    """The debt of the contract in its settlement currency (`settlement_type` = debt), without the document `exclude`."""
    conditions = ['"contract" = %(contract)s', '"settlement_type" = %(debt)s']
    values = {"contract": contract, "debt": "debt"}
    if exclude and exclude[1]:
        conditions.append('NOT (COALESCE("registrar_type", \'\') = %(own_type)s AND COALESCE("registrar", \'\') = %(own)s)')
        values.update(own_type=exclude[0], own=exclude[1])
    rows = frappe.db.sql(
        f'SELECT COALESCE(SUM("amount_currency"), 0) FROM "{REGISTERS[side]}" WHERE {" AND ".join(conditions)}', values
    )
    return _dec(rows[0][0] if rows else 0)


def line_debt(side, contract, currency, settlement_currency, as_of=None, exclude=None) -> Decimal:
    """А4 step 3: the debt in the currency of the line."""
    if currency == settlement_currency:
        return settlement_debt(side, contract, exclude)
    filters = {"contract": contract, "currency": currency, "direction": DIRECTIONS[side]}
    return schedule_state.open_rest(filters, as_of, exclude)


def line_overdue_days(side, contract, currency, as_of=None, exclude=None) -> int:
    filters = {"contract": contract, "currency": currency, "direction": DIRECTIONS[side]}
    return schedule_state.max_overdue_days(filters, as_of, exclude)


def _amount_in(doc, currency) -> Decimal:
    """The amount of the document in the currency of the line: as is, or by the rate of the document (А8) when the line
    is in the settlement currency and the document is in the accounting currency."""
    amount = _dec(doc.get("document_amount"))
    if currency == doc.get("currency"):
        return amount
    rate = _dec(doc.get("exchange_rate")) or Decimal(1)
    multiplicity = _dec(doc.get("exchange_multiplicity")) or Decimal(1)
    from beeone_app.company.settings import get_setting

    accounting = amount if doc.get("currency") == get_setting("accounting_currency") else amount * rate / multiplicity
    if currency == get_setting("accounting_currency"):
        return accounting
    try:
        from beeone_app.company import currency_rates  # noqa: PLC0415

        target = currency_rates.require_rate(currency, doc.get("posting_date") or frappe.utils.today())
        return accounting * _dec(target["multiplicity"]) / (_dec(target["rate"]) or Decimal(1))
    except Exception:
        return amount * rate / multiplicity


def violations(doc, side) -> tuple[list[str], str | None]:
    """(messages, mode of the line) of the document; no line — ([], None)."""
    contract = doc.get("contract")
    if not contract:
        return [], None
    head = frappe.db.get_value(
        "Counterparty Contract", contract, ["contract_name", "settlement_currency"], as_dict=True
    )
    if not head:
        return [], None
    date = getdate(doc.get("posting_date") or frappe.utils.today())
    lines = [line for line in credit_lines.active_lines(contract, date) if line.control_mode != credit_lines.NO_CONTROL]
    line = next((row for row in lines if row.currency == doc.get("currency")), None)
    line = line or next((row for row in lines if row.currency == head.settlement_currency), None)
    if not line:
        return [], None
    title = head.contract_name or contract
    currency = line.currency
    exclude = (doc.doctype, doc.name) if doc.get("name") else None
    messages = []
    limit = _dec(line.credit_limit)
    if limit > 0:
        debt = line_debt(side, contract, currency, head.settlement_currency, date, exclude)
        if debt + _amount_in(doc, currency) > limit:
            if side == CUSTOMER:
                text = _("Перевищено ліміт заборгованості за договором „{0}“: борг {1} {2}, ліміт {3} {2}")
            else:
                text = _("Перевищено кредитний ліміт постачальника за договором „{0}“: наш борг {1} {2}, ліміт {3} {2}")
            messages.append(text.format(title, _fmt(debt), currency, _fmt(limit)))
    if line.control_overdue:
        days = line_overdue_days(side, contract, currency, date, exclude)
        allowed = int(line.allowed_overdue_days or 0)
        if days > allowed:
            messages.append(
                _("За договором „{0}“ є прострочені платежі у {1}: {2} дн. (допустимо {3} дн.)").format(
                    title, currency, days, allowed
                )
            )
    return messages, line.control_mode


def check(doc, side, errors=None):
    """А4: an error (appended to `errors`, or thrown) for «Заборона» without the right to override, else a warning."""
    messages, mode = violations(doc, side)
    if not messages:
        return
    if mode == credit_lines.BLOCK and not may_override():
        if errors is not None:
            errors.extend(messages)
            return
        frappe.throw(messages if len(messages) > 1 else messages[0], as_list=len(messages) > 1)
    for message in messages:
        frappe.msgprint(message, indicator="orange")


def check_supplier_document(doc, method=None):
    """Doc event «before_submit» of the supplier order, the supplier invoice and the receipt from a supplier."""
    if doc.doctype == "Purchase Receipt" and (doc.get("operation_kind") or "from_supplier") != "from_supplier":
        return
    check(doc, SUPPLIER)
